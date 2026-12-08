"""Az API magjának (`redstring.api.kezel`) tesztjei szállító NÉLKÜL: közvetlen hívás, hamis lekérővel és felfedővel."""
from __future__ import annotations

import json
import os

import pytest

from redstring import VERZIO, api, linkek, tarolo
from redstring.api import ApiHiba, Kornyezet, kezel

VID = "dQw4w9WgXcQ"
KEP = f"https://i.ytimg.com/vi/{VID}/hqdefault.jpg"


class Hamis:
    def __init__(self):
        self.felfedve, self.lekerve, self.felfedo_hiba = [], [], None

    def felfedo(self, ut):
        self.felfedve.append(ut)
        if self.felfedo_hiba:
            raise self.felfedo_hiba

    def leker(self, url, idokorlat):
        self.lekerve.append(url)
        return json.dumps({"title": "Hamis cím", "thumbnail_url": KEP}).encode()


@pytest.fixture(autouse=True)
def tiszta_gyorsitotar():
    linkek._gyorsitotar.clear()
    yield
    linkek._gyorsitotar.clear()


@pytest.fixture
def hamis():
    return Hamis()


@pytest.fixture
def korny(tmp_path, hamis):
    k = Kornyezet(tmp_path / "adat", hamis.felfedo, hamis.leker)
    tarolo.biztosit_alap(k.mappa)
    return k


def j(adat) -> bytes:
    return json.dumps(adat).encode("utf-8")


def hiba(*args, **kw) -> ApiHiba:
    with pytest.raises(ApiHiba) as h:
        kezel(*args, **kw)
    return h.value


def tabla_cimmel(cim: str, kartyak: int = 0) -> dict:
    t = tarolo.ures_tabla(cim)
    t["kartyak"] = [{"id": f"k-{i}", "x": i, "y": i, "cim": f"K{i}"} for i in range(kartyak)]
    return t


# ------------------------------------------------------------------------------ a típusok

def test_apihiba_mezoi_es_kornyezet_alapertekei(tmp_path):
    h = ApiHiba(409, "üzenet", {"verzio": "x"}, "GET, PUT")
    assert (h.kod, h.uzenet, h.tobblet, h.allow) == (409, "üzenet", {"verzio": "x"}, "GET, PUT") and str(h) == "üzenet"
    h = ApiHiba(404, "nincs")
    assert (h.tobblet, h.allow) == (None, None)
    k = Kornyezet(str(tmp_path))
    assert k.mappa == tmp_path and k.felfedo is api.alap_felfedo and k.link_leker is None and k.keresek() == 0


# --------------------------------------------------------------------------- egészség és lista

def test_egeszseg_es_tablak(korny):
    assert kezel(korny, "GET", "/egeszseg") == (200, {"app": "red-string", "verzio": VERZIO, "keresek": 0, "uid": os.getuid(), "kepessegek": ["szin"], "kutatas_allapot": "nincs", "kutatas_ok": "a kutatás ki van kapcsolva (REDSTRING_KUTATAS=ki)"})   # nincs számláló: 0
    szamlalo = [41]
    korny.keresek = lambda: szamlalo[0]                                   # a szállító számlálója a Kornyezeten át érkezik
    assert kezel(korny, "GET", "/egeszseg")[1]["keresek"] == 41
    szamlalo[0] = 42
    assert kezel(korny, "GET", "/egeszseg")[1]["keresek"] == 42
    kod, adat = kezel(korny, "GET", "/tablak")
    assert kod == 200 and [t["nev"] for t in adat["tablak"]] == ["fo"] and adat["tablak"][0]["kartyak"] == 0


def test_kezel_nem_hoz_letre_semmit_olvasaskor(tmp_path):
    k = Kornyezet(tmp_path / "nincs-meg")
    assert kezel(k, "GET", "/tablak") == (200, {"tablak": []})
    assert hiba(k, "GET", "/tabla/fo").kod == 404
    assert kezel(k, "GET", "/tabla/fo/verzio") == (200, {"verzio": None})
    assert kezel(k, "GET", "/tabla/fo/mentesek") == (200, {"mentesek": []})
    assert not (tmp_path / "nincs-meg").exists()


# --------------------------------------------------------------------------------------- tábla

