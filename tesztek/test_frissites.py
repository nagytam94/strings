"""A frissítés-keresés és -letöltés tesztjei (`redstring.frissites` + `/api/frissites…`).

Hálózat: csak helyi próbaszerver (`http.server` háttérszálon, véletlen porton, kéréseket számol) — a GitHubot a teszt nem hívja.
A HOME ideiglenes (conftest); egy modul-szintű őr bizonyítja, hogy a valódi `~/Library/Application Support/Strings` nem változott."""
from __future__ import annotations

import hashlib
import http.client
import http.server
import json
import os
import pwd
import threading
import time
from pathlib import Path

import pytest

from redstring import api, frissites, szerver
from redstring.api import ApiHiba, Kornyezet
from redstring.frissites import FrissitesHiba, Frissito

NYITO = "0.4.3.8"


# ------------------------------------------------------------------------------------------ valódi mappa őre

def _valodi_mappa() -> Path:
    return Path(pwd.getpwuid(os.getuid()).pw_dir) / "Library" / "Application Support" / "Strings"


def _pillanat(mappa: Path):
    try:
        st = mappa.stat()
        return (st.st_mtime_ns, sorted(p.name for p in mappa.iterdir()))
    except OSError:
        return None


@pytest.fixture(scope="module", autouse=True)
def valodi_mappa_orzo():
    """A modul előtt / után a VALÓDI app-állapot mappa mtime-ja és tartalma azonos (a tesztek az ideiglenes HOME-ot használják)."""
    mappa = _valodi_mappa()
    elotte = _pillanat(mappa)
    yield
    assert _pillanat(mappa) == elotte, "a teszt a valódi ~/Library/Application Support/Strings mappához nyúlt"


def test_az_alap_mappa_az_ideiglenes_home_alatt_van(tmp_path):
    assert frissites.app_mappa() != _valodi_mappa()
    assert str(frissites.app_mappa()).startswith(os.environ["HOME"])


# ------------------------------------------------------------------------------------------ próbaszerver

class Proba:
    """Helyi kiadás-szerver: `/SHA256SUMS` és a zip(ek); `szamlalo` a kiszolgált kérések száma; `kesleltet` mp-et alszik válasz előtt."""

    def __init__(self, verzio="0.4.3.8", zip_bajt=b"zip-tartalom", sums=None, kesleltet=0.0, hibas_sha=False, atiranyit=None):
        self.zipnev = f"Strings-{verzio}-macos.zip"
        self.zip_bajt = zip_bajt
        sha = "0" * 64 if hibas_sha else hashlib.sha256(zip_bajt).hexdigest()
        self.sums = sums if sums is not None else f"{sha}  {self.zipnev}\n{'1' * 64}  bootstrap.sh\n"
        self.kesleltet = kesleltet
        self.atiranyit = atiranyit
        self.szamlalo = 0
        self.utak = []
        self._zar = threading.Lock()
        proba = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                with proba._zar:
                    proba.szamlalo += 1
                    proba.utak.append(self.path)
                if proba.kesleltet:
                    time.sleep(proba.kesleltet)
                if proba.atiranyit and self.path == "/SHA256SUMS":
                    self.send_response(302)
                    self.send_header("Location", proba.atiranyit)
                    self.end_headers()
                    return
                if self.path == "/SHA256SUMS":
                    adat = proba.sums.encode()
                elif self.path == "/" + proba.zipnev:
                    adat = proba.zip_bajt
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(adat)))
                self.end_headers()
                try:
                    self.wfile.write(adat)
                except OSError:
                    pass

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.port = self.srv.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.szal = threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)

    def __enter__(self):
        self.szal.start()
        return self

    def __exit__(self, *a):
        self.srv.shutdown()
        self.srv.server_close()
        self.szal.join(10)


class Ora:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def f(tmp_path, monkeypatch):
    monkeypatch.delenv("STRINGS_ALAP_URL", raising=False)
    return Frissito(publikus=True, verzio=NYITO, mappa=tmp_path / "as", ora=Ora(), idokorlat=3.0)


def cel(monkeypatch, proba):
    monkeypatch.setenv("STRINGS_ALAP_URL", proba.url)


# ------------------------------------------------------------------------------------------ verzió-összevetés

@pytest.mark.parametrize("a,b,eredmeny", [
    ("0.4.3.7", "0.4.3.8", -1),        # régebbi
    ("0.4.3.8", "0.4.3.8", 0),         # azonos
    ("0.4.4.0", "0.4.3.8", 1),         # újabb
    ("0.4.10", "0.4.9", 1),            # numerikus, nem szöveges
    ("0.4.9", "0.4.10", -1),
    ("0.4", "0.4.0.0", 0),             # kevesebb számtag
    ("1", "0.9.9.9", 1),
])
def test_verzio_osszevetes(a, b, eredmeny):
    assert frissites.osszevet(a, b) == eredmeny


@pytest.mark.parametrize("rossz", ["", "abc", "1.2.3.4.5", "0.4.x", "0.4.3-rc1", "v0.4.3", "0..4", ".4", "0.4.", " 0.4", None, 5])
def test_ertelmezhetetlen_verzio_hiba_nem_uj(rossz):
    with pytest.raises(FrissitesHiba):
        frissites.osszevet(rossz, "0.4.3.8")
    with pytest.raises(FrissitesHiba):
        frissites.osszevet("0.4.3.8", rossz)


# ------------------------------------------------------------------------------------------ alap-URL

@pytest.mark.parametrize("url", ["https://example.org/x", "http://127.0.0.1:8000", "http://localhost:9/x/", "http://127.0.0.1"])
def test_alap_url_elfogadott(monkeypatch, url):
    monkeypatch.setenv("STRINGS_ALAP_URL", url)
    assert frissites.alap_url() == url.rstrip("/")


@pytest.mark.parametrize("url", ["http://example.org/x", "http://127.0.0.1.evil.example/", "http://localhost@evil.example/",
                                 "ftp://127.0.0.1/", "file:///etc/passwd", "http://[::1]:80/", "javascript:1", "127.0.0.1:80"])
