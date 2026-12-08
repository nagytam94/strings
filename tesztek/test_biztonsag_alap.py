"""Biztonsági tesztek — a legkisebb teszt, ami az adott hibát megfogja: a helyi API hitelesítése és a megszemélyesítés elleni
védelem, kattintás-eltérítés és CSRF, a Kutasd ki kikapcsolása és Pythonja, a mappa-csere hibái (szimlink, sorrend, sérült
mutató, hibaüzenet). Ideiglenes HOME / port 0 — élő adathoz nem nyúl."""
from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
import socket
import sys
import threading
from pathlib import Path

import pytest

from redstring import api, beallitasok, csatolmany, kutatas, szerver, tarolo

KULCS = "ab" * 32


def _suti(kulcs=KULCS):
    return f"{szerver.SUTI_NEV}={szerver.suti_ertek(kulcs)}"


class V:
    def __init__(self, kod, fej, torzs):
        self.kod, self.fej, self.torzs = kod, {k.lower(): v for k, v in fej}, torzs

    @property
    def json(self):
        return json.loads(self.torzs.decode("utf-8"))


def kerd(port, metodus, ut, fej=None, torzs=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        c.request(metodus, ut, body=torzs, headers=fej or {})
        r = c.getresponse()
        return V(r.status, r.getheaders(), r.read())
    finally:
        c.close()


@pytest.fixture
def futo(tmp_path):
    """Hitelesítéssel (KULCS) és anélkül induló szerver; portot ad."""
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html>x", encoding="utf-8")
    nyitott = []

    def indit(kulcs=None):
        s = szerver.epit(tmp_path / "adat", web, 0, kulcs=kulcs)
        threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        nyitott.append(s)
        return s.server_address[1]
    yield indit
    for s in nyitott:
        s.shutdown()
        s.server_close()


# ------------------------------------------------------------------ hitelesítés + megszemélyesítés

def test_kulcs_nelkuli_kerest_a_hitelesitett_szerver_elutasitja(futo):
    port = futo(KULCS)
    for ut in ("/", "/index.html", "/api/tablak", "/api/beallitasok", "/api/tabla/fo"):
        assert kerd(port, "GET", ut, {"Host": f"127.0.0.1:{port}"}).kod == 401, ut
    assert kerd(port, "GET", "/api/tablak", {"Cookie": f"{szerver.SUTI_NEV}=rossz"}).kod == 401
    assert kerd(port, "GET", "/api/tablak", {"Cookie": f"x=1; {_suti('cd' * 32)}"}).kod == 401      # másik kulcs sütije
    assert kerd(port, "GET", "/api/tablak", {"Cookie": f"x=1; {_suti()}"}).kod == 200
    assert kerd(port, "GET", "/", {"Cookie": _suti()}).kod == 200
    assert kerd(port, "POST", "/api/tabla/fo/kartya", {"Cookie": _suti(), "Sec-Fetch-Site": "same-origin"}).kod != 401
    assert kerd(port, "POST", "/api/tabla/fo/kartya", {"Sec-Fetch-Site": "same-origin"}).kod == 401


def test_az_egeszseg_hmac_bizonyitekot_ad_a_nonce_ra(futo):
    port = futo(KULCS)
    nonce = "0123456789abcdef" * 2
    v = kerd(port, "GET", f"/api/egeszseg?nonce={nonce}")
    assert v.kod == 200 and v.json["bizonyitek"] == hmac.new(KULCS.encode(), nonce.encode(), hashlib.sha256).hexdigest()
    assert "bizonyitek" not in kerd(port, "GET", "/api/egeszseg").json             # nonce nélkül nincs mit bizonyítani
    assert "bizonyitek" not in kerd(port, "GET", "/api/egeszseg?nonce=x").json       # túl rövid / rossz alakú nonce: nem felelünk
    ures = futo(None)                                                              # kulcs nélküli (belső) szerver: nincs bizonyíték, nincs 401
    assert "bizonyitek" not in kerd(ures, "GET", f"/api/egeszseg?nonce={nonce}").json
    assert kerd(ures, "GET", "/api/tablak").kod == 200


def test_a_kulcsfajl_csak_sajat_0600_kozonseges_fajl(tmp_path):
    f = tmp_path / "kulcs"
    f.write_text(KULCS, encoding="utf-8")
    f.chmod(0o644)
    with pytest.raises(OSError):
        szerver.kulcs_olvas(str(f))                                                 # mások is olvashatnák
    f.chmod(0o600)
    assert szerver.kulcs_olvas(str(f)) == KULCS
    link = tmp_path / "link"
    link.symlink_to(f)
    with pytest.raises(OSError):
        szerver.kulcs_olvas(str(link))
    f.write_text("rovid", encoding="utf-8")
    with pytest.raises(OSError):
        szerver.kulcs_olvas(str(f))
    assert szerver.main(["--port", "0", "--mappa", str(tmp_path / "a"), "--kulcs-fajl", str(tmp_path / "nincs")]) == 1


# ------------------------------------------------------------------ beágyazás és CSRF

def test_minden_valasz_tiltja_a_beagyazast(futo):
    port = futo(None)
    for ut in ("/", "/api/tablak", "/api/nincs", "/nincs-ilyen"):
        v = kerd(port, "GET", ut)
        assert v.fej["x-frame-options"] == "DENY", ut
        assert "frame-ancestors 'none'" in v.fej["content-security-policy"], ut


def test_iras_csak_sajat_origin_vagy_same_origin_fetch_metadata_mellett(futo):
    port = futo(None)
    kartya = {"Content-Type": "application/json"}
    body = json.dumps({"cim": "x"}).encode()
    assert kerd(port, "POST", "/api/tabla/fo/kartya", kartya, body).kod == 403                              # semmi sem igazolja az eredetet
    assert kerd(port, "POST", "/api/tabla/fo/kartya", dict(kartya, **{"Sec-Fetch-Site": "cross-site"}), body).kod == 403
    assert kerd(port, "POST", "/api/tabla/fo/kartya", dict(kartya, Origin="null"), body).kod == 403
    assert kerd(port, "POST", "/api/tabla/fo/kartya", dict(kartya, Origin=f"https://127.0.0.1:{port}"), body).kod == 403   # nem http
    assert kerd(port, "POST", "/api/tabla/fo/kartya", dict(kartya, Origin=f"http://127.0.0.1:{port}"), body).kod == 200
    assert kerd(port, "POST", "/api/tabla/fo/kartya", dict(kartya, **{"Sec-Fetch-Site": "same-origin"}), body).kod == 200


def test_a_mellekhatasos_get_idegen_eredetrol_nem_fut(futo):
    port = futo(None)
    for ut in ("/api/link?url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3DdQw4w9WgXcQ", "/api/tabla/fo/kutatas"):
        assert kerd(port, "GET", ut, {"Sec-Fetch-Site": "cross-site"}).kod == 403, ut
        assert kerd(port, "GET", ut, {"Sec-Fetch-Site": "same-site"}).kod == 403, ut


# ------------------------------------------------------------------ a Kutasd ki kikapcsolása és Pythonja

def _kerelem(mappa):
    tarolo.ir(mappa, "fo", dict(tarolo.ures_tabla(), kartyak=[{"id": "k-a", "cim": "Téma", "x": 0, "y": 0, "pontok": []}]), None)
    return kutatas.kerelem_letrehoz(mappa, "fo", "k-a", None)


class Szamlalo:
    def __init__(self):
        self.hivasok = 0

    def __call__(self, tema):
        self.hivasok += 1
        raise kutatas.KutatoHiba("nem fut")


def test_kikapcsolt_kutatasnal_a_munkas_nem_dolgozik_es_a_sor_var_marad(tmp_path, monkeypatch):
    mappa = tmp_path / "adat"
    k = _kerelem(mappa)
    monkeypatch.setattr(kutatas, "_auth_ellenorzes", lambda: (False, "teszt"))
    for ki in ("env", "kapcsolo"):
        monkeypatch.delenv("REDSTRING_KUTATAS", raising=False)
        if ki == "env":
            monkeypatch.setenv("REDSTRING_KUTATAS", "ki")
        else:
            beallitasok.ir(mappa, {"kutatas": False})
        kutato = Szamlalo()
        assert kutatas.munkas(mappa, kutato) == 0 and kutato.hivasok == 0, ki
        assert next(x for x in kutatas._mind(mappa) if x["id"] == k["id"])["allapot"] == "var", ki
    monkeypatch.delenv("REDSTRING_KUTATAS", raising=False)
    beallitasok.ir(mappa, {"kutatas": True})
    kutato = Szamlalo()
    kutatas.munkas(mappa, kutato)
    assert kutato.hivasok == 1                                                      # pozitív kontroll: bekapcsolva dolgozik


def test_kikapcsolt_kutatasnal_a_szerver_indulasa_nem_inditja_a_munkast_a_panel_szunetelest_mutat(tmp_path, monkeypatch):
    mappa = tmp_path / "adat"
    _kerelem(mappa)
    web = tmp_path / "web"
    web.mkdir()
    monkeypatch.setattr(kutatas, "_auth_ellenorzes", lambda: (False, "teszt"))
    monkeypatch.delenv("REDSTRING_KUTATAS", raising=False)
    beallitasok.ir(mappa, {"kutatas": False})
    indult = []
    s = szerver.epit(mappa, web, 0, munkas_indit=lambda m: indult.append(m))
    try:
        assert indult == []
        kod, valasz = api.kezel(s.korny, "GET", "/tabla/fo/kutatas")                # a gazdátlan sor sem indít
        assert kod == 200 and valasz["szunetel"] is True and indult == []
    finally:
        s.server_close()
    beallitasok.ir(mappa, {"kutatas": True})
    s = szerver.epit(mappa, web, 0, munkas_indit=lambda m: indult.append(m))
    try:
        assert len(indult) == 1                                                     # pozitív kontroll
        assert "szunetel" not in api.kezel(s.korny, "GET", "/tabla/fo/kutatas")[1]
    finally:
        s.server_close()


def test_a_munkas_a_szerverrel_azonos_pythont_hasznalja_es_a_kutato_nem_kapja_a_memoriat(monkeypatch):
    monkeypatch.setattr(os, "access", lambda *a, **k: True)                          # akkor is, ha a Homebrew-Python „létezik”
    assert kutatas._python() == sys.executable
    assert kutatas.kutato_kornyezet({"HOME": "/h"})["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1"


# ------------------------------------------------------------------ mappa-csere

@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.delenv("REDSTRING_MAPPA", raising=False)
    return h


def test_a_masolas_nem_koveti_a_cel_szimlinkjet(home, tmp_path):
    regi, uj, kinn = tmp_path / "regi", tmp_path / "uj", tmp_path / "kinn"
    tarolo.ir(regi, "fo", tarolo.ures_tabla(), None)
    uj.mkdir()
    kinn.mkdir()
    (uj / "tablak").symlink_to(kinn, target_is_directory=True)                       # előkészített cél: a gyökéren kívülre mutat
    eredmeny = beallitasok.masol(regi, uj)
    assert list(kinn.iterdir()) == []                                               # semmi sem került a gyökéren kívülre
    assert eredmeny["kihagyott"] >= 1


def test_a_masolas_nem_koveti_a_beagyazott_cel_szimlinket_sem(home, tmp_path):
    regi, uj, kinn = tmp_path / "regi", tmp_path / "uj", tmp_path / "kinn"
    tarolo.ir(regi, "fo", tarolo.ures_tabla(), None)
    (regi / "csatolmanyok" / "fo").mkdir(parents=True)
    (regi / "csatolmanyok" / "fo" / "a.png").write_bytes(b"x")
    (uj / "csatolmanyok").mkdir(parents=True)
    kinn.mkdir()
    (uj / "csatolmanyok" / "fo").symlink_to(kinn, target_is_directory=True)
    beallitasok.masol(regi, uj)
    assert list(kinn.iterdir()) == []
    assert (uj / "tablak" / "fo.json").is_file()                                    # a többi rész átmegy


def test_a_csatolt_mappa_listaja_nem_adja_a_szimlink_celjanak_adatait(tmp_path):
    kinn = tmp_path / "kinn.txt"
    kinn.write_bytes(b"x" * 12345)
    os.utime(kinn, (1_000_000_000, 1_000_000_000))
    gyoker = tmp_path / "gy"
    gyoker.mkdir()
    (gyoker / "link").symlink_to(kinn)
    fd = os.open(gyoker, os.O_RDONLY)
    try:
        m = csatolmany.Megnyitott(str(gyoker), fd, os.fstat(fd), str(gyoker))
        elemek = csatolmany.mappa_lista(m)["elemek"]
    finally:
        os.close(fd)
    assert [e["nev"] for e in elemek] == ["link"]
    assert elemek[0]["meret"] != 12345 and elemek[0]["modositva"] != 1_000_000_000


def test_a_serult_mappa_mutato_hangos_hiba_nem_csendes_visszaesés(home, capsys):
    ut = tarolo.mutato_ut()
    ut.parent.mkdir(parents=True)
    for rossz in (b"{nem json", b"[]", b'{"aktiv": 5}', b'{"aktiv": "relativ/ut"}', b"\xff\xfe", b" " * 5000):
        ut.write_bytes(rossz)
        with pytest.raises(tarolo.MappaHiba):
            tarolo.alap_mappa()
        assert szerver.main(["--port", "0"]) == 1
        assert "mappa-mutató" in capsys.readouterr().err
    ut.write_bytes(b'{"aktiv": ' + json.dumps(str(home / "Jo")).encode() + b"}")
    (home / "Jo").mkdir()
    assert tarolo.alap_mappa() == home / "Jo"                                       # pozitív kontroll: érvényes mutató rendben
    ut.unlink()
    assert tarolo.alap_mappa() == home / "RedString"                                # hiányzó mutató = nincs választás


def test_a_hibauzenet_a_parancs_teljes_utjat_adja(home):
    uzenet = str(tarolo.MappaHiba(str(home / "X")))
    parancs = tarolo.bin_parancs()
    assert Path(parancs.strip('"')).is_absolute() and parancs.strip('"').endswith("/bin/redstring")
    assert f"{parancs} mappa-alap" in uzenet


def test_foglalt_portnal_a_mutato_nem_lep(home):
    tarolo.mutato_ir(home / "Uj")
    (home / "Uj").mkdir()
    foglal = socket.socket()
    foglal.bind(("127.0.0.1", 0))
    foglal.listen(1)
    try:
        port = foglal.getsockname()[1]
        assert szerver.main(["--port", str(port)]) == 1
        assert tarolo.mutato_kovetkezo() == str(home / "Uj") and tarolo.mutato_olvas() is None   # nem léptetett
    finally:
        foglal.close()
    assert tarolo.mutato_leptet() == str(home / "Uj")                                # pozitív kontroll: szabad porton lép
