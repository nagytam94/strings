"""A tároló tesztjei: ellenőrzés (minden §2-szabály piros esete), normalizálás, írás / ütközés / atomiság,
előzmények és ritkítás vezérelt idővel, visszaállítás, tükör, folyamatok közötti párhuzamosság."""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from redstring import tarolo
from redstring.tarolo import TablaHiba, Utkozes

REPO = Path(__file__).resolve().parent.parent
T0 = 1_800_000_000          # rögzített "most" a vezérelt időhöz (epoch mp)


def alap_tabla() -> dict:
    """Érvényes, kicsi tábla: 3 kártya (az elsőnek egy pontja), 1 tű, nincs madzag."""
    return {
        "formatum": "redstring/1", "cim": "Teszt",
        "nezet": {"kx": 0, "ky": 0, "nagyitas": 1},
        "jelolesek": [{"id": "kutatas", "nev": "Kutatást igényel"}],
        "kartyak": [
            {"id": "k-a", "x": 1, "y": 2, "szel": 260, "cim": "A", "jelolesek": [],
             "pontok": [{"id": "p-a1", "szoveg": "s", "szint": 0, "jelolesek": []}], "linkek": []},
            {"id": "k-b", "x": 10, "y": 20, "cim": "B", "pontok": [{"id": "p-b1", "szoveg": "t"}]},
            {"id": "k-c", "x": 30, "y": 40, "cim": "C"},
        ],
        "tuk": [{"id": "t-1", "x": 5, "y": 5}],
        "madzagok": [],
    }


def link(**kw) -> dict:
    return dict({"id": "l-1", "url": "https://youtu.be/dQw4w9WgXcQ", "tipus": "youtube"}, **kw)


def madzag(mid, a, b, **kw) -> dict:
    return dict({"id": mid, "a": a, "b": b}, **kw)


def ag(mid, szulo_k, szulo_p, gyerek_k) -> dict:
    return madzag(mid, {"kartya": szulo_k, "pont": szulo_p}, {"kartya": gyerek_k}, fajta="ag")


@pytest.fixture
def mappa(tmp_path) -> Path:
    return tmp_path / "adat"


# ------------------------------------------------------------------------------------- ellenőrzés

