"""A szerver tesztjei: minden §3 út boldog ága, a védelem (403 / 413 / 415 / 404 / 405 / 409), a statikus engedélylista,
a kötelező fejlécek, az életciklus (--szulo-pid, --idle, SIGTERM). 0-s port, háttérszál, `finally`-ben leállítva;
a Finder-hívó és a YouTube-lekérő hamis — a teszt soha nem nyit ablakot és nem hív külső hálózatot."""
from __future__ import annotations

import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from redstring import VERZIO, linkek, szerver, tarolo

REPO = Path(__file__).resolve().parent.parent
VID = "dQw4w9WgXcQ"
KEP = f"https://i.ytimg.com/vi/{VID}/hqdefault.jpg"
BIZTONSAGI_FEJLECEK = {"cache-control": "no-store", "x-content-type-options": "nosniff",
                       "referrer-policy": "strict-origin-when-cross-origin"}


class Valasz:
    def __init__(self, kod, fejlecek, torzs):
        self.kod, self.fejlecek, self.torzs = kod, fejlecek, torzs

    @property
    def json(self):
        return json.loads(self.torzs.decode("utf-8"))


class Kliens:
    def __init__(self, port):
        self.port = port

    def kerd(self, metodus, ut, torzs=None, fejlec=None, nyers=None) -> Valasz:
        kapcsolat = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            fej = dict(fejlec or {})
            if metodus not in ("GET", "HEAD") and not {k.lower() for k in fej} & {"origin", "sec-fetch-site"}:
                fej["Sec-Fetch-Site"] = "same-origin"     # a böngészős felület így kérdez; fejléc nélkül a szerver elutasít (CSRF-védelem)
            adat = nyers
            if torzs is not None:
                adat = json.dumps(torzs).encode("utf-8")
                fej.setdefault("Content-Type", "application/json")
            kapcsolat.request(metodus, ut, body=adat, headers=fej)
            v = kapcsolat.getresponse()
            return Valasz(v.status, {k.lower(): w for k, w in v.getheaders()}, v.read())
        finally:
            kapcsolat.close()

    def get(self, ut, **kw):
        return self.kerd("GET", ut, **kw)

    def put(self, ut, torzs, **kw):
        return self.kerd("PUT", ut, torzs, **kw)

    def post(self, ut, torzs, **kw):
        return self.kerd("POST", ut, torzs, **kw)


class Hamis:
    """Hamis Finder-hívó és hamis YouTube-lekérő: rögzíti a hívásokat."""

    def __init__(self):
        self.felfedve, self.lekerve, self.felfedo_hiba = [], [], None

    def felfedo(self, ut):
        self.felfedve.append(ut)
        if self.felfedo_hiba:
            raise self.felfedo_hiba

    def leker(self, url, idokorlat):
        self.lekerve.append(url)
        return json.dumps({"title": "Hamis cím", "author_name": "Ő", "thumbnail_url": KEP}).encode()


def tabla_ures_kartyakkal(cim="Teszt", kartyak=2) -> dict:
    t = tarolo.ures_tabla(cim)
    t["kartyak"] = [{"id": f"k-{i}", "x": i * 10, "y": i * 10, "cim": f"K{i}"} for i in range(kartyak)]
    return t