def test_tabla_get_put_es_409(korny):
    kod, olvasott = kezel(korny, "GET", "/tabla/fo")
    assert kod == 200 and olvasott["tabla"] == tarolo.ures_tabla()
    ver0 = olvasott["verzio"]
    assert kezel(korny, "GET", "/tabla/fo/verzio") == (200, {"verzio": ver0})
    kod, r = kezel(korny, "PUT", "/tabla/fo", torzs=j({"tabla": tabla_cimmel("A", 2), "elozo": ver0}))
    assert kod == 200 and r["valtozott"] is True and r["tukor_hiba"] is None
    ver1 = r["verzio"]
    assert kezel(korny, "GET", "/tabla/fo")[1] == {"tabla": tarolo.ervenyesit(tabla_cimmel("A", 2)), "verzio": ver1}
    assert kezel(korny, "PUT", "/tabla/fo", torzs=j({"tabla": tabla_cimmel("A", 2), "elozo": ver1}))[1] == {
        "verzio": ver1, "valtozott": False, "tukor_hiba": None}
    h = hiba(korny, "PUT", "/tabla/fo", torzs=j({"tabla": tabla_cimmel("B"), "elozo": ver0}))        # elavult elozo
    assert h.kod == 409 and h.uzenet and h.allow is None
    assert set(h.tobblet) == {"verzio", "tabla"} and h.tobblet["verzio"] == ver1 and h.tobblet["tabla"]["cim"] == "A"
    assert hiba(korny, "PUT", "/tabla/fo", torzs=j({"tabla": tabla_cimmel("B"), "elozo": None})).kod == 409
    h = hiba(korny, "PUT", "/tabla/uj", torzs=j({"tabla": tarolo.ures_tabla(), "elozo": "0123456789abcdef"}))
    assert h.kod == 409 and h.tobblet == {"verzio": None, "tabla": None}
    assert kezel(korny, "GET", "/tabla/fo")[1]["tabla"]["cim"] == "A"                                  # a 409 nem írt


def test_uj_tabla_put_tal_es_hibak(korny):
    kod, r = kezel(korny, "PUT", "/tabla/masik", torzs=j({"tabla": tarolo.ures_tabla("M"), "elozo": None}))
    assert kod == 200 and (korny.mappa / "tablak" / "masik.json").exists()
    rossz = tabla_cimmel("x", 2)
    rossz["kartyak"][1]["szel"] = 5
    h = hiba(korny, "PUT", "/tabla/fo", torzs=j({"tabla": rossz, "elozo": None}))
    assert h.kod == 400 and "kartyak[1].szel" in h.uzenet
    for torzs in ({"elozo": None}, {"tabla": tarolo.ures_tabla(), "elozo": 5}):
        assert hiba(korny, "PUT", "/tabla/fo", torzs=j(torzs)).kod == 400
    assert hiba(korny, "PUT", "/tabla/NAGY", torzs=j({"tabla": tarolo.ures_tabla(), "elozo": None})).kod == 400
    for nev in ("NAGY", "a_b", "a" * 41):
        assert hiba(korny, "GET", f"/tabla/{nev}").kod == 404
        assert hiba(korny, "GET", f"/tabla/{nev}/verzio").kod == 404
        assert hiba(korny, "POST", f"/tabla/{nev}/kartya", torzs=j({"cim": "x"})).kod == 404
    assert hiba(korny, "GET", "/tabla/nincs").uzenet == "nincs ilyen tábla"


def test_hibas_tablafajl_500_az_uzenettel(korny):
    (korny.mappa / "tablak" / "rossz.json").write_bytes(b"{nem json")
    h = hiba(korny, "GET", "/tabla/rossz")
    assert h.kod == 500 and "rossz" in h.uzenet
    assert kezel(korny, "GET", "/tabla/rossz/verzio")[1]["verzio"]
    h = hiba(korny, "PUT", "/tabla/rossz", torzs=j({"tabla": tarolo.ures_tabla(), "elozo": "0123456789abcdef"}))
    assert h.kod == 409 and h.tobblet["tabla"] is None and h.tobblet["verzio"]


# ------------------------------------------------------------------- mentések, visszaállítás

def test_mentesek_es_visszaallitas(korny):
    ver0 = kezel(korny, "GET", "/tabla/fo")[1]["verzio"]
    ver1 = kezel(korny, "PUT", "/tabla/fo", torzs=j({"tabla": tabla_cimmel("A", 4), "elozo": ver0}))[1]["verzio"]
    ver2 = kezel(korny, "PUT", "/tabla/fo", torzs=j({"tabla": tabla_cimmel("B", 1), "elozo": ver1}))[1]["verzio"]
    kod, adat = kezel(korny, "GET", "/tabla/fo/mentesek")
    mentes = next(m for m in adat["mentesek"] if m["kartyak"] == 4)
    assert kod == 200 and set(mentes) == {"id", "ido", "kartyak", "tuk", "madzagok"}
    assert kezel(korny, "GET", f"/tabla/fo/mentes/{mentes['id']}")[1]["tabla"]["cim"] == "A"
    for rossz in ("20200101T000000Z-aaaaaaaaaaaaaaaa", "x", "..%2F..%2Fetc"):
        assert hiba(korny, "GET", f"/tabla/fo/mentes/{rossz}").kod == 404
    h = hiba(korny, "POST", "/tabla/fo/visszaallit", torzs=j({"mentes": mentes["id"], "elozo": ver1}))
    assert h.kod == 409 and h.tobblet["verzio"] == ver2
    assert hiba(korny, "POST", "/tabla/fo/visszaallit", torzs=j({"mentes": "20200101T000000Z-aaaaaaaaaaaaaaaa", "elozo": ver2})).kod == 404
    assert hiba(korny, "POST", "/tabla/fo/visszaallit", torzs=j({"mentes": 5, "elozo": ver2})).kod == 400
    kod, r = kezel(korny, "POST", "/tabla/fo/visszaallit", torzs=j({"mentes": mentes["id"], "elozo": ver2}))
    assert kod == 200 and set(r) == {"verzio", "tabla"} and r["tabla"]["cim"] == "A"
    assert kezel(korny, "GET", "/tabla/fo") == (200, {"tabla": r["tabla"], "verzio": r["verzio"]})