def test_alap_url_elutasitott(monkeypatch, url):
    monkeypatch.setenv("STRINGS_ALAP_URL", url)
    with pytest.raises(FrissitesHiba):
        frissites.alap_url()


def test_alap_url_alapja_a_github(monkeypatch):
    monkeypatch.delenv("STRINGS_ALAP_URL", raising=False)
    assert frissites.alap_url() == "https://github.com/nagytam94/strings/releases/latest/download"


# ------------------------------------------------------------------------------------------ SHA256SUMS

def test_sums_elemzes_jo():
    sha = "a" * 64
    assert frissites.sums_elemez(f"{sha}  Strings-0.4.4.0-macos.zip\n{'b' * 64}  bootstrap.sh\n") == ("Strings-0.4.4.0-macos.zip", "0.4.4.0", sha)


@pytest.mark.parametrize("szoveg", [
    "",                                                                                                  # nincs zip-sor
    f"{'b' * 64}  bootstrap.sh\n",
    f"{'a' * 64}  Strings-0.4.4.0-macos.zip\n{'a' * 64}  Strings-0.4.4.1-macos.zip\n",                    # két zip-sor
    f"{'a' * 64}  Strings-0.4.4.0-macos.zip\n{'a' * 64}  Strings-0.4.4.0-macos.zip\n",                    # kétszer ugyanaz
    f"{'a' * 64}  Strings-1x-macos.zip\n",                                                               # nem numerikus verzió
    f"{'a' * 64}  Strings-1.2.3.4.5-macos.zip\n",                                                         # öt számtag
    f"{'a' * 64}  Strings-0.4.4.0-rc1-macos.zip\n",
    f"{'a' * 63}  Strings-0.4.4.0-macos.zip\n",                                                           # rövid sha
    f"{'a' * 64}  ../Strings-0.4.4.0-macos.zip\n",                                                        # út a névben
])
def test_sums_hibas(szoveg):
    with pytest.raises(FrissitesHiba):
        frissites.sums_elemez(szoveg)


# ------------------------------------------------------------------------------------------ keresés

def test_keres_naprakesz(f, monkeypatch):
    with Proba(verzio=NYITO) as p:
        cel(monkeypatch, p)
        a = f.keres()
    assert (a["legfrissebb"], a["uj"], a["hiba"]) == (NYITO, False, None)
    assert a["utolso_kereses"] is not None and p.szamlalo == 1


def test_keres_uj(f, monkeypatch):
    with Proba(verzio="0.4.4.0") as p:
        cel(monkeypatch, p)
        a = f.keres()
    assert (a["legfrissebb"], a["uj"], a["hiba"]) == ("0.4.4.0", True, None)
    assert a["jegyzet_url"].startswith("https://github.com/") and a["parancs"].startswith("curl --proto '=https'")


def test_keres_regebbi_a_kiadas_nem_uj(f, monkeypatch):
    with Proba(verzio="0.4.3.7") as p:
        cel(monkeypatch, p)
        a = f.keres()
    assert (a["legfrissebb"], a["uj"]) == ("0.4.3.7", False)


def test_keres_tizes_verzio_szamszeruen_uj(tmp_path, monkeypatch):
    fr = Frissito(publikus=True, verzio="0.4.9", mappa=tmp_path / "as", ora=Ora(), idokorlat=3.0)
    with Proba(verzio="0.4.10") as p:
        cel(monkeypatch, p)
        assert fr.keres()["uj"] is True


def test_keres_elerhetetlen_hiba_es_nem_uj(f, monkeypatch):
    with Proba() as p:
        url = p.url
    monkeypatch.setenv("STRINGS_ALAP_URL", url)         # a szerver leállt: a port zárt
    a = f.keres()
    assert a["hiba"] and a["uj"] is False and a["legfrissebb"] is None
    assert a["utolso_kereses"] is not None, "a hibás keresés ideje is megmarad (nem pörög újra és újra)"


def test_keres_idokorlat(tmp_path, monkeypatch):
    fr = Frissito(publikus=True, verzio=NYITO, mappa=tmp_path / "as", ora=Ora(), idokorlat=0.4)
    with Proba(kesleltet=2.0) as p:
        cel(monkeypatch, p)
        t0 = time.monotonic()
        a = fr.keres()
        telt = time.monotonic() - t0
    assert telt < 1.8, f"az időkorlát nem működött ({telt:.1f} s)"
    assert a["hiba"] and "időben" in a["hiba"] and a["uj"] is False


@pytest.mark.parametrize("sums", ["", "x  nincs-zip.txt\n",
                                  f"{'a' * 64}  Strings-0.4.4.0-macos.zip\n{'a' * 64}  Strings-0.4.4.1-macos.zip\n"])
def test_keres_hibas_sums_nulla_vagy_ket_zip_sor(f, monkeypatch, sums):
    with Proba(sums=sums) as p:
        cel(monkeypatch, p)
        a = f.keres()
    assert a["hiba"] and "pontosan egy" in a["hiba"] and a["uj"] is False


def test_hiba_utan_a_regi_legfrissebb_megmarad(f, monkeypatch):
    with Proba(verzio="0.4.4.0") as p:
        cel(monkeypatch, p)
        assert f.keres()["uj"] is True
    monkeypatch.setenv("STRINGS_ALAP_URL", p.url)       # leállt
    a = f.keres()
    assert a["hiba"] and a["legfrissebb"] == "0.4.4.0"


def test_keres_tiltott_atiranyitas(f, monkeypatch):
    with Proba(atiranyit="http://example.invalid/SHA256SUMS") as p:
        cel(monkeypatch, p)
        a = f.keres()
    assert a["hiba"] and a["legfrissebb"] is None


def test_keres_tiltott_alap_url_hiba_nem_halozat(f, monkeypatch):
    monkeypatch.setenv("STRINGS_ALAP_URL", "http://example.org")
    a = f.keres()
    assert a["hiba"] and "STRINGS_ALAP_URL" in a["hiba"]


# ------------------------------------------------------------------------------------------ letöltés