def web_mappa(gyoker: Path, kulso: Path) -> Path:
    web = gyoker / "web"
    (web / "ui").mkdir(parents=True)
    (web / "index.html").write_text("<!doctype html><title>Strings</title>", encoding="utf-8")
    (web / "app.js").write_text("console.log('ok');", encoding="utf-8")
    (web / "app.mjs").write_text("export {};", encoding="utf-8")
    (web / "stilus.css").write_text("body{}", encoding="utf-8")
    (web / "ui" / "tokens.css").write_text(":root{}", encoding="utf-8")
    (web / "ikon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    (web / "ikon.png").write_bytes(b"\x89PNG\r\n\x1a\nxx")
    (web / "kis.ico").write_bytes(b"\x00\x00\x01\x00")
    (web / "adat.json").write_text('{"a": 1}', encoding="utf-8")
    (web / "betu.woff2").write_bytes(b"wOF2xx")
    (web / ".rejtett.html").write_text("titok", encoding="utf-8")
    (web / ".rejtett-mappa").mkdir()
    (web / ".rejtett-mappa" / "x.html").write_text("titok", encoding="utf-8")
    (web / "jegyzet.txt").write_text("nem engedélyezett", encoding="utf-8")
    (web / "futtat.py").write_text("print(1)", encoding="utf-8")
    kulso.mkdir()
    (kulso / "titok.html").write_text("KÜLSŐ TITOK", encoding="utf-8")
    (web / "link.html").symlink_to(kulso / "titok.html")
    (web / "linkmappa").symlink_to(kulso, target_is_directory=True)
    return web


@pytest.fixture
def kornyezet(tmp_path):
    """(kliens, hamis, mappa, web) — a szerver háttérszálon fut, a végén leáll."""
    mappa = tmp_path / "adat"
    web = web_mappa(tmp_path, tmp_path / "kulso")
    hamis = Hamis()
    s = szerver.epit(mappa, web, 0, felfedo=hamis.felfedo, link_leker=hamis.leker)
    szal = threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    szal.start()
    linkek._gyorsitotar.clear()
    try:
        yield Kliens(s.server_address[1]), hamis, mappa, web
    finally:
        s.shutdown()
        s.server_close()
        szal.join(10)
        linkek._gyorsitotar.clear()


@pytest.fixture
def kliens(kornyezet):
    return kornyezet[0]


# ----------------------------------------------------------------------------------------- alapok

def test_egeszseg_es_a_kotelezo_fejlecek(kliens):
    v = kliens.get("/api/egeszseg")
    assert v.kod == 200 and v.json == {"app": "red-string", "verzio": VERZIO, "keresek": 1, "uid": os.getuid(), "kepessegek": ["szin"], "kutatas_allapot": "nincs", "kutatas_ok": "a kutatás ki van kapcsolva (REDSTRING_KUTATAS=ki)"}     # az első kérés maga az egészség
    assert v.fejlecek["content-type"] == "application/json; charset=utf-8"
    for kulcs, ertek in BIZTONSAGI_FEJLECEK.items():
        assert v.fejlecek[kulcs] == ertek, kulcs
    assert VERZIO == (REPO / "VERSION").read_text().strip()


def test_keresek_szamlalo_pontosan_annyival_no_ahany_kerest_kuldtunk(kornyezet):
    kliens, _, _, _ = kornyezet

    def szamlalo():
        return kliens.get("/api/egeszseg").json["keresek"]

    elso = szamlalo()
    assert elso == 1 and isinstance(elso, int)
    kuldott = [kliens.get("/api/tablak"), kliens.get("/api/nincs"), kliens.kerd("DELETE", "/api/tablak"),
               kliens.get("/", fejlec={"Host": "evil.com"}),                                  # 403: a kérés kiszolgálva, elutasítva
               kliens.post("/api/tabla/fo/kartya", {"cim": "x"}),
               kliens.post("/api/felfed", None, nyers=b"{}", fejlec={"Content-Type": "text/plain"}),   # 415
               kliens.get("/app.js"), kliens.get("/nincs.html"),
               kliens.kerd("FOO", "/"),                                                       # 405 a stdlib hibaútján (send_error)
               kliens.get("/api/" + "a" * 70_000)]                                            # 414 ugyanott
    assert [v.kod for v in kuldott] == [200, 404, 405, 403, 200, 415, 200, 404, 405, 414]
    masodik = szamlalo()
    assert masodik == elso + len(kuldott) + 1           # a közbenső kérések + maga a második egészség-lekérés
    assert szamlalo() == masodik + 1                    # egymás után: pontosan +1


def test_keresek_szamlalo_parhuzamos_kereseknel_szalbiztos(kornyezet):
    kliens, _, _, _ = kornyezet
    elotte = kliens.get("/api/egeszseg").json["keresek"]
    with ThreadPoolExecutor(max_workers=16) as pool:
        kodok = list(pool.map(lambda i: kliens.get("/api/tablak" if i % 2 else "/api/egeszseg").kod, range(200)))
    assert kodok == [200] * 200
    assert kliens.get("/api/egeszseg").json["keresek"] == elotte + 200 + 1


def test_a_szerver_csak_a_loopbackre_kot(tmp_path):
    s = szerver.epit(tmp_path / "adat", tmp_path / "web", 0)
    try:
        assert s.server_address[0] == "127.0.0.1" and s.server_address[1] > 0
        assert (tmp_path / "adat" / "tablak" / "fo.json").exists()           # induláskor biztosit_alap
    finally:
        s.server_close()


def test_a_fejlecek_minden_valaszon_rajta_vannak(kornyezet):
    kliens, _, _, _ = kornyezet
    valaszok = [
        kliens.get("/api/egeszseg"), kliens.get("/api/tablak"), kliens.get("/api/tabla/fo"),
        kliens.get("/api/tabla/nincs"), kliens.get("/api/nincs-ilyen"), kliens.kerd("DELETE", "/api/tablak"),
        kliens.get("/", fejlec={"Host": "evil.com"}), kliens.put("/api/tabla/fo", {"x": 1}),
        kliens.post("/api/felfed", {}, fejlec={"Content-Type": "text/plain"}),
        kliens.get("/"), kliens.get("/app.js"), kliens.get("/ikon.png"), kliens.get("/nincs.html"),
        kliens.get("/api/link?url=" + "https%3A%2F%2Fexample.com"), kliens.kerd("FOO", "/"),
    ]
    assert {v.kod for v in valaszok} >= {200, 400, 403, 404, 405, 415}
    for v in valaszok:
        for kulcs, ertek in BIZTONSAGI_FEJLECEK.items():
            assert v.fejlecek.get(kulcs) == ertek, (v.kod, kulcs)


# ----------------------------------------------------------------------------------------- táblák

def test_tablak_lista(kliens):
    v = kliens.get("/api/tablak")
    assert v.kod == 200
    [fo] = v.json["tablak"]
    assert (fo["nev"], fo["cim"], fo["kartyak"], fo["tuk"], fo["madzagok"]) == ("fo", "Fő tábla", 0, 0, 0)
    assert isinstance(fo["modositva"], int)


def test_tabla_olvas_ir_es_a_valtozat(kliens):
    v = kliens.get("/api/tabla/fo")
    assert v.kod == 200 and v.json["tabla"] == tarolo.ures_tabla()
    ver0 = v.json["verzio"]
    assert kliens.get("/api/tabla/fo/verzio").json == {"verzio": ver0}
    uj = tabla_ures_kartyakkal()
    w = kliens.put("/api/tabla/fo", {"tabla": uj, "elozo": ver0})
    assert w.kod == 200 and w.json["valtozott"] is True and w.json["tukor_hiba"] is None
    ver1 = w.json["verzio"]
    assert ver1 != ver0 and kliens.get("/api/tabla/fo/verzio").json == {"verzio": ver1}
    g = kliens.get("/api/tabla/fo")
    assert g.json["verzio"] == ver1 and [k["id"] for k in g.json["tabla"]["kartyak"]] == ["k-0", "k-1"]
    again = kliens.put("/api/tabla/fo", {"tabla": uj, "elozo": ver1})                # azonos tartalom
    assert again.kod == 200 and again.json == {"verzio": ver1, "valtozott": False, "tukor_hiba": None}


def test_uj_tabla_letrehozasa_put_tal(kornyezet):
    kliens, _, mappa, _ = kornyezet
    assert kliens.get("/api/tabla/masik").kod == 404
    assert kliens.get("/api/tabla/masik/verzio").json == {"verzio": None}
    w = kliens.put("/api/tabla/masik", {"tabla": tarolo.ures_tabla("Másik"), "elozo": None})
    assert w.kod == 200 and (mappa / "tablak" / "masik.json").exists() and (mappa / "tablak" / "masik.md").exists()
    assert {t["nev"] for t in kliens.get("/api/tablak").json["tablak"]} == {"fo", "masik"}


def test_put_409_az_aktualis_allapottal(kliens):
    ver0 = kliens.get("/api/tabla/fo").json["verzio"]
    ver1 = kliens.put("/api/tabla/fo", {"tabla": tabla_ures_kartyakkal("A"), "elozo": ver0}).json["verzio"]
    v = kliens.put("/api/tabla/fo", {"tabla": tabla_ures_kartyakkal("B"), "elozo": ver0})           # elavult elozo
    assert v.kod == 409 and set(v.json) == {"hiba", "verzio", "tabla"}
    assert v.json["verzio"] == ver1 and v.json["tabla"]["cim"] == "A" and v.json["hiba"]
    assert kliens.put("/api/tabla/fo", {"tabla": tabla_ures_kartyakkal("B"), "elozo": None}).kod == 409
    assert kliens.get("/api/tabla/fo").json["tabla"]["cim"] == "A"                                    # nem íródott
    v = kliens.put("/api/tabla/uj-tabla", {"tabla": tarolo.ures_tabla(), "elozo": "0123456789abcdef"})
    assert v.kod == 409 and v.json["verzio"] is None and v.json["tabla"] is None


def test_put_400_esetek(kliens):
    ver = kliens.get("/api/tabla/fo").json["verzio"]
    rossz = tabla_ures_kartyakkal()
    rossz["kartyak"][1]["szel"] = 5
    v = kliens.put("/api/tabla/fo", {"tabla": rossz, "elozo": ver})
    assert v.kod == 400 and "kartyak[1].szel" in v.json["hiba"]
    assert kliens.put("/api/tabla/fo", {"elozo": ver}).kod == 400                                     # nincs tabla
    assert kliens.put("/api/tabla/fo", {"tabla": tarolo.ures_tabla(), "elozo": 5}).kod == 400
    assert kliens.put("/api/tabla/fo", {"tabla": "szöveg", "elozo": ver}).kod == 400
    assert kliens.put("/api/tabla/NAGY", {"tabla": tarolo.ures_tabla(), "elozo": None}).kod == 400   # érvénytelen név
    assert kliens.put("/api/tabla/fo", None, nyers=b"{nem json", fejlec={"Content-Type": "application/json"}).kod == 400
    assert kliens.put("/api/tabla/fo", None, nyers=b"[1, 2]", fejlec={"Content-Type": "application/json"}).kod == 400
    assert kliens.put("/api/tabla/fo", None, nyers=b"\xff\xfe", fejlec={"Content-Type": "application/json"}).kod == 400
    assert kliens.put("/api/tabla/fo", None, nyers=b"[" * 200_000, fejlec={"Content-Type": "application/json"}).kod == 400
    assert kliens.get("/api/tabla/fo").json["verzio"] == ver                                          # semmi sem íródott


def test_az_ervenytelen_nev_404_olvasasnal(kliens):
    for ut in ("/api/tabla/NAGY", "/api/tabla/a_b", "/api/tabla/" + "a" * 41, "/api/tabla/NAGY/verzio",
               "/api/tabla/NAGY/mentesek", "/api/tabla/NAGY/mentes/x"):
        assert kliens.get(ut).kod == 404, ut
    assert kliens.post("/api/tabla/NAGY/kartya", {"cim": "x"}).kod == 404


def test_mentesek_lista_olvas_visszaallit(kliens):
    ver0 = kliens.get("/api/tabla/fo").json["verzio"]
    ver1 = kliens.put("/api/tabla/fo", {"tabla": tabla_ures_kartyakkal("A", 4), "elozo": ver0}).json["verzio"]
    ver2 = kliens.put("/api/tabla/fo", {"tabla": tabla_ures_kartyakkal("B", 1), "elozo": ver1}).json["verzio"]
    assert kliens.get("/api/tabla/masik/mentesek").json == {"mentesek": []}
    lista = kliens.get("/api/tabla/fo/mentesek").json["mentesek"]
    assert len(lista) >= 1
    elso = lista[0]
    assert set(elso) == {"id", "ido", "kartyak", "tuk", "madzagok"}
    assert lista == sorted(lista, key=lambda m: (m["ido"], m["id"]), reverse=True)
    mentes = next(m for m in lista if m["kartyak"] == 4)                  # az „A” állapot (4 → 1 kártya: nagy fogyás, mentve)
    g = kliens.get(f"/api/tabla/fo/mentes/{mentes['id']}")
    assert g.kod == 200 and g.json["tabla"]["cim"] == "A" and set(g.json) == {"tabla"}
    assert kliens.get("/api/tabla/fo/mentes/20200101T000000Z-aaaaaaaaaaaaaaaa").kod == 404
    assert kliens.get("/api/tabla/fo/mentes/..%2F..%2Fetc%2Fpasswd").kod == 404
    assert kliens.get("/api/tabla/fo/mentes/x").kod == 404
    # visszaállítás: 409 elavult elozo-val, 404 ismeretlen mentésre, 200 jó esetben
    r = kliens.post("/api/tabla/fo/visszaallit", {"mentes": mentes["id"], "elozo": ver1})
    assert r.kod == 409 and r.json["verzio"] == ver2 and r.json["tabla"]["cim"] == "B"
    assert kliens.post("/api/tabla/fo/visszaallit", {"mentes": "20200101T000000Z-aaaaaaaaaaaaaaaa", "elozo": ver2}).kod == 404
    assert kliens.post("/api/tabla/fo/visszaallit", {"mentes": 5, "elozo": ver2}).kod == 400
    assert kliens.post("/api/tabla/fo/visszaallit", {"elozo": ver2}).kod == 400
    r = kliens.post("/api/tabla/fo/visszaallit", {"mentes": mentes["id"], "elozo": ver2})
    assert r.kod == 200 and set(r.json) == {"verzio", "tabla"} and r.json["tabla"]["cim"] == "A"
    assert kliens.get("/api/tabla/fo").json == {"tabla": r.json["tabla"], "verzio": r.json["verzio"]}
    assert any(m["id"].endswith("-" + ver2) for m in kliens.get("/api/tabla/fo/mentesek").json["mentesek"])


def test_hibas_tablafajl_500_az_uzenettel_a_lista_pedig_tovabb_mukodik(kornyezet):
    kliens, _, mappa, _ = kornyezet
    (mappa / "tablak" / "rossz.json").write_bytes(b"{nem json")
    v = kliens.get("/api/tabla/rossz")
    assert v.kod == 500 and "rossz" in v.json["hiba"]
    lista = {t["nev"]: t for t in kliens.get("/api/tablak").json["tablak"]}
    assert "hiba" in lista["rossz"] and "kartyak" not in lista["rossz"] and lista["fo"]["kartyak"] == 0
    assert kliens.get("/api/tabla/rossz/verzio").json["verzio"] is not None
    u = kliens.put("/api/tabla/rossz", {"tabla": tarolo.ures_tabla(), "elozo": "0123456789abcdef"})
    assert u.kod == 409 and u.json["tabla"] is None and u.json["verzio"]


# ------------------------------------------------------------------------------------------ kártya

def test_kartya_felvetele(kornyezet):
    kliens, _, _, _ = kornyezet
    v = kliens.post("/api/tabla/fo/kartya", {
        "cim": "Rádió-kampány", "pontok": ["őszi akció", {"szoveg": "szpot", "szint": 1}],
        "linkek": ["https://youtu.be/" + VID, "https://example.com"], "jelolesek": ["kutatas"], "forras": "ugynok"})
    assert v.kod == 200 and set(v.json) == {"verzio", "id"} and v.json["id"].startswith("k-")
    g = kliens.get("/api/tabla/fo").json
    assert g["verzio"] == v.json["verzio"]
    k = next(k for k in g["tabla"]["kartyak"] if k["id"] == v.json["id"])
    assert (k["cim"], k["forras"], k["uj"], k["jelolesek"]) == ("Rádió-kampány", "ugynok", True, ["kutatas"])
    assert [(p["szoveg"], p["szint"]) for p in k["pontok"]] == [("őszi akció", 0), ("szpot", 1)]
    assert [lk["tipus"] for lk in k["linkek"]] == ["youtube", "web"]
    md = (kornyezet[2] / "tablak" / "fo.md").read_text(encoding="utf-8")
    assert "### Rádió-kampány  [Kutatást igényel]  {forrás: ugynok}" in md                           # a tükör is frissült
    ketto = kliens.post("/api/tabla/fo/kartya", {"cim": "Második", "forras": "ugynok"}).json["id"]
    assert ketto != v.json["id"]
    k2 = next(k for k in kliens.get("/api/tabla/fo").json["tabla"]["kartyak"] if k["id"] == ketto)
    k1x = next(k for k in kliens.get("/api/tabla/fo").json["tabla"]["kartyak"] if k["id"] == v.json["id"])
    assert (k2["x"], k2["y"]) != (k1x["x"], k1x["y"]) and k2["x"] >= k1x["x"] + 260                   # szabad helyre kerül (nem csúszik rá)


def test_kartya_400_es_404(kliens):
    for torzs in ({}, {"cim": 5}, {"cim": "x", "pontok": "szöveg"}, {"cim": "x", "linkek": ["javascript:alert(1)"]},
                  {"cim": "x", "jelolesek": ["nincs-ilyen"]}, {"cim": "x", "forras": 5}, {"cim": "x", "pontok": [{"szint": 1}]}):
        v = kliens.post("/api/tabla/fo/kartya", torzs)
        assert v.kod == 400 and v.json["hiba"], torzs
    assert kliens.post("/api/tabla/nincs/kartya", {"cim": "x"}).kod == 404
    assert kliens.get("/api/tabla/fo").json["tabla"]["kartyak"] == []                                  # semmi sem íródott


def test_parhuzamos_kartya_felvetel_nem_veszit(kliens):
    def felvesz(i):
        return kliens.post("/api/tabla/fo/kartya", {"cim": f"c{i}", "pontok": ["p"]}).kod

    with ThreadPoolExecutor(max_workers=8) as pool:
        kodok = list(pool.map(felvesz, range(40)))
    assert kodok == [200] * 40
    tabla = kliens.get("/api/tabla/fo").json["tabla"]
    assert sorted(k["cim"] for k in tabla["kartyak"]) == sorted(f"c{i}" for i in range(40))


# ------------------------------------------------------------------------------------------ export

def test_export(kornyezet):
    kliens, _, mappa, _ = kornyezet
    t = tabla_ures_kartyakkal("Export", 2)
    t["madzagok"] = [{"id": "m-1", "a": {"kartya": "k-0"}, "b": {"kartya": "k-1"}}]
    ver = kliens.get("/api/tabla/fo").json["verzio"]
    kliens.put("/api/tabla/fo", {"tabla": t, "elozo": ver})
    v = kliens.post("/api/tabla/fo/export", {})
    assert v.kod == 200 and set(v.json) == {"ut", "kihagyott"} and v.json["kihagyott"] == []
    assert v.json["ut"] == str(mappa / "export" / "fo.canvas") and os.path.isabs(v.json["ut"])
    canvas = json.loads(Path(v.json["ut"]).read_text(encoding="utf-8"))
    assert [n["id"] for n in canvas["nodes"]] == ["k-0", "k-1"] and [e["id"] for e in canvas["edges"]] == ["m-1"]
    assert kliens.post("/api/tabla/nincs/export", {}).kod == 404


def test_export_onhurok_a_kihagyottak_kozott(kliens):
    t = tabla_ures_kartyakkal("Hurok", 1)
    t["kartyak"][0]["pontok"] = [{"id": "p-1", "szoveg": "a"}]
    t["madzagok"] = [{"id": "m-ho", "a": {"kartya": "k-0"}, "b": {"kartya": "k-0", "pont": "p-1"}}]
    kliens.put("/api/tabla/fo", {"tabla": t, "elozo": kliens.get("/api/tabla/fo").json["verzio"]})
    v = kliens.post("/api/tabla/fo/export", {})
    assert v.kod == 200 and len(v.json["kihagyott"]) == 1 and "m-ho" in v.json["kihagyott"][0]


# --------------------------------------------------------------------------------------------- link

def test_link_youtube_a_hamis_lekerovel(kornyezet):
    kliens, hamis, _, _ = kornyezet
    v = kliens.get("/api/link?url=" + "https%3A%2F%2Fyoutu.be%2F" + VID + "%3Ft%3D90")
    assert v.kod == 200 and set(v.json) == {"tipus", "azon", "cim", "kep", "beagyaz"}
    assert (v.json["tipus"], v.json["azon"], v.json["cim"], v.json["kep"]) == ("youtube", VID, "Hamis cím", KEP)
    assert v.json["beagyaz"] == f"https://www.youtube-nocookie.com/embed/{VID}?start=90"
    assert len(hamis.lekerve) == 1 and hamis.lekerve[0].startswith("https://www.youtube.com/oembed?format=json&url=")
    assert "youtu.be" not in hamis.lekerve[0]                                   # a nyers URL nem ment ki


def test_link_nem_youtube_nem_hiv_halozatot(kornyezet):
    kliens, hamis, _, _ = kornyezet
    web = kliens.get("/api/link?url=https%3A%2F%2Fwww.example.com%2Fx").json
    assert web == {"tipus": "web", "azon": None, "cim": "example.com", "kep": None, "beagyaz": None}
    drive = kliens.get("/api/link?url=https%3A%2F%2Fdrive.google.com%2Ffile%2Fd%2F1AbCdEfGhIjKlMn%2Fview").json
    assert drive["tipus"] == "drive-fajl" and drive["cim"] is None and drive["beagyaz"].endswith("/preview")
    lista = kliens.get("/api/link?url=https%3A%2F%2Fwww.youtube.com%2Fplaylist%3Flist%3DPLabcdefghijk123").json
    assert lista["azon"] == "list:PLabcdefghijk123" and lista["cim"] is None and lista["kep"] is None
    mappa = kliens.get("/api/link?url=%2FUsers%2Fvalaki%2FDesktop").json
    assert (mappa["tipus"], mappa["azon"]) == ("mappa", "/Users/valaki/Desktop")
    assert hamis.lekerve == []


def test_link_400(kliens):
    assert kliens.get("/api/link").kod == 400
    assert kliens.get("/api/link?url=").kod == 400
    assert kliens.get("/api/link?url=javascript%3Aalert(1)").kod == 400
    assert kliens.get("/api/link?url=data%3Atext%2Fhtml%2Cx").kod == 400
    v = kliens.get("/api/link?url=ftp%3A%2F%2Fa.hu")
    assert v.kod == 400 and "séma" in v.json["hiba"]


def test_link_youtube_lekero_hiba_none_cim(tmp_path):
    def rossz(url, idokorlat):
        raise OSError("nincs hálózat")

    s = szerver.epit(tmp_path / "adat", tmp_path / "web", 0, link_leker=rossz)
    szal = threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    szal.start()
    linkek._gyorsitotar.clear()
    try:
        v = Kliens(s.server_address[1]).get("/api/link?url=https%3A%2F%2Fyoutu.be%2F" + VID)
        assert v.kod == 200 and v.json["tipus"] == "youtube" and v.json["cim"] is None and v.json["kep"] == KEP
    finally:
        s.shutdown()
        s.server_close()
        szal.join(10)
        linkek._gyorsitotar.clear()


# -------------------------------------------------------------------------------------------- felfed

def test_felfed(kornyezet, tmp_path, monkeypatch):
    kliens, hamis, _, _ = kornyezet
    cel = tmp_path / "mappa a keresett"
    cel.mkdir()
    v = kliens.post("/api/felfed", {"ut": str(cel)})
    assert v.kod == 200 and v.json == {"ok": True} and hamis.felfedve == [str(cel)]
    fajl = tmp_path / "f.txt"
    fajl.write_text("x")
    assert kliens.post("/api/felfed", {"ut": str(fajl)}).kod == 200
    (tmp_path / "torott").symlink_to(tmp_path / "nincs-cel")
    assert kliens.post("/api/felfed", {"ut": str(tmp_path / "torott")}).kod == 200          # a törött symlink maga létezik
    hamis.felfedve.clear()
    assert kliens.post("/api/felfed", {"ut": str(tmp_path / "nincs-ilyen")}).kod == 404
    for rossz in ({"ut": "relativ/ut"}, {"ut": ""}, {"ut": 5}, {"ut": None}, {}, {"ut": "/tmp\x00x"}, {"ut": ["/tmp"]}):
        assert kliens.post("/api/felfed", rossz).kod == 400, rossz
    assert hamis.felfedve == []                                                               # a rossz kérés nem jut el a Finderig
    monkeypatch.setenv("HOME", str(tmp_path))
    assert kliens.post("/api/felfed", {"ut": "~/f.txt"}).kod == 200 and hamis.felfedve == [str(tmp_path / "f.txt")]
    hamis.felfedo_hiba = OSError("nem megy")
    v = kliens.post("/api/felfed", {"ut": str(cel)})
    assert v.kod == 500 and v.json["hiba"]


def test_alap_felfedo_shell_nelkul_open_r(monkeypatch):
    hivasok = []
    monkeypatch.setattr(szerver.subprocess, "run", lambda *a, **k: hivasok.append((a, k)))
    szerver._alap_felfedo("/tmp/x y")
    (args, kwargs), = hivasok
    assert args[0] == ["/usr/bin/open", "-R", "/tmp/x y"] and kwargs["timeout"] == 5 and not kwargs.get("shell")


# ------------------------------------------------------------------------------------------ védelem

def test_host_ellenorzes_403(kornyezet):
    kliens, _, _, _ = kornyezet
    for host in ("evil.com", "127.0.0.1", "localhost", f"127.0.0.1:{kliens.port + 1}", f"evil.com:{kliens.port}",
                 f"127.0.0.1.evil.com:{kliens.port}", ""):
        v = kliens.get("/api/egeszseg", fejlec={"Host": host})
        assert v.kod == 403, host
        assert v.json["hiba"]
    assert kliens.get("/api/egeszseg", fejlec={"Host": f"localhost:{kliens.port}"}).kod == 200
    assert kliens.get("/api/egeszseg", fejlec={"Host": f"LOCALHOST:{kliens.port}"}).kod == 200
    assert kliens.post("/api/tabla/fo/kartya", {"cim": "x"}, fejlec={"Host": "evil.com"}).kod == 403
    assert kliens.get("/", fejlec={"Host": "evil.com"}).kod == 403                          # a statikus fájlra is
    kapcsolat = http.client.HTTPConnection("127.0.0.1", kliens.port, timeout=10)           # Host fejléc nélkül
    try:
        kapcsolat.putrequest("GET", "/api/egeszseg", skip_host=True)
        kapcsolat.endheaders()
        assert kapcsolat.getresponse().status == 403
    finally:
        kapcsolat.close()
    assert kliens.get("/api/tabla/fo").json["tabla"]["kartyak"] == []


def test_origin_ellenorzes_iraskor(kliens):
    sajat = f"http://127.0.0.1:{kliens.port}"
    for origin in ("http://evil.com", "http://127.0.0.1:1", "null", "http://localhost.evil.com", f"http://evil.com:{kliens.port}"):
        for kerd in (lambda o: kliens.post("/api/tabla/fo/kartya", {"cim": "x"}, fejlec={"Origin": o}),
                     lambda o: kliens.put("/api/tabla/fo", {"tabla": tarolo.ures_tabla(), "elozo": None}, fejlec={"Origin": o}),
                     lambda o: kliens.post("/api/felfed", {"ut": "/tmp"}, fejlec={"Origin": o})):
            assert kerd(origin).kod == 403, origin
    assert kliens.get("/api/tabla/fo").json["tabla"]["kartyak"] == []                       # a tiltott írás nem hatott
    assert kliens.post("/api/tabla/fo/kartya", {"cim": "jó"}, fejlec={"Origin": sajat}).kod == 200
    assert kliens.post("/api/tabla/fo/kartya", {"cim": "jó2"}, fejlec={"Origin": f"http://localhost:{kliens.port}", "Host": f"localhost:{kliens.port}"}).kod == 200
    assert kliens.post("/api/tabla/fo/kartya", {"cim": "jó3"}, fejlec={"Sec-Fetch-Site": "same-origin"}).kod == 200   # Origin nélkül, de same-origin
    assert kliens.get("/api/egeszseg", fejlec={"Origin": "http://evil.com"}).kod == 200      # olvasásnál nem kötelező


def test_tartalomtipus_415(kliens):
    for ct in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data", "application/jsonx", "text/json"):
        v = kliens.post("/api/tabla/fo/kartya", None, nyers=b'{"cim": "x"}', fejlec={"Content-Type": ct})
        assert v.kod == 415, ct
    v = kliens.kerd("PUT", "/api/tabla/fo", None, nyers=b"{}", fejlec={})
    assert v.kod == 415                                                                      # nincs Content-Type, de van törzs
    v = kliens.post("/api/tabla/fo/kartya", None, nyers=b'{"cim": "x"}', fejlec={"Content-Type": "application/json; charset=utf-8"})
    assert v.kod == 200
    assert kliens.post("/api/tabla/fo/kartya", None, nyers=b'{"cim": "y"}', fejlec={"Content-Type": "Application/JSON"}).kod == 200
    assert len(kliens.get("/api/tabla/fo").json["tabla"]["kartyak"]) == 2


def test_torzs_meretkorlat_413(kliens):
    kapcsolat = http.client.HTTPConnection("127.0.0.1", kliens.port, timeout=15)
    try:                                                         # csak a fejléc: a szerver a törzs nélkül is válaszol
        kapcsolat.putrequest("PUT", "/api/tabla/fo")
        kapcsolat.putheader("Content-Type", "application/json")
        kapcsolat.putheader("Content-Length", str(4_000_001))
        kapcsolat.putheader("Sec-Fetch-Site", "same-origin")
        kapcsolat.endheaders()
        assert kapcsolat.getresponse().status == 413
    finally:
        kapcsolat.close()
    v = kliens.kerd("PUT", "/api/tabla/fo", None, nyers=b" " * 4_000_001, fejlec={"Content-Type": "application/json"})
    assert v.kod == 413 and v.json["hiba"]                       # a teljes törzs elküldése mellett is megérkezik a válasz
    for ut in ("/api/felfed", "/api/tabla/fo/kartya", "/api/tabla/fo/visszaallit", "/api/tabla/fo/export"):
        assert kliens.kerd("POST", ut, None, nyers=b" " * 4_000_001, fejlec={"Content-Type": "application/json"}).kod == 413
    assert kliens.get("/api/egeszseg").kod == 200                # a szerver él, a 4 000 000 bájtos törzs még belefér
    nagy = b'{"tabla": null, "x": "' + b"a" * 3_990_000 + b'"}'
    assert kliens.kerd("PUT", "/api/tabla/fo", None, nyers=nagy, fejlec={"Content-Type": "application/json"}).kod == 400


def test_torzs_hianya_es_chunked_400(kliens):
    assert kliens.post("/api/tabla/fo/kartya", None).kod == 400                   # nincs törzs
    assert kliens.kerd("PUT", "/api/tabla/fo", None, fejlec={"Content-Type": "application/json"}).kod == 400
    kapcsolat = http.client.HTTPConnection("127.0.0.1", kliens.port, timeout=15)
    try:
        kapcsolat.request("POST", "/api/tabla/fo/kartya", body=iter([b'{"cim": "x"}']), encode_chunked=True,
                          headers={"Content-Type": "application/json", "Transfer-Encoding": "chunked", "Sec-Fetch-Site": "same-origin"})
        assert kapcsolat.getresponse().status == 400
    finally:
        kapcsolat.close()
    kapcsolat = http.client.HTTPConnection("127.0.0.1", kliens.port, timeout=15)
    try:
        kapcsolat.request("POST", "/api/tabla/fo/kartya", body=b"{}", headers={"Content-Type": "application/json", "Content-Length": "abc", "Sec-Fetch-Site": "same-origin"})
        assert kapcsolat.getresponse().status == 400
    except (http.client.HTTPException, OSError):
        pass                                                                       # a kliens maga is elutasíthatja
    finally:
        kapcsolat.close()


def test_ismeretlen_ut_404_es_nem_tamogatott_metodus_405(kliens):
    for ut in ("/api/nincs", "/api/", "/api", "/api/tabla", "/api/tabla/", "/api/tabla/fo/ismeretlen", "/api/tabla/fo/mentes",
               "/api/tabla/fo/mentes/", "/api/tabla/fo/verzio/x", "/api/egeszseg/x", "/api/tablak/x"):
        v = kliens.get(ut)
        assert v.kod == 404 and "hiba" in v.json, ut
    for metodus, ut in (("DELETE", "/api/egeszseg"), ("PUT", "/api/egeszseg"), ("POST", "/api/egeszseg"),
                        ("POST", "/api/tablak"), ("PUT", "/api/tablak"), ("GET", "/api/felfed"), ("PUT", "/api/felfed"),
                        ("POST", "/api/link"), ("DELETE", "/api/tabla/fo"), ("POST", "/api/tabla/fo"),
                        ("PUT", "/api/tabla/fo/kartya"), ("GET", "/api/tabla/fo/kartya"), ("GET", "/api/tabla/fo/visszaallit"),
                        ("GET", "/api/tabla/fo/export"), ("POST", "/api/tabla/fo/verzio"), ("POST", "/api/tabla/fo/mentesek"),
                        ("POST", "/api/tabla/fo/mentes/20200101T000000Z-aaaaaaaaaaaaaaaa"), ("PATCH", "/api/tabla/fo"),
                        ("OPTIONS", "/api/tabla/fo"), ("HEAD", "/api/egeszseg"), ("FOO", "/api/egeszseg"), ("DELETE", "/"),
                        ("POST", "/"), ("PUT", "/app.js"), ("TRACE", "/")):
        v = kliens.kerd(metodus, ut)
        assert v.kod == 405, (metodus, ut, v.kod)
        if metodus != "HEAD":
            assert v.json["hiba"]
    assert kliens.kerd("HEAD", "/api/egeszseg").torzs == b""                    # HEAD-re nincs törzs
    assert kliens.kerd("PUT", "/api/egeszseg").fejlecek.get("allow") == "GET"


def test_tul_hosszu_cim_es_fejlec_json_hiba(kliens):
    v = kliens.get("/api/" + "a" * 70_000)
    assert v.kod == 414 and v.json["hiba"] and v.fejlecek["cache-control"] == "no-store"
    v = kliens.get("/api/egeszseg", fejlec={f"X-Fejlec-{i}": "x" for i in range(150)})
    assert v.kod == 431 and v.json["hiba"] and v.fejlecek["x-content-type-options"] == "nosniff"
    assert kliens.get("/api/egeszseg").kod == 200


def test_500_nem_szivarogtat_nyomkovetest(kornyezet, monkeypatch, capsys):
    kliens, _, _, _ = kornyezet

    def felrobban(mappa):
        raise RuntimeError("titkos belső részlet /Users/valaki/x")

    monkeypatch.setattr(tarolo, "lista", felrobban)
    v = kliens.get("/api/tablak")
    assert v.kod == 500 and v.json == {"hiba": "belső hiba"}
    assert b"titkos" not in v.torzs and b"Traceback" not in v.torzs
    err = capsys.readouterr().err
    assert "RuntimeError" in err and "titkos belső részlet" in err                    # a részlet a stderr-re ment
    assert err.strip().count("\n") == 0                                                # egy sorban
    monkeypatch.undo()
    assert kliens.get("/api/tablak").kod == 200                                        # a szerver tovább él


# ------------------------------------------------------------------------------ statikus fájlok

def test_statikus_fajlok_tipusai(kliens):
    for ut, tipus, tartalom in (
            ("/", "text/html; charset=utf-8", b"<!doctype html><title>Strings</title>"),
            ("/index.html", "text/html; charset=utf-8", b"<!doctype html><title>Strings</title>"),
            ("/app.js", "text/javascript; charset=utf-8", b"console.log('ok');"),
            ("/app.mjs", "text/javascript; charset=utf-8", b"export {};"),
            ("/stilus.css", "text/css; charset=utf-8", b"body{}"),
            ("/ui/tokens.css", "text/css; charset=utf-8", b":root{}"),
            ("/ikon.svg", "image/svg+xml", b"<svg xmlns='http://www.w3.org/2000/svg'/>"),
            ("/ikon.png", "image/png", b"\x89PNG\r\n\x1a\nxx"),
            ("/kis.ico", "image/x-icon", b"\x00\x00\x01\x00"),
            ("/adat.json", "application/json; charset=utf-8", b'{"a": 1}'),
            ("/betu.woff2", "font/woff2", b"wOF2xx"),
            ("/app.js?v=3", "text/javascript; charset=utf-8", b"console.log('ok');"),
            ("/app.js#x", "text/javascript; charset=utf-8", b"console.log('ok');")):
        v = kliens.get(ut)
        assert v.kod == 200 and v.fejlecek["content-type"] == tipus and v.torzs == tartalom, ut
        assert int(v.fejlecek["content-length"]) == len(tartalom)


def test_statikus_engedelylista_404(kliens):
    for ut in ("/.rejtett.html", "/.rejtett-mappa/x.html", "/jegyzet.txt", "/futtat.py", "/link.html",
               "/linkmappa/titok.html", "/linkmappa", "/ui/", "/ui", "/nincs.html", "/%2e%2e/%2e%2e/etc/passwd",
               "/../etc/passwd", "/ui/../../etc/passwd", "/ui/../index.html", "/%2e%2e%2findex.html", "/./index.html",
               "/index.html/", "/%00", "/app.js%00.html", "/UI/tokens.css", "/APP.JS",
               "/\\app.js", "/ui\\tokens.css"):
        v = kliens.get(ut)
        assert v.kod == 404, ut
        assert b"TITOK" not in v.torzs and "nem engedélyezett".encode() not in v.torzs
    for ut in ("/etc/passwd", "/../../../../etc/passwd"):
        assert kliens.get(ut).kod == 404
    # a százalékkódolt út a dekódolás UTÁN kerül az engedélylistával egybevetésre: ugyanaz a listás fájl, nem más
    assert kliens.get("/ui%2ftokens.css").torzs == b":root{}" and kliens.get("/%61pp.js").torzs == b"console.log('ok');"


def test_statikus_lista_kereseknel_frissul(kornyezet):
    kliens, _, _, web = kornyezet
    assert kliens.get("/uj.html").kod == 404
    (web / "uj.html").write_text("új", encoding="utf-8")
    assert kliens.get("/uj.html").torzs == "új".encode()
    (web / "uj.html").unlink()
    assert kliens.get("/uj.html").kod == 404
    (web / "ui" / "uj.css").write_text("a{}", encoding="utf-8")
    assert kliens.get("/ui/uj.css").kod == 200


def test_hianyzo_web_mappa_404(tmp_path):
    s = szerver.epit(tmp_path / "adat", tmp_path / "nincs-web", 0)
    szal = threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    szal.start()
    try:
        k = Kliens(s.server_address[1])
        assert k.get("/").kod == 404 and k.get("/api/egeszseg").kod == 200
    finally:
        s.shutdown()
        s.server_close()
        szal.join(10)


def test_web_lista_csak_kozonseges_nem_rejtett_engedelyezett(tmp_path):
    web = web_mappa(tmp_path, tmp_path / "kulso")
    lista = szerver.web_lista(web)
    assert set(lista) == {"/index.html", "/app.js", "/app.mjs", "/stilus.css", "/ui/tokens.css", "/ikon.svg", "/ikon.png",
                          "/kis.ico", "/adat.json", "/betu.woff2"}


# ------------------------------------------------------------------------------------- életciklus

def _folyamat(tmp_path, *extra):
    """A szerver külön folyamatban (0-s port); visszaadja (Popen, port). A hívó `finally`-ben leállítja."""
    (tmp_path / "web").mkdir(exist_ok=True)
    (tmp_path / "web" / "index.html").write_text("x", encoding="utf-8")
    argv = [sys.executable, "-m", "redstring.szerver", "--port", "0", "--mappa", str(tmp_path / "adat"),
            "--web", str(tmp_path / "web"), *extra]
    env = dict(os.environ, PYTHONPATH=str(REPO))
    env.pop("REDSTRING_MAPPA", None)
    p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=str(tmp_path))
    sor = []
    olvaso = threading.Thread(target=lambda: sor.append(p.stdout.readline()), daemon=True)
    olvaso.start()
    olvaso.join(30)
    if not sor or "http://127.0.0.1:" not in sor[0]:
        p.kill()
        p.wait()
        raise AssertionError(f"a szerver nem indult el: {sor!r} {p.stderr.read()}")
    return p, int(sor[0].strip().rsplit(":", 1)[1].rstrip("/"))