# --------------------------------------------------------------------------------------- kártya

def test_kartya(korny):
    kod, r = kezel(korny, "POST", "/tabla/fo/kartya", torzs=j({
        "cim": "Rádió", "pontok": ["egy", {"szoveg": "kettő", "szint": 1}], "linkek": ["https://example.com"],
        "jelolesek": ["kutatas"], "forras": "ugynok"}))
    assert kod == 200 and set(r) == {"verzio", "id"} and r["id"].startswith("k-")
    tabla = kezel(korny, "GET", "/tabla/fo")[1]["tabla"]
    k = next(k for k in tabla["kartyak"] if k["id"] == r["id"])
    assert (k["cim"], k["forras"], k["uj"], k["jelolesek"]) == ("Rádió", "ugynok", True, ["kutatas"])
    assert [(p["szoveg"], p["szint"]) for p in k["pontok"]] == [("egy", 0), ("kettő", 1)] and k["linkek"][0]["tipus"] == "web"
    assert "### Rádió" in (korny.mappa / "tablak" / "fo.md").read_text(encoding="utf-8")
    for torzs in ({}, {"cim": 5}, {"cim": "x", "pontok": "szöveg"}, {"cim": "x", "linkek": ["javascript:alert(1)"]},
                  {"cim": "x", "jelolesek": ["nincs"]}, {"cim": "x", "forras": 5}):
        assert hiba(korny, "POST", "/tabla/fo/kartya", torzs=j(torzs)).kod == 400, torzs
    assert hiba(korny, "POST", "/tabla/nincs/kartya", torzs=j({"cim": "x"})).kod == 404
    assert len(kezel(korny, "GET", "/tabla/fo")[1]["tabla"]["kartyak"]) == 1


# ---------------------------------------------------------------------------------------- export

def test_export(korny):
    t = tabla_cimmel("Export", 2)
    t["madzagok"] = [{"id": "m-1", "a": {"kartya": "k-0"}, "b": {"kartya": "k-1"}}]
    kezel(korny, "PUT", "/tabla/fo", torzs=j({"tabla": t, "elozo": kezel(korny, "GET", "/tabla/fo")[1]["verzio"]}))
    kod, r = kezel(korny, "POST", "/tabla/fo/export", torzs=j({}))
    assert kod == 200 and r["kihagyott"] == [] and r["ut"] == str(korny.mappa / "export" / "fo.canvas")
    assert len(json.loads(open(r["ut"], encoding="utf-8").read())["nodes"]) == 2
    assert hiba(korny, "POST", "/tabla/nincs/export", torzs=j({})).kod == 404


# ------------------------------------------------------------------------------------------ link

def test_link_hamis_lekerovel(korny, hamis):
    kod, r = kezel(korny, "GET", "/link", f"url=https%3A%2F%2Fyoutu.be%2F{VID}%3Ft%3D90")
    assert kod == 200 and list(r) == ["tipus", "azon", "cim", "kep", "beagyaz"]
    assert (r["tipus"], r["azon"], r["cim"], r["kep"]) == ("youtube", VID, "Hamis cím", KEP)
    assert r["beagyaz"].endswith("?start=90") and len(hamis.lekerve) == 1
    drive = kezel(korny, "GET", "/link", "url=https%3A%2F%2Fdrive.google.com%2Ffile%2Fd%2F1AbCdEfGhIjKlMn%2Fview")[1]
    assert drive["tipus"] == "drive-fajl" and drive["cim"] is None
    web = kezel(korny, "GET", "/link", "url=https%3A%2F%2Fwww.example.com")[1]
    assert web == {"tipus": "web", "azon": None, "cim": "example.com", "kep": None, "beagyaz": None}
    assert len(hamis.lekerve) == 1                                                  # csak a YouTube-link hívott
    for lekerdezes in ("", "url=", "url=javascript%3Aalert(1)", "x=1"):
        assert hiba(korny, "GET", "/link", lekerdezes).kod == 400, lekerdezes