def _tartalom(mappa: Path):
    return sorted(p.name for p in mappa.iterdir()) if mappa.exists() else None


def test_letolt_egyezo_sha(f, monkeypatch):
    with Proba(verzio="0.4.4.0", zip_bajt=b"A" * 100_000) as p:
        cel(monkeypatch, p)
        r = f.letolt()
    assert r == {"kesz": True, "verzio": "0.4.4.0"}
    mappa = f.letoltes_mappa() / "0.4.4.0"
    assert _tartalom(mappa) == ["SHA256SUMS", "Strings-0.4.4.0-macos.zip"], "csak a SHA256SUMS és a zip"
    assert (mappa / "Strings-0.4.4.0-macos.zip").read_bytes() == b"A" * 100_000
    assert (mappa / "SHA256SUMS").read_text() == p.sums
    assert _tartalom(f.letoltes_mappa()) == ["0.4.4.0"], "ideiglenes mappa nem marad"


def test_letolt_eltero_sha_semmi_nem_marad_a_regi_erintetlen(f, monkeypatch):
    regi = f.letoltes_mappa() / "0.4.3.9"
    regi.mkdir(parents=True)
    (regi / "Strings-0.4.3.9-macos.zip").write_bytes(b"regi")
    (regi / "SHA256SUMS").write_text("regi")
    elotte = _tartalom(f.letoltes_mappa())
    with Proba(verzio="0.4.4.0", hibas_sha=True) as p:
        cel(monkeypatch, p)
        with pytest.raises(FrissitesHiba) as e:
            f.letolt()
    assert "nem egyezik" in e.value.uzenet
    assert _tartalom(f.letoltes_mappa()) == elotte == ["0.4.3.9"], "se új mappa, se ideiglenes maradék"
    assert (regi / "Strings-0.4.3.9-macos.zip").read_bytes() == b"regi" and (regi / "SHA256SUMS").read_text() == "regi"


def test_letolt_eltero_sha_nem_rontja_az_azonos_verzio_mappat(f, monkeypatch):
    mappa = f.letoltes_mappa() / "0.4.4.0"
    mappa.mkdir(parents=True)
    (mappa / "Strings-0.4.4.0-macos.zip").write_bytes(b"jo")
    with Proba(verzio="0.4.4.0", hibas_sha=True) as p:
        cel(monkeypatch, p)
        with pytest.raises(FrissitesHiba):
            f.letolt()
    assert (mappa / "Strings-0.4.4.0-macos.zip").read_bytes() == b"jo" and _tartalom(f.letoltes_mappa()) == ["0.4.4.0"]


def test_letolt_takaritja_a_regebbi_verziokat_es_megtartja_a_naplot(f, monkeypatch):
    for v in ("0.4.3.9", "0.4.4.0"):
        (f.letoltes_mappa() / v).mkdir(parents=True)
        (f.letoltes_mappa() / v / "x").write_text(v)
    (f.letoltes_mappa() / "naplo.txt").write_text("napló")
    with Proba(verzio="0.4.4.1") as p:
        cel(monkeypatch, p)
        f.letolt()
    assert _tartalom(f.letoltes_mappa()) == ["0.4.4.1", "naplo.txt"]


def test_letolt_ujra_ugyanarra_a_verziora_lecsereli(f, monkeypatch):
    with Proba(verzio="0.4.4.0", zip_bajt=b"egy") as p:
        cel(monkeypatch, p)
        f.letolt()
        p.zip_bajt = b"ketto"
        p.sums = f"{hashlib.sha256(b'ketto').hexdigest()}  {p.zipnev}\n"
        f.letolt()
    assert (f.letoltes_mappa() / "0.4.4.0" / p.zipnev).read_bytes() == b"ketto"
    assert _tartalom(f.letoltes_mappa()) == ["0.4.4.0"]


def test_letolt_nincs_ujabb_409(f, monkeypatch):
    with Proba(verzio=NYITO) as p:
        cel(monkeypatch, p)
        with pytest.raises(FrissitesHiba) as e:
            f.letolt()
    assert e.value.kod == 409 and not f.letoltes_mappa().exists()


def test_letolt_hianyzo_zip_hiba_semmi_nem_marad(f, monkeypatch):
    with Proba(verzio="0.4.4.0") as p:
        cel(monkeypatch, p)
        p.sums = f"{'a' * 64}  Strings-0.4.4.0-macos.zip\n"
        p.zipnev = "mas.zip"                               # a szerver a SHA256SUMS-ban jelölt zipet nem adja: 404
        with pytest.raises(FrissitesHiba):
            f.letolt()
    assert _tartalom(f.letoltes_mappa()) == []


# ------------------------------------------------------------------------------------------ auto

def test_auto_alap_be_es_kikapcsolva_nulla_halozati_hivas(f, monkeypatch):
    with Proba(verzio="0.4.4.0") as p:
        cel(monkeypatch, p)
        assert f.allapot()["auto"] is True
        f.auto_allit(False)
        for _ in range(5):
            a = f.allapot(hatter=True)
        f.var(2)
        assert a["auto"] is False and f.szal is None
        assert p.szamlalo == 0, "kikapcsolt auto mellett nem mehet hálózati hívás"
        f.keres()
        assert p.szamlalo == 1, "pozitív kontroll: a kézi keresés hív (a számláló működik)"


def test_auto_bekapcsolva_24_oran_belul_nincs_uj_keres(f, monkeypatch):
    ora = f._ora
    with Proba(verzio="0.4.4.0") as p:
        cel(monkeypatch, p)
        f.allapot(hatter=True)                         # még nem volt keresés → háttérben keres
        f.var(10)
        assert p.szamlalo == 1
        assert f.allapot()["uj"] is True and f.allapot()["legfrissebb"] == "0.4.4.0"
        ora.t += 23 * 3600
        for _ in range(3):
            f.allapot(hatter=True)
        f.var(2)
        assert p.szamlalo == 1, "24 órán belül nincs új keresés"
        ora.t += 2 * 3600                              # összesen 25 óra
        f.allapot(hatter=True)
        f.var(10)
        assert p.szamlalo == 2, "24 óra után újra keres"