def _var(p, masodperc):
    """A folyamat kilépőkódja, vagy None, ha `masodperc` alatt nem lépett ki."""
    hatar = time.monotonic() + masodperc
    while time.monotonic() < hatar:
        if p.poll() is not None:
            return p.returncode
        time.sleep(0.05)
    return None


def _leallit(*folyamatok):
    """Takarítás PID szerint: csak a saját gyerekfolyamatainkat, és csak ha még élnek."""
    for p in folyamatok:
        if p is not None and p.poll() is None:
            p.kill()
        if p is not None:
            p.wait(timeout=10)
            for cso in (p.stdout, p.stderr):
                if cso:
                    cso.close()


def test_szulo_pid_a_segedfolyamat_kilepese_utan_a_szerver_leall(tmp_path):
    seged = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    p = None
    try:
        p, port = _folyamat(tmp_path, "--szulo-pid", str(seged.pid))
        assert Kliens(port).get("/api/egeszseg").kod == 200                   # a szülő él: a szerver fut
        assert _var(p, 2.5) is None                                           # és tartósan fut
        seged.terminate()
        seged.wait(timeout=10)                                                # learatva: a PID megszűnt
        t0 = time.monotonic()
        assert _var(p, 5) == 0, "a szerver nem lépett ki 5 mp-en belül"
        assert time.monotonic() - t0 <= 5
    finally:
        _leallit(p, seged)