# ---------------------------------------------------------------------------------------- felfed

def test_felfed_hamis_felfedovel(korny, hamis, tmp_path):
    cel = tmp_path / "cél mappa"
    cel.mkdir()
    assert kezel(korny, "POST", "/felfed", torzs=j({"ut": str(cel)})) == (200, {"ok": True})
    assert hamis.felfedve == [str(cel)]
    hamis.felfedve.clear()
    assert hiba(korny, "POST", "/felfed", torzs=j({"ut": str(tmp_path / "nincs")})).kod == 404
    for rossz in ({"ut": "relativ"}, {"ut": ""}, {"ut": 5}, {}, {"ut": "/tmp\x00x"}):
        assert hiba(korny, "POST", "/felfed", torzs=j(rossz)).kod == 400, rossz
    assert hamis.felfedve == []
    hamis.felfedo_hiba = OSError("nem megy")
    assert hiba(korny, "POST", "/felfed", torzs=j({"ut": str(cel)})).kod == 500


# ------------------------------------------------------------------- útvonal, metódus, törzs

def test_ismeretlen_ut_404(korny):
    for ut in ("", "/", "/nincs", "/tabla", "/tabla/", "/tabla/fo/ismeretlen", "/tabla/fo/mentes", "/tabla/fo/mentes/",
               "/tabla/fo/verzio/x", "/egeszseg/x", "/tablak/x", "/api/egeszseg", "egeszseg"):
        h = hiba(korny, "GET", ut)
        assert h.kod == 404 and h.uzenet and h.allow is None, ut


def test_rossz_metodus_405_az_allow_val(korny):
    elvart = {"/egeszseg": "GET", "/tablak": "GET", "/link": "GET", "/felfed": "POST", "/tabla/fo": "GET, PUT",
              "/tabla/fo/verzio": "GET", "/tabla/fo/mentesek": "GET", "/tabla/fo/mentes/x": "GET",
              "/tabla/fo/visszaallit": "POST", "/tabla/fo/kartya": "POST", "/tabla/fo/export": "POST"}
    for ut, allow in elvart.items():
        engedett = [m.strip() for m in allow.split(",")]
        for metodus in ("GET", "PUT", "POST", "DELETE", "PATCH", "HEAD", "OPTIONS", "FOO"):
            if metodus in engedett:
                continue
            h = hiba(korny, metodus, ut, torzs=j({}))
            assert (h.kod, h.allow) == (405, allow), (metodus, ut)
    assert hiba(korny, "DELETE", "/tabla/NAGY").kod == 405                       # a metódus a névnél előbb dől el


def test_hibas_torzs_400(korny):
    ver = kezel(korny, "GET", "/tabla/fo")[1]["verzio"]
    for torzs in (None, b"", b"{nem json", b"\xff\xfe", b"[1, 2]", b"null", b'"szoveg"', b"[" * 200_000):
        for metodus, ut in (("PUT", "/tabla/fo"), ("POST", "/tabla/fo/kartya"), ("POST", "/tabla/fo/visszaallit"),
                            ("POST", "/tabla/fo/export"), ("POST", "/felfed")):
            h = hiba(korny, metodus, ut, torzs=torzs)
            assert h.kod == 400 and h.uzenet, (metodus, ut, torzs)
    assert kezel(korny, "GET", "/tabla/fo")[1]["verzio"] == ver                  # semmi sem íródott
    assert hiba(korny, "PUT", "/tabla/fo", torzs=b" " * 4_000_001).kod == 413     # a mag a túlméretes törzset sem értelmezi
    assert kezel(korny, "GET", "/tablak", torzs=b"{nem json")[0] == 200          # GET-nél a törzs nem számít


def test_varatlan_kivetel_500_belso_hiba_a_reszlet_a_stderr_re(korny, monkeypatch, capsys):
    def felrobban(mappa):
        raise RuntimeError("titkos belső részlet /Users/valaki/x")

    monkeypatch.setattr(tarolo, "lista", felrobban)
    h = hiba(korny, "GET", "/tablak")
    assert (h.kod, h.uzenet, h.tobblet) == (500, "belső hiba", None)
    err = capsys.readouterr().err
    assert "RuntimeError" in err and "titkos belső részlet" in err and err.strip().count("\n") == 0
    monkeypatch.undo()
    assert kezel(korny, "GET", "/tablak")[0] == 200


def test_egeszseg_a_szerver_felhasznalojanak_uid_jat_adja(korny):
    """több fiókos Macen a másik felhasználó appja ebből ismeri föl, hogy nem az övé a szerver."""
    kod, adat = kezel(korny, "GET", "/egeszseg")
    assert kod == 200 and adat["uid"] == os.getuid() and isinstance(adat["uid"], int)
