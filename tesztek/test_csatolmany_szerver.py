"""A csatolmány-végpontok HTTP-szállítása (`redstring.szerver`): törzs-határok (20 MB a `csatolmany` POST-ra, 4 MB
máshol), Content-Type (415), Origin / Host védelem, a `Sec-Fetch-Site` szabály, a nyers (bináris) válaszok fejlécei
(egyetlen `Cache-Control`, `nosniff`, `Content-Security-Policy`). Szabad porton, ideiglenes mappán; hálózat nincs."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import threading
from pathlib import Path
from urllib import parse

import pytest

from redstring import szerver, tarolo

PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 8
JPG = b"\xff\xd8\xff\xe0" + b"jpg" * 40


class Valasz:
    def __init__(self, kod, fejlecek, torzs):
        self.kod, self.fejlecek, self.torzs = kod, fejlecek, torzs
        self.egy = {k.lower(): v for k, v in fejlecek}

    def db(self, nev: str) -> int:
        return sum(1 for k, _ in self.fejlecek if k.lower() == nev.lower())

    @property
    def json(self):
        return json.loads(self.torzs.decode("utf-8"))


class Kliens:
    def __init__(self, port):
        self.port = port

    def kerd(self, metodus, ut, torzs=None, fejlec=None, host=None):
        kapcsolat = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            fej = dict(fejlec or {})
            if metodus not in ("GET", "HEAD") and not {k.lower() for k in fej} & {"origin", "sec-fetch-site"}:
                fej["Sec-Fetch-Site"] = "same-origin"     # a böngészős felület így kérdez; fejléc nélkül a szerver elutasít (CSRF-védelem)
            if host is not None:
                fej["Host"] = host
            kapcsolat.request(metodus, ut, body=torzs, headers=fej)
            v = kapcsolat.getresponse()
            return Valasz(v.status, v.getheaders(), v.read())
        finally:
            kapcsolat.close()

    def kep_fel(self, bajtok, nev="fo", tipus="image/png", fejlec=None):
        return self.kerd("POST", f"/api/tabla/{nev}/csatolmany", bajtok, dict({"Content-Type": tipus}, **(fejlec or {})))

    def json_post(self, ut, adat, fejlec=None):
        return self.kerd("POST", ut, json.dumps(adat).encode(), dict({"Content-Type": "application/json"}, **(fejlec or {})))


@pytest.fixture
def kliens(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    s = szerver.epit(tmp_path / "adat", web, 0, felfedo=lambda ut: None)
    szal = threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    szal.start()
    try:
        yield Kliens(s.server_address[1])
    finally:
        s.shutdown()
        s.server_close()
        szal.join(10)


@pytest.fixture
def vilag(tmp_path, kliens):
    gyoker = (tmp_path / "vilag").resolve()
    (gyoker / "mappa").mkdir(parents=True)
    (gyoker / "mappa" / "a.txt").write_text("alma", encoding="utf-8")
    (gyoker / "mappa" / "k.png").write_bytes(PNG)
    (gyoker / "titok.txt").write_text("TITOK", encoding="utf-8")
    t = tarolo.ures_tabla("T")
    t["kartyak"] = [{"id": "k-1", "x": 0, "y": 0, "cim": "K", "linkek": [{"id": "l-1", "tipus": "mappa", "url": str(gyoker / "mappa")}]}]
    tarolo.ir(tmp_path / "adat", "fo", t, tarolo.aktualis_verzio(tmp_path / "adat", "fo"))
    return gyoker


def lek(**kv) -> str:
    return parse.urlencode(kv)


# ------------------------------------------------------------------------------- feltöltés / letöltés

def test_feltoltes_letoltes_bajtra_azonos_es_a_fejlecek(kliens):
    v = kliens.kep_fel(PNG)
    assert v.kod == 201 and set(v.json) == {"azon", "url", "meret", "tipus"} and v.json["tipus"] == "image/png"
    assert v.egy["content-type"] == "application/json; charset=utf-8" and v.egy["x-content-type-options"] == "nosniff"
    le = kliens.kerd("GET", f"/api/tabla/fo/csatolmany/{v.json['azon']}")
    assert le.kod == 200 and le.torzs == PNG and le.egy["content-type"] == "image/png"
    assert le.egy["cache-control"] == "private, max-age=31536000, immutable" and le.db("cache-control") == 1
    assert le.egy["x-content-type-options"] == "nosniff" and le.db("x-content-type-options") == 1
    assert le.egy["content-security-policy"] == "default-src 'none'; sandbox; frame-ancestors 'none'"
    assert le.egy["referrer-policy"] == "strict-origin-when-cross-origin" and int(le.egy["content-length"]) == len(PNG)
    assert kliens.kep_fel(PNG).json == v.json


def test_a_hamis_tartalom_415_es_a_hibavalasz_json(kliens):
    for tartalom, tipus in ((b"<html>", "image/png"), (b"GIF", "image/gif"), (b"x" * 500, "application/octet-stream")):
        v = kliens.kep_fel(tartalom, tipus=tipus)
        assert v.kod == 415 and v.egy["content-type"] == "application/json; charset=utf-8" and v.json["hiba"]
    v = kliens.kerd("GET", "/api/tabla/fo/csatolmany/0123456789abcdef.png")
    assert v.kod == 404 and v.egy["content-type"] == "application/json; charset=utf-8"
    assert kliens.kerd("GET", "/api/tabla/fo/csatolmany/rossz").kod == 400


def test_tul_nagy_kep_413_a_hatar_20_mb(kliens):
    hatar = PNG + b"\x00" * (20_000_000 - len(PNG))
    v = kliens.kep_fel(hatar)
    assert v.kod == 201 and v.json["meret"] == 20_000_000
    le = kliens.kerd("GET", f"/api/tabla/fo/csatolmany/{v.json['azon']}")
    assert hashlib.sha256(le.torzs).hexdigest() == hashlib.sha256(hatar).hexdigest()
    v = kliens.kep_fel(hatar + b"\x00")
    assert v.kod == 413 and v.json["hiba"]
    assert kliens.kerd("GET", "/api/egeszseg").kod == 200                          # a szerver él


def _fejlec_szerinti(kliens, ut, hossz, tipus, kuldott=b"{}"):
    """Csak a fejléc állítja a hosszat (`hossz`), a törzsből alig megy ki valami: a szervernek a fejléc alapján, a törzs
    beolvasása ELŐTT kell döntenie (különben vár a hiányzó bájtokra → időtúllépés)."""
    kapcsolat = http.client.HTTPConnection("127.0.0.1", kliens.port, timeout=5)
    try:
        kapcsolat.putrequest("POST", ut)
        kapcsolat.putheader("Content-Type", tipus)
        kapcsolat.putheader("Content-Length", str(hossz))
        kapcsolat.putheader("Sec-Fetch-Site", "same-origin")
        kapcsolat.endheaders()
        kapcsolat.send(kuldott)
        return kapcsolat.getresponse().status
    finally:
        kapcsolat.close()


def test_a_torzs_hatar_a_fejlecbol_dol_el_a_beolvasas_elott(kliens):
    assert _fejlec_szerinti(kliens, "/api/tabla/fo/csatolmany", 20_000_001, "image/png") == 413
    assert _fejlec_szerinti(kliens, "/api/tabla/fo/csatolmany", 100_000_000, "image/png") == 413
    assert _fejlec_szerinti(kliens, "/api/tabla/fo/kartya", 4_000_001, "application/json") == 413
    assert _fejlec_szerinti(kliens, "/api/tabla/fo/csatolmany-utbol", 5_000_000, "application/json") == 413
    assert _fejlec_szerinti(kliens, "/api/tabla/fo/csatolmany", 20_000_000, "text/plain") == 415   # a típus is a beolvasás előtt


def test_a_tobbi_vegpont_hatara_marad_4_mb(kliens):
    nagy = b" " * 4_000_001
    for ut in ("/api/tabla/fo/kartya", "/api/tabla/fo/csatolmany-utbol", "/api/tabla/fo/export", "/api/felfed"):
        v = kliens.kerd("POST", ut, nagy, {"Content-Type": "application/json"})
        assert v.kod == 413, ut
    v = kliens.kerd("PUT", "/api/tabla/fo", nagy, {"Content-Type": "application/json"})
    assert v.kod == 413
    v = kliens.kerd("POST", "/api/tabla/fo/kartya", b" " * 5_000_000, {"Content-Type": "image/png"})
    assert v.kod == 413                                                              # a képhatár csak a csatolmany-ra áll


def test_content_type_415_a_kepfeltolteson(kliens):
    for tipus in ("text/plain", "application/json", "multipart/form-data; boundary=x"):
        assert kliens.kep_fel(PNG, tipus=tipus).kod == 415, tipus
    assert kliens.kerd("POST", "/api/tabla/fo/csatolmany", PNG, {}).kod == 415        # nincs Content-Type
    for tipus in ("image/jpeg", "application/octet-stream", "IMAGE/PNG; x=y"):
        assert kliens.kep_fel(JPG, tipus=tipus).kod == 201, tipus
    # a JSON-végpontok továbbra is csak application/json-t fogadnak — a képtípus ott nem jó
    v = kliens.kerd("POST", "/api/tabla/fo/kartya", b'{"cim": "x"}', {"Content-Type": "image/png"})
    assert v.kod == 415 and v.json["hiba"] == "a Content-Type application/json kell legyen"


def test_ures_torzs_400_nincs_content_type_kerdes(kliens):
    v = kliens.kerd("POST", "/api/tabla/fo/csatolmany", None, {"Content-Length": "0"})
    assert v.kod == 400


def test_origin_es_host_vedelem_a_csatolmany_veglepontokon(kliens, vilag):
    azon = kliens.kep_fel(PNG).json["azon"]
    v = kliens.kep_fel(PNG, fejlec={"Origin": "http://evil.com"})
    assert v.kod == 403
    assert kliens.json_post("/api/tabla/fo/csatolmany-utbol", {"ut": str(vilag / "mappa" / "k.png")},
                            {"Origin": "http://evil.com"}).kod == 403
    assert kliens.kep_fel(PNG, fejlec={"Origin": f"http://127.0.0.1:{kliens.port}"}).kod == 201
    for ut in (f"/api/tabla/fo/csatolmany/{azon}", "/api/fajl?" + lek(tabla="fo", ut=str(vilag / "mappa" / "a.txt")),
               "/api/mappa?" + lek(tabla="fo", ut=str(vilag / "mappa"))):
        assert kliens.kerd("GET", ut, host="evil.com").kod == 403, ut                   # DNS-rebinding: idegen Host
        assert kliens.kerd("GET", ut, host=f"127.0.0.1:{kliens.port + 1}").kod == 403, ut
        assert kliens.kerd("GET", ut, host=f"localhost:{kliens.port}").kod == 200, ut


def test_csatolmany_utbol_http(kliens, vilag):
    v = kliens.json_post("/api/tabla/fo/csatolmany-utbol", {"ut": str(vilag / "mappa" / "k.png")})
    assert v.kod == 201 and v.json["nev"] == "k.png" and v.json["azon"].endswith(".png")
    assert kliens.kerd("GET", f"/api/tabla/fo/csatolmany/{v.json['azon']}").torzs == PNG
    assert kliens.json_post("/api/tabla/fo/csatolmany-utbol", {"ut": str(vilag / "mappa" / "a.txt")}).kod == 415
    assert kliens.json_post("/api/tabla/fo/csatolmany-utbol", {"ut": str(vilag / "nincs.png")}).kod == 404


# -------------------------------------------------------------------------------- fájl / mappa / nyers

def test_fajl_mappa_nyers_http_es_fejlecek(kliens, vilag):
    m = vilag / "mappa"
    v = kliens.kerd("GET", "/api/fajl?" + lek(tabla="fo", ut=str(m / "a.txt")))
    assert v.kod == 200 and v.json["szoveg"] == "alma" and v.egy["cache-control"] == "no-store" and v.db("cache-control") == 1
    assert v.egy["x-content-type-options"] == "nosniff"
    v = kliens.kerd("GET", "/api/mappa?" + lek(tabla="fo", ut=str(m)))
    assert v.kod == 200 and [e["nev"] for e in v.json["elemek"]] == ["a.txt", "k.png"] and v.egy["cache-control"] == "no-store"
    v = kliens.kerd("GET", "/api/fajl/nyers?" + lek(tabla="fo", ut=str(m / "k.png")))
    assert v.kod == 200 and v.torzs == PNG and v.egy["content-type"] == "image/png"
    assert v.egy["content-security-policy"] == "default-src 'none'; sandbox; frame-ancestors 'none'" and v.egy["x-content-type-options"] == "nosniff"
    assert v.egy["cache-control"] == "no-store" and v.db("cache-control") == 1
    assert kliens.kerd("GET", "/api/fajl/nyers?" + lek(tabla="fo", ut=str(m / "a.txt"))).kod == 415


def test_403_csatolatlan_http_es_metodus_405(kliens, vilag):
    for ut in ("/api/fajl", "/api/fajl/nyers", "/api/mappa"):
        v = kliens.kerd("GET", ut + "?" + lek(tabla="fo", ut=str(vilag / "titok.txt")))
        assert v.kod == 403 and "TITOK" not in v.torzs.decode() and v.json["hiba"], ut
        v = kliens.kerd("POST", ut, b"{}", {"Content-Type": "application/json"})
        assert v.kod == 405 and v.egy["allow"] == "GET", ut


def test_sec_fetch_site_http(kliens, vilag):
    m = vilag / "mappa"
    azon = kliens.kep_fel(PNG).json["azon"]
    utak = ["/api/fajl?" + lek(tabla="fo", ut=str(m / "a.txt")), "/api/fajl/nyers?" + lek(tabla="fo", ut=str(m / "k.png")),
            "/api/mappa?" + lek(tabla="fo", ut=str(m)), f"/api/tabla/fo/csatolmany/{azon}"]
    for ut in utak:
        for ertek in ("cross-site", "same-site", "none"):
            v = kliens.kerd("GET", ut, fejlec={"Sec-Fetch-Site": ertek})
            assert v.kod == 403 and v.json["hiba"], (ut, ertek)
        assert kliens.kerd("GET", ut, fejlec={"Sec-Fetch-Site": "same-origin"}).kod == 200, ut
        assert kliens.kerd("GET", ut).kod == 200, ut                                   # fejléc nélkül (parancssor, teszt)
    # a többi GET nem érintett: a link-felismerés és az egészség
    assert kliens.kerd("GET", "/api/egeszseg", fejlec={"Sec-Fetch-Site": "cross-site"}).kod == 200