def test_szulo_pid_mar_halott_folyamat_eseten_kilep(tmp_path):
    halott = subprocess.Popen([sys.executable, "-c", "pass"])
    halott.wait(timeout=30)
    p = None
    try:
        p, _ = _folyamat(tmp_path, "--szulo-pid", str(halott.pid))
        assert _var(p, 5) == 0
    finally:
        _leallit(p, halott)


def test_sigterm_es_sigint_rendes_leallas_0_kilepokoddal(tmp_path):
    for jelzes in (signal.SIGTERM, signal.SIGINT):
        p = None
        try:
            p, port = _folyamat(tmp_path)
            assert Kliens(port).get("/api/egeszseg").kod == 200
            p.send_signal(jelzes)
            assert _var(p, 5) == 0, jelzes
            with pytest.raises(OSError):
                socket.create_connection(("127.0.0.1", port), timeout=1).close()          # a port felszabadult
        finally:
            _leallit(p)


def test_idle_leallas(tmp_path):
    p = None
    try:
        p, port = _folyamat(tmp_path, "--idle", "1.5")
        t0 = time.monotonic()
        for _ in range(3):                                                    # a kérések újraindítják az órát
            time.sleep(0.8)
            assert Kliens(port).get("/api/egeszseg").kod == 200
        assert p.poll() is None
        assert _var(p, 6) == 0
        assert time.monotonic() - t0 >= 2.4 + 1.0                              # a 3 kérés + az utolsó után legalább ~1.5 mp
    finally:
        _leallit(p)