def test_auto_a_get_nem_blokkol_a_halozaton(tmp_path, monkeypatch):
    fr = Frissito(publikus=True, verzio=NYITO, mappa=tmp_path / "as", ora=Ora(), idokorlat=5.0)
    with Proba(kesleltet=1.0) as p:
        cel(monkeypatch, p)
        t0 = time.monotonic()
        a = fr.allapot(hatter=True)
        assert time.monotonic() - t0 < 0.8 and a["keres_folyamatban"] is True
        fr.var(10)


def test_auto_egyszerre_egy_hatter_keres(f, monkeypatch):
    with Proba(kesleltet=0.5) as p:
        cel(monkeypatch, p)
        for _ in range(6):
            f.allapot(hatter=True)
        f.var(10)
    assert p.szamlalo == 1


def test_allapotfajl_atomikus_es_sert_fajl_alapra_esik(f):
    f.auto_allit(False)
    fajl = f.allapot_fajl()
    assert json.loads(fajl.read_text())["auto"] is False
    assert [p.name for p in fajl.parent.iterdir()] == ["frissites.json"], "nem marad ideiglenes fájl"
    fajl.write_text("{nem json")
    assert f.allapot()["auto"] is True
    fajl.write_text('{"auto": "igen", "utolso_kereses": "tegnap"}')
    a = f.allapot()
    assert a["auto"] is True and a["utolso_kereses"] is None


# ------------------------------------------------------------------------------------------ belső build

def test_belso_build_nem_elerheto_semmi_nem_fut(tmp_path, monkeypatch):
    fr = Frissito(publikus=False, verzio=NYITO, mappa=tmp_path / "as", ora=Ora(), idokorlat=3.0)
    with Proba(verzio="0.4.4.0") as p:
        cel(monkeypatch, p)
        a = fr.allapot(hatter=True)
        fr.var(2)
        assert a["elerheto"] is False and a["uj"] is False and a["legfrissebb"] is None and a["parancs"] == ""
        for muvelet in (fr.keres, fr.letolt):
            with pytest.raises(FrissitesHiba) as e:
                muvelet()
            assert e.value.kod == 409
        assert p.szamlalo == 0
    assert not (tmp_path / "as").exists(), "belső buildben semmi nem íródik"


def test_az_alap_felismeres_a_fejlesztoi_fan_belsonek_latja(tmp_path):
    assert frissites.publikus_build() is False            # a klón / belső build: a bundle `beallitas.json` hiányzik


def korny(tmp_path, fr):
    return Kornyezet(tmp_path / "adat", frissito=fr)


def hiv(k, metodus, ut, torzs=None, fejlecek=None):
    return api.kezel(k, metodus, ut, "", None if torzs is None else json.dumps(torzs).encode(), fejlecek)


def kod_hiba(k, *a, **kw):
    with pytest.raises(ApiHiba) as e:
        hiv(k, *a, **kw)
    return e.value


def test_api_belso_build_iro_vegpontok_409(tmp_path, monkeypatch):
    fr = Frissito(publikus=False, verzio=NYITO, mappa=tmp_path / "as", ora=Ora(), idokorlat=3.0)
    k = korny(tmp_path, fr)
    with Proba(verzio="0.4.4.0") as p:
        cel(monkeypatch, p)
        kod, a = hiv(k, "GET", "/frissites")
        assert kod == 200 and a["elerheto"] is False
        for ut, torzs in (("/frissites/keres", {}), ("/frissites/letolt", {}), ("/frissites/auto", {"auto": False}), ("/frissites/nyugta", {})):
            assert kod_hiba(k, "POST", ut, torzs).kod == 409, ut
        assert p.szamlalo == 0
    assert not (tmp_path / "as").exists()


def test_api_get_es_irasok_kor(tmp_path, monkeypatch):
    fr = Frissito(publikus=True, verzio=NYITO, mappa=tmp_path / "as", ora=Ora(), idokorlat=3.0)
    fr.auto_allit(False)
    k = korny(tmp_path, fr)
    with Proba(verzio="0.4.4.0", zip_bajt=b"zzz") as p:
        cel(monkeypatch, p)
        kod, a = hiv(k, "GET", "/frissites")
        assert kod == 200 and a["elerheto"] is True and a["auto"] is False and a["verzio"] == NYITO and a["uj"] is False
        assert set(a) >= {"elerheto", "verzio", "legfrissebb", "uj", "utolso_kereses", "auto", "hely_irhato", "parancs", "jegyzet_url",
                          "utolso_eredmeny", "hiba"}
        assert p.szamlalo == 0
        kod, a = hiv(k, "POST", "/frissites/keres", {})
        assert kod == 200 and a["uj"] is True and a["legfrissebb"] == "0.4.4.0"
        kod, a = hiv(k, "POST", "/frissites/auto", {"auto": True})
        assert kod == 200 and a["auto"] is True
        assert p.szamlalo == 1, "az auto átállítása nem keres"
        kod, r = hiv(k, "POST", "/frissites/letolt", {})
        assert (kod, r) == (200, {"kesz": True, "verzio": "0.4.4.0"})


def test_api_hibak_es_metodusok(tmp_path):
    fr = Frissito(publikus=True, verzio=NYITO, mappa=tmp_path / "as", ora=Ora(), idokorlat=3.0)
    k = korny(tmp_path, fr)
    assert kod_hiba(k, "POST", "/frissites/auto", {"auto": "igen"}).kod == 400
    assert kod_hiba(k, "POST", "/frissites/auto", {}).kod == 400
    assert kod_hiba(k, "POST", "/frissites").kod == 405
    assert kod_hiba(k, "GET", "/frissites/keres").kod == 405
    assert kod_hiba(k, "POST", "/frissites/ismeretlen", {}).kod == 404
    assert not (tmp_path / "as").exists()