PIROS = [
    ("formatum hibás", lambda t: t.update(formatum="redstring/2"), "formatum"),
    ("cim hiányzik", lambda t: t.pop("cim"), "cim"),
    ("cim nem szöveg", lambda t: t.update(cim=5), "cim: szöveg"),
    ("cim 201", lambda t: t.update(cim="x" * 201), "cim: túl hosszú"),
    ("cim surrogate", lambda t: t.update(cim="a\ud800b"), "cim: érvénytelen Unicode"),
    ("nezet nem objektum", lambda t: t.update(nezet=3), "nezet: objektum"),
    ("nezet.kx tartományon kívül", lambda t: t["nezet"].update(kx=10_000_001), "nezet.kx"),
    ("nezet.ky nem szám", lambda t: t["nezet"].update(ky="0"), "nezet.ky: szám"),
    ("nezet.kx bool", lambda t: t["nezet"].update(kx=True), "nezet.kx: szám"),
    ("nezet.kx nan", lambda t: t["nezet"].update(kx=float("nan")), "nezet.kx: véges"),
    ("nezet.kx inf", lambda t: t["nezet"].update(kx=float("inf")), "nezet.kx: véges"),
    ("nagyitas 0.05", lambda t: t["nezet"].update(nagyitas=0.05), "nezet.nagyitas"),
    ("nagyitas 4.5", lambda t: t["nezet"].update(nagyitas=4.5), "nezet.nagyitas"),
    ("jelolesek nem lista", lambda t: t.update(jelolesek="x"), "jelolesek: lista"),
    ("jelolesek 21", lambda t: t.update(jelolesek=[{"id": f"j{i}", "nev": "n"} for i in range(21)]), "jelolesek: túl sok"),
    ("jelolés id nagybetű", lambda t: t["jelolesek"].append({"id": "Nagy", "nev": "n"}), "jelolesek[1].id"),
    ("jelolés id ismétlődik", lambda t: t["jelolesek"].append({"id": "kutatas", "nev": "n"}), "jelolesek[1].id: ismétlődő"),
    ("jelolés nev üres", lambda t: t["jelolesek"].append({"id": "x", "nev": ""}), "jelolesek[1].nev"),
    ("jelolés nev 61", lambda t: t["jelolesek"].append({"id": "x", "nev": "n" * 61}), "jelolesek[1].nev"),
    ("jelolés jel 4", lambda t: t["jelolesek"].append({"id": "x", "nev": "n", "jel": "abcd"}), "jelolesek[1].jel"),
    ("kartyak hiányzik", lambda t: t.pop("kartyak"), "kartyak"),
    ("kartyak nem lista", lambda t: t.update(kartyak={}), "kartyak: lista"),
    ("kartyak 2001", lambda t: t.update(kartyak=[{}] * 2001), "kartyak: túl sok"),
    ("kártya nem objektum", lambda t: t["kartyak"].append(7), "kartyak[3]: objektum"),
    ("kártya x hiányzik", lambda t: t["kartyak"][1].pop("x"), "kartyak[1].x: hiányzik"),
    ("kártya x szöveg", lambda t: t["kartyak"][1].update(x="1"), "kartyak[1].x: szám"),
    ("kártya y tartomány", lambda t: t["kartyak"][2].update(y=-10_000_001), "kartyak[2].y"),
    ("szel 159", lambda t: t["kartyak"][0].update(szel=159), "kartyak[0].szel"),
    ("szel 801", lambda t: t["kartyak"][0].update(szel=801), "kartyak[0].szel"),
    ("kártya cim 501", lambda t: t["kartyak"][0].update(cim="x" * 501), "kartyak[0].cim: túl hosszú"),
    ("kártya id érvénytelen", lambda t: t["kartyak"][0].update(id="k a"), "kartyak[0].id: érvénytelen"),
    ("kártya id 65 karakter", lambda t: t["kartyak"][0].update(id="k" * 65), "kartyak[0].id: érvénytelen"),
    ("kártya id ismétlődik", lambda t: t["kartyak"][1].update(id="k-a"), "kartyak[1].id: ismétlődő"),
    ("pont id = korábbi kártya id", lambda t: t["kartyak"][1]["pontok"][0].update(id="k-a"), "kartyak[1].pontok[0].id: ismétlődő"),
    ("tű id = pont id", lambda t: t["tuk"][0].update(id="p-a1"), "tuk[0].id: ismétlődő"),
    ("tű id = link id", lambda t: t["kartyak"][0]["linkek"].append(link(id="t-1")), "tuk[0].id: ismétlődő"),
    ("madzag id = kártya id", lambda t: t["madzagok"].append(madzag("k-a", {"kartya": "k-a"}, {"kartya": "k-b"})), "madzagok[0].id: ismétlődő"),
    ("pontok 301", lambda t: t["kartyak"][0].update(pontok=[{}] * 301), "kartyak[0].pontok: túl sok"),
    ("pont szoveg 4001", lambda t: t["kartyak"][0]["pontok"][0].update(szoveg="x" * 4001), "kartyak[0].pontok[0].szoveg: túl hosszú"),
    ("pont szoveg hiányzik", lambda t: t["kartyak"][0]["pontok"][0].pop("szoveg"), "kartyak[0].pontok[0].szoveg: hiányzik"),
    ("szint 4", lambda t: t["kartyak"][0]["pontok"][0].update(szint=4), "kartyak[0].pontok[0].szint"),
    ("szint -1", lambda t: t["kartyak"][0]["pontok"][0].update(szint=-1), "kartyak[0].pontok[0].szint"),
    ("szint tört", lambda t: t["kartyak"][0]["pontok"][0].update(szint=1.5), "kartyak[0].pontok[0].szint"),
    ("szint bool", lambda t: t["kartyak"][0]["pontok"][0].update(szint=True), "kartyak[0].pontok[0].szint"),
    ("pont jelölés nem definiált", lambda t: t["kartyak"][0]["pontok"][0].update(jelolesek=["nincs"]), "kartyak[0].pontok[0].jelolesek[0]: nem definiált"),
    ("pont jelölés ismétlődik", lambda t: t["kartyak"][0]["pontok"][0].update(jelolesek=["kutatas", "kutatas"]), "kartyak[0].pontok[0].jelolesek[1]: ismétlődő"),
    ("kártya jelölés nem definiált", lambda t: t["kartyak"][2].update(jelolesek=["nincs"]), "kartyak[2].jelolesek[0]: nem definiált"),
    ("kártya jelölés nem szöveg", lambda t: t["kartyak"][2].update(jelolesek=[1]), "kartyak[2].jelolesek[0]"),
    ("linkek 51", lambda t: t["kartyak"][0].update(linkek=[{}] * 51), "kartyak[0].linkek: túl sok"),
    ("link tipus ismeretlen", lambda t: t["kartyak"][0]["linkek"].append(link(tipus="ftp")), "kartyak[0].linkek[0].tipus"),
    ("link url üres", lambda t: t["kartyak"][0]["linkek"].append(link(url="")), "kartyak[0].linkek[0].url"),
    ("link url javascript", lambda t: t["kartyak"][0]["linkek"].append(link(url="javascript:alert(1)", tipus="web")), "kartyak[0].linkek[0].url: http"),
    ("link url 2001", lambda t: t["kartyak"][0]["linkek"].append(link(url="https://a.hu/" + "x" * 2000)), "kartyak[0].linkek[0].url: túl hosszú"),
    ("mappa-link nem abszolút", lambda t: t["kartyak"][0]["linkek"].append(link(url="kep/mappa", tipus="mappa")), "kartyak[0].linkek[0].url: a mappa-link"),
    ("web-link helyi úttal", lambda t: t["kartyak"][0]["linkek"].append(link(url="/etc/passwd", tipus="web")), "kartyak[0].linkek[0].url: http"),
    ("link kep http", lambda t: t["kartyak"][0]["linkek"].append(link(kep="http://i.ytimg.com/x.jpg")), "kartyak[0].linkek[0].kep"),
    ("link cim 301", lambda t: t["kartyak"][0]["linkek"].append(link(cim="x" * 301)), "kartyak[0].linkek[0].cim"),
    ("link azon 301", lambda t: t["kartyak"][0]["linkek"].append(link(azon="x" * 301)), "kartyak[0].linkek[0].azon"),
    ("forras üres", lambda t: t["kartyak"][0].update(forras=""), "kartyak[0].forras"),
    ("forras 41", lambda t: t["kartyak"][0].update(forras="x" * 41), "kartyak[0].forras"),
    ("forras nem szöveg", lambda t: t["kartyak"][0].update(forras=3), "kartyak[0].forras: szöveg"),
    ("uj nem bool", lambda t: t["kartyak"][0].update(uj="igen"), "kartyak[0].uj"),
    ("rogzitett nem bool", lambda t: t["kartyak"][0].update(rogzitett=1), "kartyak[0].rogzitett"),
    ("tuk hiányzik", lambda t: t.pop("tuk"), "tuk"),
    ("tuk 2001", lambda t: t.update(tuk=[{}] * 2001), "tuk: túl sok"),
    ("tű x hiányzik", lambda t: t["tuk"][0].pop("x"), "tuk[0].x: hiányzik"),
    ("tű cimke 201", lambda t: t["tuk"][0].update(cimke="x" * 201), "tuk[0].cimke: túl hosszú"),
    ("tű rogzitett nem bool", lambda t: t["tuk"][0].update(rogzitett="x"), "tuk[0].rogzitett"),
    ("madzagok hiányzik", lambda t: t.pop("madzagok"), "madzagok"),
    ("madzagok 5001", lambda t: t.update(madzagok=[{}] * 5001), "madzagok: túl sok"),
    ("madzag a hiányzik", lambda t: t["madzagok"].append({"id": "m-1", "b": {"tu": "t-1"}}), "madzagok[0].a: hiányzik"),
    ("madzag két azonos végpont", lambda t: t["madzagok"].append(madzag("m-1", {"kartya": "k-a"}, {"kartya": "k-a"})), "madzagok[0]: a két végpont ugyanaz"),
    ("madzag végpont két alak", lambda t: t["madzagok"].append(madzag("m-1", {"kartya": "k-a", "tu": "t-1"}, {"tu": "t-1"})), "madzagok[0].a: a végpont pontosan"),
    ("madzag végpont ismeretlen kulcs", lambda t: t["madzagok"].append(madzag("m-1", {"kartya": "k-a", "x": 1}, {"tu": "t-1"})), "madzagok[0].a: a végpont pontosan"),
    ("madzag végpont csak pont", lambda t: t["madzagok"].append(madzag("m-1", {"pont": "p-a1"}, {"tu": "t-1"})), "madzagok[0].a: a végpont pontosan"),
    ("madzag nem létező kártya", lambda t: t["madzagok"].append(madzag("m-1", {"kartya": "k-x"}, {"tu": "t-1"})), "madzagok[0].a.kartya: nem létező"),
    ("madzag nem létező tű", lambda t: t["madzagok"].append(madzag("m-1", {"kartya": "k-a"}, {"tu": "t-x"})), "madzagok[0].b.tu: nem létező"),
    ("madzag tű id nem szöveg", lambda t: t["madzagok"].append(madzag("m-1", {"kartya": "k-a"}, {"tu": ["t-1"]})), "madzagok[0].b.tu"),
    ("madzag másik kártya pontja", lambda t: t["madzagok"].append(madzag("m-1", {"kartya": "k-a", "pont": "p-b1"}, {"tu": "t-1"})), "madzagok[0].a.pont"),
    ("madzag fajta ismeretlen", lambda t: t["madzagok"].append(madzag("m-1", {"kartya": "k-a"}, {"tu": "t-1"}, fajta="cérna")), "madzagok[0].fajta"),
    ("madzag cimke 201", lambda t: t["madzagok"].append(madzag("m-1", {"kartya": "k-a"}, {"tu": "t-1"}, cimke="x" * 201)), "madzagok[0].cimke"),
    ("ág: a nem pont", lambda t: t["madzagok"].append(madzag("m-1", {"kartya": "k-a"}, {"kartya": "k-b"}, fajta="ag")), "madzagok[0].a: az ág kezdete"),
    ("ág: b pont", lambda t: t["madzagok"].append(madzag("m-1", {"kartya": "k-a", "pont": "p-a1"}, {"kartya": "k-b", "pont": "p-b1"}, fajta="ag")), "madzagok[0].b: az ág vége"),
    ("ág: b tű", lambda t: t["madzagok"].append(madzag("m-1", {"kartya": "k-a", "pont": "p-a1"}, {"tu": "t-1"}, fajta="ag")), "madzagok[0].b: az ág vége"),
    ("ág: ugyanaz a kártya", lambda t: t["madzagok"].append(ag("m-1", "k-a", "p-a1", "k-a")), "madzagok[0]: az ág két kártyája"),
    ("ág: két ág a gyerekbe", lambda t: t["madzagok"].extend([ag("m-1", "k-a", "p-a1", "k-c"), ag("m-2", "k-b", "p-b1", "k-c")]), "madzagok[1].b: ebbe a kártyába már fut ág"),
    ("ág: két ág egy pontból", lambda t: t["madzagok"].extend([ag("m-1", "k-a", "p-a1", "k-b"), ag("m-2", "k-a", "p-a1", "k-c")]), "madzagok[1].a: ebből a pontból már indul ág"),
    ("ág: kör (3 elem)", lambda t: (t["kartyak"][2].update(pontok=[{"id": "p-c1", "szoveg": "u"}]),
                                     t["madzagok"].extend([ag("m-1", "k-a", "p-a1", "k-b"), ag("m-2", "k-b", "p-b1", "k-c"),
                                                           ag("m-3", "k-c", "p-c1", "k-a")])), "madzagok[2]: az ágak kört"),
]