def test_main_hibas_argumentum_2_foglalt_port_1(tmp_path):
    env = dict(os.environ, PYTHONPATH=str(REPO))
    for rossz in (["--port", "70000"], ["--port", "x"], ["--szulo-pid", "0"], ["--idle", "-1"], ["--ismeretlen"]):
        r = subprocess.run([sys.executable, "-m", "redstring.szerver", *rossz], capture_output=True, text=True,
                           timeout=60, env=env)
        assert r.returncode == 2, rossz
    foglalt = socket.socket()
    foglalt.bind(("127.0.0.1", 0))
    foglalt.listen(1)
    try:
        port = foglalt.getsockname()[1]
        r = subprocess.run([sys.executable, "-m", "redstring.szerver", "--port", str(port), "--mappa", str(tmp_path / "a"),
                            "--web", str(tmp_path)], capture_output=True, text=True, timeout=60, env=env)
        assert r.returncode == 1 and "nem indult el" in r.stderr
    finally:
        foglalt.close()


def test_main_idle_folyamaton_belul_a_jelzeskezelok_visszaallnak(tmp_path):
    regi = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
    rc = szerver.main(["--port", "0", "--mappa", str(tmp_path / "adat"), "--web", str(tmp_path), "--idle", "0.4"])
    assert rc == 0
    assert {s: signal.getsignal(s) for s in regi} == regi