def test_api_letolt_hiba_502_es_nincs_ujabb_409(tmp_path, monkeypatch):
    fr = Frissito(publikus=True, verzio=NYITO, mappa=tmp_path / "as", ora=Ora(), idokorlat=3.0)
    k = korny(tmp_path, fr)
    with Proba(verzio="0.4.4.0", hibas_sha=True) as p:
        cel(monkeypatch, p)
        assert kod_hiba(k, "POST", "/frissites/letolt", {}).kod == 502
    with Proba(verzio=NYITO) as p:
        cel(monkeypatch, p)
        assert kod_hiba(k, "POST", "/frissites/letolt", {}).kod == 409


def test_api_idegen_eredetu_kerest_elutasit(tmp_path, monkeypatch):
    fr = Frissito(publikus=True, verzio=NYITO, mappa=tmp_path / "as", ora=Ora(), idokorlat=3.0)
    k = korny(tmp_path, fr)
    idegen = {"sec-fetch-site": "cross-site"}
    with Proba(verzio="0.4.4.0") as p:
        cel(monkeypatch, p)
        assert kod_hiba(k, "GET", "/frissites", None, idegen).kod == 403
        for ut, torzs in (("/frissites/keres", {}), ("/frissites/letolt", {}), ("/frissites/auto", {"auto": False}), ("/frissites/nyugta", {})):
            assert kod_hiba(k, "POST", ut, torzs, idegen).kod == 403, ut
        assert hiv(k, "GET", "/frissites", None, {"sec-fetch-site": "same-origin"})[0] == 200      # pozitív kontroll
        fr.var(5)
        assert p.szamlalo == 1, "csak a same-origin GET indított (háttér) keresést"


def _szerver(tmp_path, fr):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("x", encoding="utf-8")
    s = szerver.epit(tmp_path / "adat", web, 0)
    s.korny.frissito = fr
    szal = threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    szal.start()
    return s, szal