@pytest.mark.parametrize("nev,mutal,var", PIROS, ids=[p[0] for p in PIROS])
def test_ervenyesit_piros_eset(nev, mutal, var):
    t = alap_tabla()
    mutal(t)
    with pytest.raises(TablaHiba) as hiba:
        tarolo.ervenyesit(t)
    assert var in str(hiba.value)


@pytest.mark.parametrize("bemenet", [None, [], "tabla", 3, [alap_tabla()]])
def test_ervenyesit_nem_objektum(bemenet):
    with pytest.raises(TablaHiba) as hiba:
        tarolo.ervenyesit(bemenet)
    assert "JSON-objektum" in str(hiba.value)


def test_alap_tabla_es_zold_szelek_elfogadva():
    assert tarolo.ervenyesit(alap_tabla())["cim"] == "Teszt"
    t = alap_tabla()
    t["nezet"] = {"kx": -10_000_000, "ky": 10_000_000, "nagyitas": 0.1}
    t["kartyak"][0]["szel"] = 160
    t["kartyak"][1]["szel"] = 800
    t["kartyak"][0]["pontok"][0]["szint"] = 3
    t["kartyak"][2]["id"] = "k" * 64
    t["cim"] = "é" * 200
    ok = tarolo.ervenyesit(t)
    assert ok["nezet"]["nagyitas"] == 0.1 and ok["kartyak"][1]["szel"] == 800
    t["nezet"]["nagyitas"] = 4
    assert tarolo.ervenyesit(t)["nezet"]["nagyitas"] == 4


def test_ures_tabla_ervenyes_es_alapertekek():
    u = tarolo.ures_tabla()
    assert tarolo.ervenyesit(u) == u
    assert u["cim"] == "Fő tábla" and u["jelolesek"] == [{"id": "kutatas", "nev": "Kutatást igényel"}]
    minimalis = tarolo.ervenyesit({"formatum": "redstring/1", "cim": "x", "kartyak": [], "tuk": [], "madzagok": []})
    assert minimalis["nezet"] == {"kx": 0, "ky": 0, "nagyitas": 1}
    assert minimalis["jelolesek"] == [{"id": "kutatas", "nev": "Kutatást igényel"}]
    assert tarolo.ervenyesit(dict(minimalis, jelolesek=[]))["jelolesek"] == []