# --- kérésnapló (alapból nincs; méréshez kapcsolható be: az app-próba ebből olvassa, hogy a felület lefutott) ---

def _naplos_szerver(tmp_path, naplo):
    web = tmp_path / "web-naplo"
    web.mkdir(parents=True)
    (web / "index.html").write_text("<!doctype html><title>x</title>", encoding="utf-8")
    sz = szerver.epit(tmp_path / "adat-naplo", web, port=0, felfedo=lambda ut: None, naplo=naplo)
    szal = threading.Thread(target=sz.serve_forever, daemon=True)
    szal.start()
    return sz, szal


def test_keresnaplo_soronkent_metodus_ut_kod_es_alapbol_nincs(tmp_path):
    naplo = tmp_path / "keresek.log"
    sz, szal = _naplos_szerver(tmp_path, naplo)
    try:
        kliens = Kliens(sz.server_address[1])
        kliens.get("/api/egeszseg")
        kliens.get("/api/tabla/fo?valami=1")                      # a lekérdezés nem kerül a naplóba
        kliens.get("/nincs-ilyen.js")
        kliens.post("/api/tabla/fo/kartya", {"cim": "napló"})
        hatarido = time.monotonic() + 3                           # a naplósor a válasz UTÁN íródik: megvárjuk
        while len(naplo.read_text(encoding="utf-8").splitlines()) < 4 and time.monotonic() < hatarido:
            time.sleep(0.02)
        assert naplo.read_text(encoding="utf-8").splitlines() == [
            "GET /api/egeszseg 200", "GET /api/tabla/fo 200", "GET /nincs-ilyen.js 404", "POST /api/tabla/fo/kartya 200"]
    finally:
        sz.shutdown(); sz.server_close(); szal.join(timeout=5)
    # napló nélkül (ez az alap) semmilyen fájl nem keletkezik
    sz, szal = _naplos_szerver(tmp_path / "masik", None)
    try:
        Kliens(sz.server_address[1]).get("/api/egeszseg")
        assert sz.naplo is None and not list((tmp_path / "masik").glob("*.log"))
    finally:
        sz.shutdown(); sz.server_close(); szal.join(timeout=5)


def test_keresnaplo_hibaja_nem_allitja_meg_a_kiszolgalast(tmp_path):
    sz, szal = _naplos_szerver(tmp_path, tmp_path / "nincs-ilyen-mappa" / "keresek.log")     # a naplófájl nem írható
    try:
        v = Kliens(sz.server_address[1]).get("/api/egeszseg")
        assert v.kod == 200 and v.json["app"] == "red-string"
    finally:
        sz.shutdown(); sz.server_close(); szal.join(timeout=5)