def test_szerveren_idegen_eredet_es_origin_nelkul_nincs_iras_se_mellekhatas(tmp_path, monkeypatch):
    fr = Frissito(publikus=True, verzio=NYITO, mappa=tmp_path / "as", ora=Ora(), idokorlat=3.0)
    s, szal = _szerver(tmp_path, fr)
    port = s.server_address[1]

    def kuld(metodus, ut, fejlec, torzs=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            c.request(metodus, ut, torzs, fejlec)
            r = c.getresponse()
            r.read()
            return r.status
        finally:
            c.close()
    try:
        with Proba(verzio="0.4.4.0") as p:
            cel(monkeypatch, p)
            assert kuld("GET", "/api/frissites", {"Sec-Fetch-Site": "cross-site"}) == 403, "a GET háttér-keresést indíthat: idegen eredetről nem"
            assert kuld("POST", "/api/frissites/keres", {"Origin": "http://evil.example"}) == 403
            assert kuld("POST", "/api/frissites/keres", {}) == 403, "Origin / Sec-Fetch-Site nélkül nincs írás"
            assert kuld("POST", "/api/frissites/auto", {"Origin": "http://evil.example", "Content-Type": "application/json"}, '{"auto": false}') == 403
            fr.var(2)
            assert p.szamlalo == 0 and not (tmp_path / "as").exists()
            assert kuld("POST", "/api/frissites/keres", {"Origin": f"http://127.0.0.1:{port}"}) == 200      # pozitív kontroll
            assert p.szamlalo == 1
    finally:
        s.shutdown()
        s.server_close()
        szal.join(10)


# ------------------------------------------------------------------------------------------ hely_irhato

def _bundle_fajl(gyoker: Path, nev="Strings.app") -> Path:
    csomag = gyoker / nev / "Contents" / "Resources" / "app" / "redstring"
    csomag.mkdir(parents=True)
    fajl = csomag / "frissites.py"
    fajl.write_text("x")
    return fajl


def test_hely_irhato_telepites_json_alapjan(tmp_path):
    mappa = tmp_path / "as"
    mappa.mkdir()
    cel_mappa = tmp_path / "Alk"
    cel_mappa.mkdir()
    assert frissites.hely_irhato(mappa, tmp_path / "x" / "redstring" / "f.py") is False, "nincs feljegyzés, nincs bundle"
    (mappa / "telepites.json").write_text(json.dumps({"app": str(cel_mappa / "Strings.app")}))
    assert frissites.hely_irhato(mappa, tmp_path / "x" / "redstring" / "f.py") is True
    cel_mappa.chmod(0o500)
    try:
        if os.access(str(cel_mappa), os.W_OK):
            pytest.skip("root-ként nem lehet nem írható mappát próbálni")
        assert frissites.hely_irhato(mappa, tmp_path / "x" / "redstring" / "f.py") is False
    finally:
        cel_mappa.chmod(0o700)
    (mappa / "telepites.json").write_text(json.dumps({"app": str(cel_mappa / "Masik.app")}))
    assert frissites.hely_irhato(mappa, tmp_path / "x" / "redstring" / "f.py") is False, "nem Strings.app nevű feljegyzés"
    (mappa / "telepites.json").write_text("{nem json")
    assert frissites.hely_irhato(mappa, tmp_path / "x" / "redstring" / "f.py") is False


def test_hely_irhato_a_futo_bundle_szuloje(tmp_path):
    mappa = tmp_path / "as"
    mappa.mkdir()
    fajl = _bundle_fajl(tmp_path / "Programok")
    assert frissites.futo_bundle(fajl) == (tmp_path / "Programok" / "Strings.app").resolve()
    assert frissites.hely_irhato(mappa, fajl) is True
    (mappa / "telepites.json").write_text(json.dumps({"app": "/nincs/ilyen/Strings.app"}))
    assert frissites.hely_irhato(mappa, fajl) is True, "a futó bundle előbbre való a feljegyzésnél (azt cserélné a híd)"
    atnevezett = _bundle_fajl(tmp_path / "Mas", nev="Strings másolat.app")
    assert frissites.hely_irhato(mappa, atnevezett) is False


def test_az_allapot_hely_irhato_mezoje(tmp_path):
    fr = Frissito(publikus=True, verzio=NYITO, mappa=tmp_path / "as", ora=Ora(), fajl=_bundle_fajl(tmp_path / "P"))
    assert fr.allapot()["hely_irhato"] is True
    fr2 = Frissito(publikus=True, verzio=NYITO, mappa=tmp_path / "as", ora=Ora(), fajl=tmp_path / "klon" / "redstring" / "f.py")
    assert fr2.allapot()["hely_irhato"] is False


# ------------------------------------------------------------------------------------------ frissítő-napló

def _naplo(f, szoveg, kor=60.0):
    f.letoltes_mappa().mkdir(parents=True, exist_ok=True)
    ut = f.naplo_fajl()
    ut.write_text(szoveg, encoding="utf-8")
    ido = f._ora() - kor
    os.utime(ut, (ido, ido))


FEJ = "=== 2026-12-10T10:00:00Z frissítés: 0.4.3.8 -> 0.4.4.0 ===\n"


def test_naplo_siker_egyszer_mutatja_aztan_nyugtazhato(f):
    _naplo(f, FEJ + "Strings telepítő: letöltés...\n✅ Strings 0.4.4.0 telepítve: /Applications/Strings.app\n")
    a = f.allapot()
    assert a["utolso_eredmeny"] == {"ok": True, "szoveg": "0.4.3.8 → 0.4.4.0", "ido": "2026-12-10T10:00:00Z",
                                    "azon": "2026-12-10T10:00:00Z"}
    assert f.allapot()["utolso_eredmeny"] is not None, "nyugtáig újra is mutatja (a felület csak a nyugtára tűnik el)"
    f.nyugta()
    assert f.allapot()["utolso_eredmeny"] is None
    _naplo(f, FEJ + "✅ x\n" + "=== 2026-12-11T10:00:00Z frissítés: 0.4.4.0 -> 0.4.4.1 ===\n✅ y\n")
    assert f.allapot()["utolso_eredmeny"]["szoveg"] == "0.4.4.0 → 0.4.4.1", "új futás új eredmény"


def test_naplo_hiba_a_zaro_hiba_sor(f):
    _naplo(f, FEJ + "Strings telepítő: letöltés...\n[HIBA] A Strings fut — lépj ki belőle.\n")
    a = f.allapot()["utolso_eredmeny"]
    assert a["ok"] is False and a["szoveg"] == "[HIBA] A Strings fut — lépj ki belőle."


def test_naplo_csak_az_utolso_futas_szamit(f):
    _naplo(f, FEJ + "[HIBA] régi hiba\n" + "=== 2026-12-10T11:00:00Z frissítés: 0.4.3.8 -> 0.4.4.0 ===\n✅ ok\n")
    assert f.allapot()["utolso_eredmeny"]["ok"] is True


def test_naplo_zaro_sor_nelkul(f):
    _naplo(f, FEJ + "Strings telepítő: letöltés...\n", kor=300)
    a = f.allapot()["utolso_eredmeny"]
    assert a["ok"] is False and "nem fejeződött be" in a["szoveg"]
    _naplo(f, FEJ + "Strings telepítő: letöltés...\n", kor=3)
    assert f.allapot()["utolso_eredmeny"] is None, "friss, lezáratlan napló: a csere még folyhat"
    fr = Frissito(publikus=True, verzio="0.4.4.0", mappa=f.mappa(), ora=f._ora)
    assert fr.allapot()["utolso_eredmeny"]["ok"] is True, "az új verzió fut: a csere megtörtént, akkor is, ha a ✅ sor lemaradt"


def test_naplo_hianyzo_vagy_fejlec_nelkuli(f):
    assert f.allapot()["utolso_eredmeny"] is None
    _naplo(f, "valami más\n[HIBA] nem a mi fejlécünk\n")
    assert f.allapot()["utolso_eredmeny"] is None


def test_api_nyugta(tmp_path):
    fr = Frissito(publikus=True, verzio=NYITO, mappa=tmp_path / "as", ora=Ora())
    _naplo(fr, FEJ + "✅ x\n")
    k = korny(tmp_path, fr)
    assert hiv(k, "GET", "/frissites")[1]["utolso_eredmeny"]["ok"] is True
    kod, a = hiv(k, "POST", "/frissites/nyugta", {})
    assert kod == 200 and a["utolso_eredmeny"] is None


# ------------------------------------------------------------------------------------------ `redstring frissites`

import shutil
import subprocess
import sys

from redstring import cli

REPO = Path(__file__).resolve().parent.parent


def _hamis_bundle(tmp_path: Path) -> Path:
    """Egy `Programok/Strings.app` bundle-szerkezet (a kódmásolat a `Resources/app`-ban, `beallitas.json`-nal: publikus build) és egy
    hamis `bootstrap.sh`, amely csak rögzíti a kapott argumentumokat. Visszaadja a `Resources/app` mappát (a PYTHONPATH-nak)."""
    res = tmp_path / "Programok" / "Strings.app" / "Contents" / "Resources"
    app = res / "app"
    shutil.copytree(REPO / "redstring", app / "redstring", ignore=shutil.ignore_patterns("__pycache__"))
    (app / "VERSION").write_text(NYITO + "\n")
    (res / "beallitas.json").write_text(json.dumps({"port_felhasznalonkent": True}))
    (res / "bootstrap.sh").write_text('#!/bin/bash\nprintf \'%s\\n\' "$@" > "$STUB_LOG"\nexit "${STUB_RC:-0}"\n')
    (res / "bootstrap.sh").chmod(0o755)
    return app


def _cli(app: Path, *args, **env_extra):
    env = dict(os.environ, PYTHONPATH=str(app), **env_extra)
    env.pop("REDSTRING_MAPPA", None)
    return subprocess.run([sys.executable, "-m", "redstring.cli", *args], capture_output=True, text=True, timeout=60, env=env,
                          cwd=str(app), stdin=subprocess.DEVNULL)


def test_cli_belso_peldany_nem_hiv_halozatot(tmp_path):
    with Proba(verzio="0.4.4.0") as p:
        r = subprocess.run([sys.executable, "-m", "redstring.cli", "frissites", "--telepit"], capture_output=True, text=True, timeout=60,
                           env=dict(os.environ, PYTHONPATH=str(REPO), STRINGS_ALAP_URL=p.url), cwd=str(REPO), stdin=subprocess.DEVNULL)
        assert r.returncode == 0 and "telepit.sh" in r.stdout, r.stdout + r.stderr
        assert p.szamlalo == 0
    # csak a mi mappánk: a rendszer-Python (3.9) a `Library/Caches`-be maga is írhat az ideiglenes HOME-ba
    assert not (Path(os.environ["HOME"]) / "Library" / "Application Support" / "Strings").exists()


def test_cli_naprakesz_es_uj_telepites_nelkul(tmp_path):
    app = _hamis_bundle(tmp_path)
    with Proba(verzio=NYITO) as p:
        r = _cli(app, "frissites", STRINGS_ALAP_URL=p.url)
    assert r.returncode == 0 and f"mostani verzió: {NYITO}" in r.stdout and f"legfrissebb:    {NYITO}" in r.stdout and "naprakész" in r.stdout, r.stdout + r.stderr
    log = tmp_path / "stub.log"
    with Proba(verzio="0.4.4.0") as p:
        r = _cli(app, "frissites", STRINGS_ALAP_URL=p.url, STUB_LOG=str(log))
        assert p.utak == ["/SHA256SUMS"], "keresés közben a zipet nem tölti"
    assert r.returncode == 0 and "legfrissebb:    0.4.4.0" in r.stdout and "redstring frissites --telepit" in r.stdout
    assert not log.exists()
    assert not (Path(os.environ["HOME"]) / "Library" / "Application Support" / "Strings" / "frissites").exists(), "--telepit nélkül nincs letöltés"


def test_cli_telepit_letolt_ellenoriz_es_a_bundle_beli_bootstrapet_hivja(tmp_path):
    app = _hamis_bundle(tmp_path)
    log = tmp_path / "stub.log"
    with Proba(verzio="0.4.4.0", zip_bajt=b"Z" * 5000) as p:
        r = _cli(app, "frissites", "--telepit", STRINGS_ALAP_URL=p.url, STUB_LOG=str(log))
    assert r.returncode == 0, r.stdout + r.stderr
    mappa = Path(os.environ["HOME"]) / "Library" / "Application Support" / "Strings" / "frissites" / "0.4.4.0"
    assert sorted(x.name for x in mappa.iterdir()) == ["SHA256SUMS", "Strings-0.4.4.0-macos.zip"]
    args = log.read_text().splitlines()
    cel = (tmp_path / "Programok").resolve()
    assert args[0] == "--helyi" and Path(args[1]).resolve() == mappa.resolve()
    assert args[2:] == ["--cel", str(cel), "--nem-indit"]


def test_cli_telepit_sha_elteres_semmi_nem_telepul(tmp_path):
    app = _hamis_bundle(tmp_path)
    log = tmp_path / "stub.log"
    with Proba(verzio="0.4.4.0", hibas_sha=True) as p:
        r = _cli(app, "frissites", "--telepit", STRINGS_ALAP_URL=p.url, STUB_LOG=str(log))
    assert r.returncode == 1 and "hiba" in r.stderr and "nem egyezik" in r.stderr, r.stdout + r.stderr
    assert not log.exists(), "a bootstrap nem hívódott"
    gyoker = Path(os.environ["HOME"]) / "Library" / "Application Support" / "Strings" / "frissites"
    assert not gyoker.exists() or [x.name for x in gyoker.iterdir()] == []


def test_cli_telepit_bootstrap_hibakodja_atmegy(tmp_path):
    app = _hamis_bundle(tmp_path)
    with Proba(verzio="0.4.4.0") as p:
        r = _cli(app, "frissites", "--telepit", STRINGS_ALAP_URL=p.url, STUB_LOG=str(tmp_path / "l"), STUB_RC="70")
    assert r.returncode == 70 and "kész" not in r.stdout


def test_cli_elerhetetlen_hiba(tmp_path):
    app = _hamis_bundle(tmp_path)
    with Proba() as p:
        url = p.url
    r = _cli(app, "frissites", STRINGS_ALAP_URL=url)
    assert r.returncode == 1 and "hiba" in r.stderr


def test_cli_sugo_emliti_a_frissitest():
    r = subprocess.run([sys.executable, "-m", "redstring.cli", "--help"], capture_output=True, text=True, timeout=60,
                       env=dict(os.environ, PYTHONPATH=str(REPO)), cwd=str(REPO))
    assert r.returncode == 0 and "frissites" in r.stdout
    r = subprocess.run([sys.executable, "-m", "redstring.cli", "frissites", "--help"], capture_output=True, text=True, timeout=60,
                       env=dict(os.environ, PYTHONPATH=str(REPO)), cwd=str(REPO))
    assert r.returncode == 0 and "--telepit" in r.stdout


def test_strings_fut_inode_alapjan(tmp_path):
    app = tmp_path / "Strings.app"
    exe = app / "Contents" / "MacOS" / "Strings"
    exe.parent.mkdir(parents=True)
    exe.write_text("x")
    masik = tmp_path / "Mas" / "Strings.app" / "Contents" / "MacOS" / "Strings"
    masik.parent.mkdir(parents=True)
    masik.write_text("y")
    ps_fut = f"  /usr/bin/foo\n{exe}\n"
    assert cli.strings_fut(app, ps_fut) is True                                         # pozitív kontroll
    assert cli.strings_fut(app, f"/usr/bin/foo\n{masik}\n") is False                     # másik telepítés futása nem akadály
    assert cli.strings_fut(app, "") is False
    szimlink = tmp_path / "Link" / "Strings.app"
    szimlink.parent.mkdir()
    szimlink.symlink_to(app)
    assert cli.strings_fut(app, f"{szimlink}/Contents/MacOS/Strings\n") is True          # más úton ugyanaz a fájl
    assert cli.strings_fut(tmp_path / "Nincs.app", ps_fut) is False                      # nincs futtatható fájl


# ------------------------------------------------------------------------------------------ RS-FRISSITES-2

import fcntl  # noqa: E402


@pytest.fixture
def munkas_zar(tmp_path):
    """Egy „élő” kutatás-munkás: a `<adatmappa>/kutatas/.munkas.lock` foglalt (flock), mint a valódi munkásnál."""
    fds = []

    def foglal(adatmappa: Path):
        mappa = adatmappa / "kutatas"
        mappa.mkdir(parents=True, exist_ok=True)
        fd = os.open(mappa / ".munkas.lock", os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fds.append(fd)
        return fd
    yield foglal
    for fd in fds:
        os.close(fd)


def test_kutatas_fut_futo_kutatas_munkasnal_letolt_409_es_get_jelzi(tmp_path, monkeypatch, munkas_zar):
    fr = Frissito(publikus=True, verzio=NYITO, mappa=tmp_path / "as", ora=Ora(), idokorlat=3.0)
    k = korny(tmp_path, fr)
    with Proba(verzio="0.4.4.0", zip_bajt=b"zzz") as p:
        cel(monkeypatch, p)
        kod, a = hiv(k, "POST", "/frissites/keres", {})
        assert a["kutatas_fut"] is False, "munkás nélkül nem jelez"
        munkas_zar(k.mappa)
        kod, a = hiv(k, "GET", "/frissites")
        assert kod == 200 and a["kutatas_fut"] is True
        szamlalo = p.szamlalo
        e = kod_hiba(k, "POST", "/frissites/letolt", {})
        assert e.kod == 409 and "Kutasd ki" in e.uzenet
        assert p.szamlalo == szamlalo, "a 409 előtt hálózati hívás sem megy"
        assert not (fr.letoltes_mappa() / "0.4.4.0").exists()


def test_kutatas_fut_munkas_nelkul_a_letoltes_rendben_es_az_el_ellenorzes_nem_hoz_letre_semmit(tmp_path, monkeypatch):
    fr = Frissito(publikus=True, verzio=NYITO, mappa=tmp_path / "as", ora=Ora(), idokorlat=3.0)
    k = korny(tmp_path, fr)
    with Proba(verzio="0.4.4.0", zip_bajt=b"zzz") as p:
        cel(monkeypatch, p)
        hiv(k, "POST", "/frissites/keres", {})
        kod, r = hiv(k, "POST", "/frissites/letolt", {})
        assert (kod, r) == (200, {"kesz": True, "verzio": "0.4.4.0"})
    assert not (k.mappa / "kutatas").exists(), "az olvasó ellenőrzés nem hozza létre a kutatás mappát / zárat"


def test_kutatas_fut_zar_elengedese_utan_megint_szabad(tmp_path, munkas_zar):
    from redstring import kutatas
    mappa = tmp_path / "adat"
    assert kutatas.munkas_fut(mappa) is False
    fd = munkas_zar(mappa)
    assert kutatas.munkas_fut(mappa) is True
    fcntl.flock(fd, fcntl.LOCK_UN)
    assert kutatas.munkas_fut(mappa) is False


def test_naplo_az_uj_verzio_fut_es_hiba_sor_van_akkor_is_siker(f):
    _naplo(f, FEJ + "Strings telepítő: kész\n✅ Strings 0.4.4.0 telepítve\n[HIBA] az open nem indította az appot\n")
    fr = Frissito(publikus=True, verzio="0.4.4.0", mappa=f.mappa(), ora=f._ora)
    e = fr.allapot()["utolso_eredmeny"]
    assert e["ok"] is True and e["szoveg"] == "0.4.3.8 → 0.4.4.0 (az újraindítás kézzel kellett)"
    # a régi verzió fut: a hiba valódi hiba marad
    assert f.allapot()["utolso_eredmeny"]["ok"] is False


def test_fojtas_nem_irhato_allapotfajlnal_is_legfeljebb_egy_halozati_hivas(tmp_path, monkeypatch):
    mappa = tmp_path / "as"
    mappa.mkdir()
    ora = Ora()
    fr = Frissito(publikus=True, verzio=NYITO, mappa=mappa, ora=ora, idokorlat=3.0)
    mappa.chmod(0o500)                                    # nem írható: az állapotfájl nem mentődik
    try:
        if os.access(str(mappa), os.W_OK):
            pytest.skip("a mappa root-ként is írható")
        with Proba(verzio="0.4.4.0") as p:
            cel(monkeypatch, p)
            for _ in range(4):
                fr.allapot(hatter=True)
                fr.var(5)
            assert p.szamlalo == 1, "memóriában jegyzett próbálkozás: nincs újabb hívás"
            ora.t += 25 * 3600
            fr.allapot(hatter=True)
            fr.var(5)
            assert p.szamlalo == 2, "24 óra után újra próbálkozhat"
    finally:
        mappa.chmod(0o700)


def test_takaritas_a_futo_verzio_vagy_regebbi_letoltes_torlodik_az_ujabb_es_a_naplo_marad(f, tmp_path, monkeypatch):
    gy = f.letoltes_mappa()
    for v in ("0.4.3.7", "0.4.3.8", "0.4.4.0"):
        (gy / v).mkdir(parents=True)
        (gy / v / "x").write_text(v)
    (gy / "naplo.txt").write_text("napló")
    kulso = tmp_path / "kulso"
    kulso.mkdir()
    (kulso / "ne-torold").write_text("x")
    (gy / "0.4.3.5").symlink_to(kulso)                    # szimlinket nem követ: a mutatott mappa érintetlen
    f.auto_allit(False)
    f.allapot(hatter=True)                                # a GET takarít
    assert _tartalom(gy) == ["0.4.3.5", "0.4.4.0", "naplo.txt"]
    assert (kulso / "ne-torold").exists()


def test_takaritas_belso_buildben_a_get_nem_takarit(tmp_path):
    fr = Frissito(publikus=False, verzio=NYITO, mappa=tmp_path / "as", ora=Ora())
    (fr.letoltes_mappa() / "0.4.3.7").mkdir(parents=True)
    fr.allapot(hatter=True)
    assert (fr.letoltes_mappa() / "0.4.3.7").exists()