def test_normalizalas_alapertekek_ismeretlen_mezok_es_sorrend():
    t = alap_tabla()
    t["extra"] = 1
    t["nezet"]["extra"] = 2
    t["kartyak"][1]["extra"] = 3
    t["kartyak"][1]["pontok"][0]["extra"] = 4
    t["tuk"][0]["extra"] = 5
    t["kartyak"][0]["rogzitett"] = False
    t["kartyak"][0]["uj"] = False
    t["kartyak"][2]["rogzitett"] = True
    t["kartyak"][2]["uj"] = True
    t["kartyak"][2]["forras"] = "ugynok"
    t["kartyak"][0]["x"] = 12.3456
    t["kartyak"][0]["y"] = 3.0
    t["kartyak"][0]["linkek"] = [link(extra="x", cim=None, kep=None, azon=None)]
    eredeti = copy.deepcopy(t)
    n = tarolo.ervenyesit(t)
    assert t == eredeti                                        # a bemenetet nem módosítja
    assert "extra" not in n and "extra" not in n["nezet"] and "extra" not in n["kartyak"][1]
    assert "extra" not in n["kartyak"][1]["pontok"][0] and "extra" not in n["tuk"][0]
    a, b, c = n["kartyak"]
    assert a["x"] == 12.35 and a["y"] == 3 and isinstance(a["y"], int)
    assert "rogzitett" not in a and "uj" not in a              # a hamis opcionális bool nem kerül a kimenetbe
    assert c["rogzitett"] is True and c["uj"] is True and c["forras"] == "ugynok"
    assert b["szel"] == 260 and b["jelolesek"] == [] and b["linkek"] == []
    assert b["pontok"][0] == {"id": "p-b1", "szoveg": "t", "szint": 0, "jelolesek": []}
    assert c["cim"] == "C" and c["pontok"] == []
    assert n["tuk"][0] == {"id": "t-1", "x": 5, "y": 5, "cimke": ""}
    assert a["linkek"] == [{"id": "l-1", "url": "https://youtu.be/dQw4w9WgXcQ", "tipus": "youtube"}]   # a null = hiányzó
    assert list(n) == ["formatum", "cim", "nezet", "jelolesek", "kartyak", "tuk", "madzagok"]
    assert list(c) == ["id", "x", "y", "szel", "cim", "jelolesek", "rogzitett", "forras", "uj", "pontok", "linkek"]
    assert [k["id"] for k in n["kartyak"]] == ["k-a", "k-b", "k-c"]       # a sorrend megmarad


def test_kerekites_es_szamformak():
    t = alap_tabla()
    t["kartyak"][0].update(x=-0.001, y=10_000_000, szel=160.004)
    t["kartyak"][1].update(x=1.005, y=2.5)
    n = tarolo.ervenyesit(t)
    assert n["kartyak"][0]["x"] == 0 and isinstance(n["kartyak"][0]["x"], int)
    assert n["kartyak"][0]["szel"] == 160
    assert n["kartyak"][1]["y"] == 2.5 and n["kartyak"][1]["x"] in (1.0, 1.01) and isinstance(n["kartyak"][1]["x"], (int, float))
    t["kartyak"][0]["x"] = 10 ** 400                      # a túl nagy egész hibaüzenete se omoljon össze
    with pytest.raises(TablaHiba):
        tarolo.ervenyesit(t)


def test_ervenyes_madzagok_es_agak_elfogadva():
    t = alap_tabla()
    t["madzagok"] = [
        madzag("m-1", {"kartya": "k-a", "pont": "p-a1"}, {"kartya": "k-b", "pont": "p-b1"}, cimke="drága"),
        madzag("m-2", {"kartya": "k-a"}, {"tu": "t-1"}),
        madzag("m-3", {"kartya": "k-a"}, {"kartya": "k-a", "pont": "p-a1"}),   # kártya → saját pontja: más végpont
        ag("m-4", "k-a", "p-a1", "k-b"),
        ag("m-5", "k-b", "p-b1", "k-c"),
    ]
    n = tarolo.ervenyesit(t)
    assert [m["fajta"] for m in n["madzagok"]] == ["madzag", "madzag", "madzag", "ag", "ag"]
    assert n["madzagok"][1]["cimke"] == ""


