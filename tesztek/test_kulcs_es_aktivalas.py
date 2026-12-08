"""A bundle-ből futó szerver kulcs nélkül nem indul (mélységi védelem); mappa-aktiválás, sérült beállításfájl, minimális egészség-válasz.
Ideiglenes könyvtárak / port 0 — élő adathoz nem nyúl."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import redstring
from redstring import szerver

CSOMAG = Path(redstring.__file__).resolve().parent


def _bundle(tmp_path: Path, beallitas: dict | None) -> Path:
    """Egy bundle-elrendezés: <tmp>/Contents/Resources/{app/redstring, beallitas.json}; visszaadja a csomag mappáját."""
    res = tmp_path / "Strings.app" / "Contents" / "Resources"
    cel = res / "app" / "redstring"
    shutil.copytree(CSOMAG, cel, ignore=shutil.ignore_patterns("__pycache__"))
    if beallitas is not None:
        (res / "beallitas.json").write_text(json.dumps(beallitas), encoding="utf-8")
    return cel


def test_kulcs_kotelezo_csak_a_felhasznalonkenti_bundle_ben(tmp_path):
    assert szerver.kulcs_kotelezo(_bundle(tmp_path / "a", {"port_felhasznalonkent": True})) is True
    assert szerver.kulcs_kotelezo(_bundle(tmp_path / "b", {"port_felhasznalonkent": False})) is False   # belső build
    assert szerver.kulcs_kotelezo(_bundle(tmp_path / "c", None)) is False                                  # nincs beállításfájl
    assert szerver.kulcs_kotelezo(CSOMAG) is False                                                         # fejlesztői klón
    rossz = _bundle(tmp_path / "d", {})
    (rossz.parent.parent / "beallitas.json").write_text("nem json", encoding="utf-8")
    assert szerver.kulcs_kotelezo(rossz) is False
    # nem bundle-elrendezés: a mellette lévő beallitas.json nem számít
    laza = tmp_path / "e" / "app" / "redstring"
    laza.mkdir(parents=True)
    (laza.parent.parent / "beallitas.json").write_text('{"port_felhasznalonkent": true}', encoding="utf-8")
    assert szerver.kulcs_kotelezo(laza) is False


def _futtat(csomag: Path, *argv: str, tmp: Path) -> subprocess.CompletedProcess:
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp / "home"), "PYTHONPATH": str(csomag.parent),
           "PYTHONDONTWRITEBYTECODE": "1", "REDSTRING_MAPPA": str(tmp / "adat")}
    return subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
                           "from redstring import szerver; sys.exit(szerver.main(sys.argv[2:]))", str(csomag.parent), *argv],
                          env=env, capture_output=True, text=True, timeout=60)


def test_bundle_szerver_kulcs_nelkul_nem_indul_fejleszto_klon_igen(tmp_path):
    bundle = _bundle(tmp_path, {"port_felhasznalonkent": True})
    r = _futtat(bundle, "--port", "0", "--idle", "1", tmp=tmp_path)
    assert r.returncode == 1 and "kulcs nélkül nem indítható" in r.stderr and not (tmp_path / "adat").exists(), r.stderr
    # kulcsfájllal (érvénytelen is): a kulcs-ág dolgozik, nem ez a hiba
    r = _futtat(bundle, "--port", "0", "--kulcs-fajl", str(tmp_path / "nincs"), tmp=tmp_path)
    assert r.returncode == 1 and "kulcsfájl nem használható" in r.stderr
    # fejlesztői klón (a beállításfájl nélküli csomag): kulcs nélkül indul, az --idle után kilép rc=0
    klon = _bundle(tmp_path / "klon", None)
    (tmp_path / "klon" / "Strings.app" / "Contents" / "Resources" / "app" / "web").mkdir()
    r = _futtat(klon, "--port", "0", "--idle", "0.5", "--web", str(klon.parent / "web"), tmp=tmp_path / "klon")
    assert r.returncode == 0, r.stderr


# ------------------------------------------------------------------ mappa-aktiválás, szimlinkes saját alkönyvtár

import http.client
import threading

from redstring import beallitasok, tarolo


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.delenv("REDSTRING_MAPPA", raising=False)
    monkeypatch.setenv("REDSTRING_KUTATAS", "ki")
    return h


@pytest.mark.parametrize("nev", tarolo.SAJAT_ALKONYVTARAK)
def test_a_mutato_nem_aktival_szimlinkes_alkonyvtaru_mappat(home, tmp_path, nev):
    uj, kinn = home / "Uj", tmp_path / "kinn"
    uj.mkdir()
    kinn.mkdir()
    (uj / nev).symlink_to(kinn, target_is_directory=True)
    with pytest.raises(tarolo.MappaHiba):                                                # a közös ellenőrző a mutató írásakor is fut
        tarolo.mutato_ir(uj)
    tarolo._mutato_ir({"kovetkezo": str(uj)})                                            # kézzel írt / régi mutató: az aktiválás is elutasít
    with pytest.raises(tarolo.MappaHiba) as e:
        tarolo.mutato_leptet()
    assert nev in str(e.value) and "szimlink" in str(e.value) and "mappa-alap" in str(e.value)
    assert tarolo.mutato_olvas() is None and tarolo.mutato_kovetkezo() == str(uj)        # nem lépett, a kérés megmaradt
    assert szerver.main(["--port", "0"]) == 1                                             # a szerver hangosan nem indul
    assert list(kinn.iterdir()) == []
    (uj / nev).unlink()                                                                  # pozitív kontroll: javítva lép
    assert tarolo.mutato_leptet() == str(uj)


@pytest.mark.parametrize("nev", ("tablak", "mentesek", "csatolmanyok", "export", "kutatas"))
def test_a_tarolo_nem_koveti_a_szimlinkes_alkonyvtarat(tmp_path, nev):
    from redstring import export, kutatas
    mappa, kinn = tmp_path / "adat", tmp_path / "kinn"
    mappa.mkdir()
    kinn.mkdir()
    (mappa / nev).symlink_to(kinn, target_is_directory=True)
    for muvelet in (lambda: tarolo.ir(mappa, "fo", tarolo.ures_tabla(), None), lambda: tarolo.olvas(mappa, "fo"),
                    lambda: tarolo.lista(mappa), lambda: tarolo.biztosit_alap(mappa),
                    lambda: export.alap_ut(mappa, "fo"), lambda: kutatas.kutatas_mappa(mappa)):
        with pytest.raises(tarolo.AlkonyvtarHiba):
            muvelet()
    assert list(kinn.iterdir()) == []                                                    # a gyökéren kívülre semmi sem került
    (mappa / nev).unlink()
    tarolo.ir(mappa, "fo", tarolo.ures_tabla(), None)                                    # pozitív kontroll: valódi mappával megy
    assert tarolo.olvas(mappa, "fo")[0]["cim"]


# ------------------------------------------------------------------ sérült beállításfájl → a kutatás KI (fail-closed)

@pytest.mark.parametrize("tartalom", (b"{nem json", b"[]", b'{"kutatas": "igen"}', b"\xff\xfe", b" " * 70_000))
def test_serult_beallitasfajlnal_a_kutatas_ki_es_jelzi(tmp_path, tartalom):
    (tmp_path / "beallitasok.json").write_bytes(tartalom)
    b, hiba = beallitasok.betolt(tmp_path)
    assert b["kutatas"] is False and hiba and "sérült" in hiba
    assert beallitasok.kutatas_ki(tmp_path) is True
    (tmp_path / "beallitasok.json").unlink()                                             # pozitív kontroll: a hiányzó fájl = alap (be)
    b, hiba = beallitasok.betolt(tmp_path)
    assert b["kutatas"] is True and hiba is None and beallitasok.kutatas_ki(tmp_path) is False
    (tmp_path / "beallitasok.json").write_text('{"kutatas": false}', encoding="utf-8")   # a tudatos kikapcsolás nem hiba
    assert beallitasok.betolt(tmp_path) == (dict(beallitasok.ALAP, kutatas=False), None)


def test_a_panel_es_az_egeszseg_jelzi_a_serult_beallitasfajlt(tmp_path, monkeypatch):
    from redstring.api import Kornyezet, kezel
    monkeypatch.delenv("REDSTRING_KUTATAS", raising=False)
    korny = Kornyezet(tmp_path, elerheto=lambda: (True, ""))
    (tmp_path / "beallitasok.json").write_text("{nem json", encoding="utf-8")
    kod, panel = kezel(korny, "GET", "/beallitasok", "", None, None)
    assert kod == 200 and panel["kutatas"]["kapcsolo"] is False and "sérült" in panel["kutatas"]["beallitas_hiba"]
    kod, eg = kezel(korny, "GET", "/egeszseg", "", None, None)
    assert eg["kutatas_allapot"] == "nincs" and "sérült" in eg["kutatas_ok"]
    kezel(korny, "POST", "/beallitasok", "", b'{"kutatas": true}', {"origin": None, "sec-fetch-site": "same-origin"})
    assert beallitasok.fajl_hiba(tmp_path) is None and beallitasok.olvas(tmp_path)["kutatas"] is True   # a kapcsoló javít


# ------------------------------------------------------------------ kulcs nélkül (süti nélkül) minimális egészség-válasz

def _kerd(port, ut, fej=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        c.request("GET", ut, headers=fej or {})
        r = c.getresponse()
        return r.status, r.read()
    finally:
        c.close()


def test_kulcs_nelkul_az_egeszseg_csak_a_minimumot_adja(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("x", encoding="utf-8")
    kulcs = "cd" * 32
    s = szerver.epit(tmp_path / "adat", web, 0, kulcs=kulcs)
    threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    try:
        port = s.server_address[1]
        nonce = "0123456789abcdef" * 2
        kod, torzs = _kerd(port, f"/api/egeszseg?nonce={nonce}")
        adat = json.loads(torzs)
        assert kod == 200 and set(adat) == {"app", "bizonyitek"} and adat["app"] == "red-string"
        assert adat["bizonyitek"] == szerver.hmac_hex(kulcs, nonce)
        assert set(json.loads(_kerd(port, "/api/egeszseg")[1])) == {"app"}                  # nonce nélkül csak az azonosító
        suti = {"Cookie": f"{szerver.SUTI_NEV}={szerver.suti_ertek(kulcs)}"}
        teljes = json.loads(_kerd(port, "/api/egeszseg", suti)[1])
        assert {"app", "verzio", "uid", "keresek", "kutatas_allapot", "kepessegek"} <= set(teljes)   # sütivel a teljes kép
        # a hitelesített 200-as válaszok számlálója (a VM-próba ebből látja, hogy a webnézet betöltött)
        assert teljes["hitelesitett"] == {"oldal": 0, "tabla": 0, "osszes": 0}                      # a pillanatkép a saját kérését még nem tartalmazza
        assert _kerd(port, "/")[0] == 401 and _kerd(port, "/api/tablak")[0] == 401
        assert _kerd(port, "/", {"Cookie": f"{szerver.SUTI_NEV}=nem-jo"})[0] == 401
        assert _kerd(port, "/", suti)[0] == 200 and _kerd(port, "/api/tablak", suti)[0] == 200
        assert _kerd(port, "/api/tabla/nincs-ilyen", suti)[0] == 404                                # nem 200: nem számít
        assert json.loads(_kerd(port, "/api/egeszseg", suti)[1])["hitelesitett"] == {"oldal": 1, "tabla": 1, "osszes": 3}
        rossz = {"Cookie": f"{szerver.SUTI_NEV}=nem-jo"}
        assert set(json.loads(_kerd(port, "/api/egeszseg", rossz)[1])) == {"app"}                    # rossz süti = nincs süti
    finally:
        s.shutdown()
        s.server_close()