def test_sorosit_es_verzio():
    t = tarolo.ervenyesit(alap_tabla())
    b = tarolo.sorosit(t)
    assert b == (json.dumps(t, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    assert b.endswith(b"\n") and b" \"cim\"" in b
    import hashlib
    assert tarolo.verzio(b) == hashlib.sha256(b).hexdigest()[:16] and len(tarolo.verzio(b)) == 16


def test_nev_rendben():
    for jo in ("fo", "a", "0x", "a-b-c", "a" * 40):
        assert tarolo.nev_rendben(jo)
    for rossz in ("", "-a", "A", "a_b", "a/b", "../x", "a" * 41, "a\n", None, 3, "ő"):
        assert not tarolo.nev_rendben(rossz)


def test_alap_mappa(monkeypatch, tmp_path):
    monkeypatch.setenv("REDSTRING_MAPPA", str(tmp_path / "x"))
    assert tarolo.alap_mappa() == tmp_path / "x"
    monkeypatch.setenv("REDSTRING_MAPPA", "~/valami")
    assert tarolo.alap_mappa() == Path.home() / "valami"
    monkeypatch.delenv("REDSTRING_MAPPA")
    assert tarolo.alap_mappa() == Path.home() / "RedString"


# --------------------------------------------------------------------------- írás, ütközés, atomiság

def ideiglenes(mappa: Path) -> list:
    return sorted(p for p in mappa.rglob("*") if p.name.endswith(".tmp"))


def test_ir_uj_tabla_es_olvas(mappa):
    r = tarolo.ir(mappa, "fo", alap_tabla(), None, most=T0)
    f = mappa / "tablak" / "fo.json"
    assert r["valtozott"] is True and r["tukor_hiba"] is None
    assert f.read_bytes() == tarolo.sorosit(tarolo.ervenyesit(alap_tabla()))
    assert r["verzio"] == tarolo.verzio(f.read_bytes())
    tabla, ver = tarolo.olvas(mappa, "fo")
    assert ver == r["verzio"] and tabla["cim"] == "Teszt"
    assert tarolo.aktualis_verzio(mappa, "fo") == ver
    assert tarolo.aktualis_verzio(mappa, "nincs") is None
    with pytest.raises(FileNotFoundError):
        tarolo.olvas(mappa, "nincs")
    assert not ideiglenes(mappa)


def test_mappak_0700(mappa):
    tarolo.ir(mappa, "fo", alap_tabla(), None, most=T0)
    b = alap_tabla()
    b["cim"] = "más"
    tarolo.ir(mappa, "fo", b, tarolo.aktualis_verzio(mappa, "fo"), most=T0 + 1)
    for p in (mappa, mappa / "tablak", mappa / "mentesek", mappa / "mentesek" / "fo"):
        assert (p.stat().st_mode & 0o777) == 0o700, p


def test_ir_rossz_elozo_utkozes_az_aktualis_valtozattal(mappa):
    r = tarolo.ir(mappa, "fo", alap_tabla(), None, most=T0)
    f = mappa / "tablak" / "fo.json"
    elotte = f.read_bytes()
    uj = alap_tabla()
    uj["cim"] = "Más"
    for rossz in (None, "0123456789abcdef", ""):
        with pytest.raises(Utkozes) as u:
            tarolo.ir(mappa, "fo", uj, rossz, most=T0 + 1)
        assert u.value.aktualis == r["verzio"]
    assert f.read_bytes() == elotte                               # az ütközés nem írt semmit
    with pytest.raises(Utkozes) as u:                              # nem létező fájl + nem null elozo
        tarolo.ir(mappa, "masik", alap_tabla(), "abcdefabcdefabcd")
    assert u.value.aktualis is None
    assert not (mappa / "tablak" / "masik.json").exists()


def test_ir_azonos_tartalom_nem_valtoztat(mappa):
    r1 = tarolo.ir(mappa, "fo", alap_tabla(), None, most=T0)
    md = mappa / "tablak" / "fo.md"
    md.unlink()
    r2 = tarolo.ir(mappa, "fo", alap_tabla(), r1["verzio"], most=T0 + 1000)
    assert r2 == {"verzio": r1["verzio"], "valtozott": False, "tukor_hiba": None}
    assert not md.exists()                                         # nincs tükör
    assert not (mappa / "mentesek").exists()                       # nincs mentés
    r3 = tarolo.ir(mappa, "fo", alap_tabla(), r1["verzio"], mentes_elotte=True, most=T0 + 2000)
    assert r3["valtozott"] is False and not (mappa / "mentesek").exists()


def test_ir_ervenytelen_tabla_nem_ir(mappa):
    rossz = alap_tabla()
    rossz["kartyak"][0]["szel"] = 5
    with pytest.raises(TablaHiba):
        tarolo.ir(mappa, "fo", rossz, None)
    assert not (mappa / "tablak" / "fo.json").exists()
    for nev in ("../x", "A", "", "a" * 41):
        with pytest.raises(TablaHiba):
            tarolo.ir(mappa, nev, alap_tabla(), None)


def test_ir_tul_nagy_tabla(mappa):
    t = alap_tabla()
    t["kartyak"][0]["pontok"] = [{"id": f"p-{i}", "szoveg": "x" * 4000} for i in range(300)]
    t["kartyak"][1]["pontok"] = [{"id": f"q-{i}", "szoveg": "y" * 4000} for i in range(300)]
    t["kartyak"][2]["pontok"] = [{"id": f"r-{i}", "szoveg": "z" * 4000} for i in range(300)]
    t["kartyak"].append({"id": "k-d", "x": 0, "y": 0,
                         "pontok": [{"id": f"s-{i}", "szoveg": "w" * 4000} for i in range(300)]})
    with pytest.raises(TablaHiba) as h:
        tarolo.ir(mappa, "fo", t, None)
    assert "túl nagy" in str(h.value)
    assert not (mappa / "tablak" / "fo.json").exists()


@pytest.mark.parametrize("hol", ["mentes", "fo-iras"])
def test_atomi_iras_hiba_eseten_nincs_ideiglenes_fajl_es_a_regi_marad(mappa, monkeypatch, hol):
    r = tarolo.ir(mappa, "fo", alap_tabla(), None, most=T0)
    uj = alap_tabla()
    uj["cim"] = "Más"
    if hol == "fo-iras":                      # a mentés már megvan: a következő írásnál csak a fő fájl íródik
        r = tarolo.ir(mappa, "fo", uj, r["verzio"], most=T0 + 1)
        uj = dict(uj, cim="Harmadik")
    f = mappa / "tablak" / "fo.json"
    elotte = f.read_bytes()
    mentesek_elotte = _tartalmak(mappa)

    def rossz_replace(*a, **k):
        raise OSError("lemez tele (teszt)")

    monkeypatch.setattr(tarolo.os, "replace", rossz_replace)
    with pytest.raises(OSError):
        tarolo.ir(mappa, "fo", uj, r["verzio"], most=T0 + 2)
    monkeypatch.undo()
    assert f.read_bytes() == elotte                      # a régi tartalom sértetlen
    assert _tartalmak(mappa) == mentesek_elotte
    assert not ideiglenes(mappa)


def test_symlink_es_nem_kozonseges_fajlt_nem_olvas(mappa, tmp_path):
    (mappa / "tablak").mkdir(parents=True)
    kulso = tmp_path / "kulso.json"
    kulso.write_bytes(tarolo.sorosit(tarolo.ervenyesit(alap_tabla())))
    (mappa / "tablak" / "link.json").symlink_to(kulso)
    with pytest.raises(TablaHiba) as h:
        tarolo.olvas(mappa, "link")
    assert "nem közönséges" in str(h.value)
    with pytest.raises(TablaHiba):
        tarolo.aktualis_verzio(mappa, "link")
    with pytest.raises(TablaHiba):
        tarolo.ir(mappa, "link", alap_tabla(), None)
    assert kulso.read_bytes() == tarolo.sorosit(tarolo.ervenyesit(alap_tabla()))      # a célfájl érintetlen
    os.mkfifo(mappa / "tablak" / "fifo.json")
    with pytest.raises(TablaHiba):
        tarolo.olvas(mappa, "fifo")                                                   # nem akad el
    (mappa / "tablak" / "nagy.json").write_bytes(b" " * (tarolo.MAX_BAJT + 1))
    with pytest.raises(TablaHiba) as h:
        tarolo.olvas(mappa, "nagy")
    assert "túl nagy" in str(h.value)


def test_olvas_hibas_fajlok(mappa):
    (mappa / "tablak").mkdir(parents=True)
    (mappa / "tablak" / "rossz.json").write_bytes(b"{nem json")
    (mappa / "tablak" / "nemutf.json").write_bytes(b"\xff\xfe\x00")
    (mappa / "tablak" / "mely.json").write_bytes(b"[" * 100_000)
    (mappa / "tablak" / "forma.json").write_text('{"formatum": "redstring/9"}')
    for nev in ("rossz", "nemutf", "mely", "forma"):
        with pytest.raises(TablaHiba):
            tarolo.olvas(mappa, nev)


def test_lista(mappa, tmp_path):
    tarolo.ir(mappa, "fo", alap_tabla(), None, most=T0)
    t2 = tarolo.ures_tabla("Második")
    tarolo.ir(mappa, "masodik", t2, None, most=T0)
    tablak = mappa / "tablak"
    (tablak / "rossz.json").write_bytes(b"nem json")
    (tablak / "Nagy.json").write_bytes(b"{}")                  # érvénytelen név: kimarad
    (tablak / "jegyzet.txt").write_text("x")
    kulso = tmp_path / "k.json"
    kulso.write_text("{}")
    (tablak / "sym.json").symlink_to(kulso)                    # symlink: kimarad
    lista = {e["nev"]: e for e in tarolo.lista(mappa)}
    assert set(lista) == {"fo", "masodik", "rossz"}
    assert lista["fo"]["cim"] == "Teszt" and (lista["fo"]["kartyak"], lista["fo"]["tuk"], lista["fo"]["madzagok"]) == (3, 1, 0)
    assert isinstance(lista["fo"]["modositva"], int)
    assert lista["masodik"]["cim"] == "Második" and lista["masodik"]["kartyak"] == 0
    assert "hiba" in lista["rossz"] and "kartyak" not in lista["rossz"]
    assert tarolo.lista(tmp_path / "nincs-ilyen") == []


def test_biztosit_alap(mappa):
    tarolo.biztosit_alap(mappa)
    t, ver = tarolo.olvas(mappa, "fo")
    assert t == tarolo.ures_tabla() and (mappa / "tablak" / "fo.md").exists()
    t["cim"] = "Átírt"
    tarolo.ir(mappa, "fo", t, ver, most=T0)
    tarolo.biztosit_alap(mappa)                                   # meglévőt nem írja felül
    assert tarolo.olvas(mappa, "fo")[0]["cim"] == "Átírt"


def test_modosit(mappa):
    with pytest.raises(FileNotFoundError):
        tarolo.modosit(mappa, "fo", lambda t: (t, 1))
    tarolo.ir(mappa, "fo", alap_tabla(), None, most=T0)

    def fn(t):
        t["cim"] = "Módosított"
        return t, "eredmeny-érték"

    r = tarolo.modosit(mappa, "fo", fn, most=T0 + 1)
    assert r["eredmeny"] == "eredmeny-érték" and r["tukor_hiba"] is None
    assert r["verzio"] == tarolo.aktualis_verzio(mappa, "fo")
    assert tarolo.olvas(mappa, "fo")[0]["cim"] == "Módosított"
    elotte = (mappa / "tablak" / "fo.json").read_bytes()

    def rossz(t):
        t["kartyak"][0]["szel"] = 1
        return t, None

    with pytest.raises(TablaHiba):
        tarolo.modosit(mappa, "fo", rossz)
    assert (mappa / "tablak" / "fo.json").read_bytes() == elotte
    nincs_valtozas = tarolo.modosit(mappa, "fo", lambda t: (t, None))
    assert nincs_valtozas["verzio"] == r["verzio"]


# ---------------------------------------------------------------------------------- előzmények

def _tartalmak(mappa: Path, nev="fo") -> dict:
    mm = mappa / "mentesek" / nev
    return {p.stem: p.read_bytes() for p in mm.glob("*.json")} if mm.exists() else {}


def _tabla_cimmel(cim: str, kartyak: int = 0) -> dict:
    t = tarolo.ures_tabla(cim)
    t["kartyak"] = [{"id": f"k-{i}", "x": i, "y": i} for i in range(kartyak)]
    return t


def test_mentes_a_ha_meg_nincs_mentes_es_a_lecserelt_allapot_kerul_be(mappa):
    r1 = tarolo.ir(mappa, "fo", _tabla_cimmel("egy"), None, most=T0)
    assert _tartalmak(mappa) == {}                                  # új fájlnál nincs mit menteni
    bajtok1 = (mappa / "tablak" / "fo.json").read_bytes()
    r2 = tarolo.ir(mappa, "fo", _tabla_cimmel("ketto"), r1["verzio"], most=T0 + 5)
    t = _tartalmak(mappa)
    assert list(t.values()) == [bajtok1]                            # a LECSERÉLT állapot bájtjai, változatlanul
    azon = list(t)[0]
    assert azon == f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(T0 + 5))}-{r1['verzio']}"
    ms = tarolo.mentesek(mappa, "fo")
    assert ms == [{"id": azon, "ido": T0 + 5, "kartyak": 0, "tuk": 0, "madzagok": 0}]
    # (nincs (a)/(b)/(c)/(d)) → a harmadik írás nem készít újat
    tarolo.ir(mappa, "fo", _tabla_cimmel("harom"), r2["verzio"], most=T0 + 10)
    assert len(_tartalmak(mappa)) == 1


def test_mentes_b_300_masodperc_hatara(mappa):
    r = tarolo.ir(mappa, "fo", _tabla_cimmel("0"), None, most=T0)
    r = tarolo.ir(mappa, "fo", _tabla_cimmel("1"), r["verzio"], most=T0 + 1)            # (a): az első mentés T0+1-kor
    assert len(_tartalmak(mappa)) == 1
    r = tarolo.ir(mappa, "fo", _tabla_cimmel("2"), r["verzio"], most=T0 + 1 + 300)      # pontosan 300 mp: még nem régebbi
    assert len(_tartalmak(mappa)) == 1
    r = tarolo.ir(mappa, "fo", _tabla_cimmel("3"), r["verzio"], most=T0 + 1 + 301)      # 301 mp: új mentés
    assert len(_tartalmak(mappa)) == 2


def test_mentes_c_nagy_fogyas(mappa):
    r = tarolo.ir(mappa, "fo", _tabla_cimmel("0", 4), None, most=T0)
    r = tarolo.ir(mappa, "fo", _tabla_cimmel("1", 5), r["verzio"], most=T0 + 1)         # (a)
    assert len(_tartalmak(mappa)) == 1
    r = tarolo.ir(mappa, "fo", _tabla_cimmel("2", 3), r["verzio"], most=T0 + 2)         # 5 → 3: nem kevesebb a felénél
    assert len(_tartalmak(mappa)) == 1
    r = tarolo.ir(mappa, "fo", _tabla_cimmel("3", 8), r["verzio"], most=T0 + 3)
    r = tarolo.ir(mappa, "fo", _tabla_cimmel("4", 4), r["verzio"], most=T0 + 4)         # 8 → 4: pontosan a fele, nem kevesebb
    assert len(_tartalmak(mappa)) == 1
    r = tarolo.ir(mappa, "fo", _tabla_cimmel("5", 1), r["verzio"], most=T0 + 5)         # 4 → 1: nagy fogyás, régi ≥ 4
    assert len(_tartalmak(mappa)) == 2
    # a régi < 4 elem: a fogyás nem számít
    r = tarolo.ir(mappa, "fo", _tabla_cimmel("6", 3), r["verzio"], most=T0 + 6)
    r = tarolo.ir(mappa, "fo", _tabla_cimmel("7", 0), r["verzio"], most=T0 + 7)
    assert len(_tartalmak(mappa)) == 2


def test_mentes_d_kert_es_azonos_valtozat_nem_ketszer(mappa):
    ra = tarolo.ir(mappa, "fo", _tabla_cimmel("A"), None, most=T0)
    rb = tarolo.ir(mappa, "fo", _tabla_cimmel("B"), ra["verzio"], most=T0 + 1, mentes_elotte=True)
    assert len(_tartalmak(mappa)) == 1                                                  # A mentve
    rc = tarolo.ir(mappa, "fo", _tabla_cimmel("C"), rb["verzio"], most=T0 + 2, mentes_elotte=True)
    assert len(_tartalmak(mappa)) == 2                                                  # B mentve, bár T0+2 az ablakban van
    # vissza B-re, majd megint felülírás kéréssel: a lecserélt B már a legfrissebb mentés → nem készül még egy
    rb2 = tarolo.ir(mappa, "fo", _tabla_cimmel("B"), rc["verzio"], most=T0 + 3)
    assert rb2["verzio"] == rb["verzio"]
    tarolo.ir(mappa, "fo", _tabla_cimmel("D"), rb2["verzio"], most=T0 + 4, mentes_elotte=True)
    mentesek = tarolo.mentesek(mappa, "fo")
    assert len(mentesek) == 2
    assert sum(1 for m in mentesek if m["id"].endswith("-" + rb["verzio"])) == 1         # a B-ből pontosan egy
    assert mentesek == sorted(mentesek, key=lambda m: (m["ido"], m["id"]), reverse=True)  # legújabb elöl


def _mentes_fajl(mm: Path, ido: int, tartalom: bytes = b"{}") -> str:
    azon = f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(ido))}-{ido % 10 ** 16:016x}"
    mm.mkdir(parents=True, exist_ok=True)
    (mm / f"{azon}.json").write_bytes(tartalom)
    return azon


def test_ritkitas_7_napnal_regebbiekbol_naponta_a_legfrissebb(tmp_path):
    mm = tmp_path / "mentesek" / "fo"
    nap = 86400
    now = 1_800_000_000 - (1_800_000_000 % nap) + 12 * 3600          # egy UTC-nap dél
    regi = [_mentes_fajl(mm, now - 10 * nap + h * 3600) for h in (1, 5, 9)]       # 10 napja: 3 db (csak az utolsó marad)
    kilenc = [_mentes_fajl(mm, now - 9 * nap + h * 3600) for h in (2, 3)]         # 9 napja: 2 db (a későbbi marad)
    hatar_alatt = _mentes_fajl(mm, now - 7 * nap - 1)                              # 7 napnál 1 mp-cel régebbi: ritkítható
    hatar_ra = _mentes_fajl(mm, now - 7 * nap)                                     # pontosan 7 nap: nem régebbi → marad
    friss = [_mentes_fajl(mm, now - 3 * nap + s) for s in (0, 60, 120)]           # 7 napon belül: mind marad
    tarolo._ritkit(mm, now)
    marad = {p.stem for p in mm.glob("*.json")}
    assert marad == {regi[2], kilenc[1], hatar_alatt, hatar_ra, *friss}
    tarolo._ritkit(mm, now)                                                        # idempotens
    assert {p.stem for p in mm.glob("*.json")} == marad


def test_ritkitas_400_fole_a_legregebbiek_torlodnek(tmp_path):
    mm = tmp_path / "mentesek" / "fo"
    now = 1_800_000_000
    azonok = [_mentes_fajl(mm, now - 3600 + i) for i in range(450)]               # mind 7 napon belül, mind külön másodperc
    tarolo._ritkit(mm, now)
    marad = {p.stem for p in mm.glob("*.json")}
    assert len(marad) == 400 and marad == set(azonok[50:])                          # a 50 legrégebbi törlődött
    # az idegen nevű fájlt nem bántja
    (mm / "jegyzet.txt").write_text("x")
    (mm / "nem-mentes.json").write_text("{}")
    tarolo._ritkit(mm, now)
    assert (mm / "jegyzet.txt").exists() and (mm / "nem-mentes.json").exists()


def test_ritkitas_az_ir_utan_fut(mappa):
    nap = 86400
    now = 1_800_000_000
    mm = mappa / "mentesek" / "fo"
    for h in (1, 2, 3):
        _mentes_fajl(mm, now - 10 * nap + h * 3600)
    r = tarolo.ir(mappa, "fo", _tabla_cimmel("0"), None, most=now)
    tarolo.ir(mappa, "fo", _tabla_cimmel("1"), r["verzio"], most=now + 1)         # (a) nem teljesül (már vannak mentések)... (b) igen
    marad = [m for m in tarolo.mentesek(mappa, "fo") if m["ido"] < now - 7 * nap]
    assert len(marad) == 1                                                         # a 10 napos 3 db-ból 1


def test_mentesek_es_mentes_olvas(mappa):
    r = tarolo.ir(mappa, "fo", _tabla_cimmel("régi", 2), None, most=T0)
    tarolo.ir(mappa, "fo", _tabla_cimmel("új"), r["verzio"], most=T0 + 1)
    [m] = tarolo.mentesek(mappa, "fo")
    assert (m["kartyak"], m["tuk"], m["madzagok"]) == (2, 0, 0)
    assert tarolo.mentes_olvas(mappa, "fo", m["id"])["cim"] == "régi"
    for rossz in ("20260101T000000Z-0123456789abcdef", "../../etc/passwd", "", "x"):
        with pytest.raises(FileNotFoundError):
            tarolo.mentes_olvas(mappa, "fo", rossz)
    assert tarolo.mentesek(mappa, "nincs-ilyen") == []
    # olvashatatlan mentés: a lista nem bukik
    (mappa / "mentesek" / "fo" / "20200101T000000Z-aaaaaaaaaaaaaaaa.json").write_bytes(b"nem json")
    lista = tarolo.mentesek(mappa, "fo")
    assert any("hiba" in e for e in lista) and any("kartyak" in e for e in lista)


def test_visszaallit(mappa):
    ra = tarolo.ir(mappa, "fo", _tabla_cimmel("A", 2), None, most=T0)
    rb = tarolo.ir(mappa, "fo", _tabla_cimmel("B", 3), ra["verzio"], most=T0 + 1)
    [m] = tarolo.mentesek(mappa, "fo")                              # A mentve
    with pytest.raises(Utkozes) as u:
        tarolo.visszaallit(mappa, "fo", m["id"], ra["verzio"], most=T0 + 2)             # régi elozo
    assert u.value.aktualis == rb["verzio"]
    with pytest.raises(FileNotFoundError):
        tarolo.visszaallit(mappa, "fo", "20200101T000000Z-aaaaaaaaaaaaaaaa", rb["verzio"])
    assert tarolo.olvas(mappa, "fo")[0]["cim"] == "B"                                    # a hibák nem változtattak
    r = tarolo.visszaallit(mappa, "fo", m["id"], rb["verzio"], most=T0 + 3)
    tabla, ver = tarolo.olvas(mappa, "fo")
    assert tabla["cim"] == "A" and len(tabla["kartyak"]) == 2 and r["verzio"] == ver and r["tabla"] == tabla
    # a lecserélt állapotról (B) van mentés, a (b)-ablak ellenére is
    assert any(e["id"].endswith("-" + rb["verzio"]) for e in tarolo.mentesek(mappa, "fo"))
    # a tükör is frissült
    assert f"változat: {ver}" in (mappa / "tablak" / "fo.md").read_text(encoding="utf-8")


# --------------------------------------------------------------------------------------- tükör

def test_tukor_tartalma(mappa):
    t = alap_tabla()
    t["cim"] = "Első sor\nmásodik"
    r = tarolo.ir(mappa, "fo", t, None, most=T0)
    sorok = (mappa / "tablak" / "fo.md").read_text(encoding="utf-8").split("\n")
    assert sorok[0] == "# Első sor második"
    assert sorok[1] == (f"<!-- Strings tükör — automatikusan íródik, ne szerkeszd · forrás: fo.json · "
                        f"változat: {r['verzio']} -->")
    from redstring import muveletek
    torzs = muveletek.kivonat(tarolo.ervenyesit(t))
    assert "\n".join(sorok[2:]) == "\n" + torzs
    assert "### A  (k-a)" in torzs
    assert not ideiglenes(mappa)


def test_tukor_hibaja_nem_bukas(mappa):
    (mappa / "tablak").mkdir(parents=True)
    (mappa / "tablak" / "fo.md").mkdir()                            # a tükör célja mappa: az írás nem sikerülhet
    r = tarolo.ir(mappa, "fo", alap_tabla(), None, most=T0)
    assert r["valtozott"] is True and r["tukor_hiba"]               # rövid ok
    assert len(r["tukor_hiba"]) < 250
    assert tarolo.olvas(mappa, "fo")[0]["cim"] == "Teszt"           # a JSON mentve
    assert not ideiglenes(mappa)


# -------------------------------------------------------------------------------- párhuzamosság

SCRIPT = """
import sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from redstring import tarolo, muveletek
mappa = Path(sys.argv[2])
for i in range(20):
    tarolo.modosit(mappa, "fo", lambda t, i=i: muveletek.kartya_hozzaad(t, "%s-%d" % (sys.argv[3], i), pontok=["p"]))
"""


def test_ket_folyamat_parhuzamos_modositasa_nem_veszit(mappa):
    tarolo.biztosit_alap(mappa)
    folyamatok = [subprocess.Popen([sys.executable, "-c", SCRIPT, str(REPO), str(mappa), nev],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE) for nev in ("A", "B")]
    try:
        kimenetek = [f.communicate(timeout=120) for f in folyamatok]
    finally:
        for f in folyamatok:
            if f.poll() is None:
                f.kill()
                f.wait()
    for f, (_, err) in zip(folyamatok, kimenetek):
        assert f.returncode == 0, err.decode()
    tabla, _ = tarolo.olvas(mappa, "fo")
    assert len(tabla["kartyak"]) == 40
    cimek = sorted(k["cim"] for k in tabla["kartyak"])
    assert cimek == sorted(f"{n}-{i}" for n in "AB" for i in range(20))
    assert len({k["id"] for k in tabla["kartyak"]}) == 40
    assert not ideiglenes(mappa)
