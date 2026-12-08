"""Strings 3, adatmodell és felvétel: madzag `jelleg`, tábla `keretek[]` + levezetett tagság,
kártya `javaslat`, link `pinterest-tabla`; kivonat / tükör az új elemekkel; `redstring felvesz`; `PUT` új táblára.
Hálózat nincs, a valódi `~/RedString` érintetlen (minden ideiglenes mappán)."""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from redstring import api, linkek, muveletek, tarolo
from redstring.api import ApiHiba, Kornyezet, kezel
from redstring.tarolo import TablaHiba, ervenyesit

REPO = Path(__file__).resolve().parent.parent
PNG = b"\x89PNG\r\n\x1a\n" + b"png-tartalom" * 4


def tabla(**extra) -> dict:
    t = tarolo.ures_tabla("Modell 3")
    t["kartyak"] = [{"id": "k-a", "x": 0, "y": 0, "cim": "Alfa"}, {"id": "k-b", "x": 400, "y": 0, "cim": "Béta"}]
    t["madzagok"] = [{"id": "m-1", "a": {"kartya": "k-a"}, "b": {"kartya": "k-b"}}]
    t.update(extra)
    return t


def hiba_uzenet(t: dict) -> str:
    with pytest.raises(TablaHiba) as h:
        ervenyesit(t)
    return str(h.value)


# ====================================================================================== régi fájl

def test_regi_tabla_valtozatlanul_ervenyes_es_nem_kap_uj_kulcsot():
    ki = ervenyesit(tabla())
    assert "keretek" not in ki
    assert all("jelleg" not in m for m in ki["madzagok"])
    assert all("javaslat" not in k for k in ki["kartyak"])
    assert ervenyesit(ki) == ki                                        # idempotens
    assert tarolo.sorosit(ki) == tarolo.sorosit(ervenyesit(tabla()))


def test_regi_fajl_bajtra_ugyanaz_marad_olvasas_iras_utan(tmp_path):
    tarolo.ir(tmp_path, "fo", tabla(), None)
    ut = tmp_path / "tablak" / "fo.json"
    elotte = ut.read_bytes()
    t, ver = tarolo.olvas(tmp_path, "fo")
    r = tarolo.ir(tmp_path, "fo", t, ver)
    assert r["valtozott"] is False and ut.read_bytes() == elotte


# ======================================================================================== jelleg

@pytest.mark.parametrize("jelleg", ["felteves", "ellentmond"])
def test_madzag_jelleg_elfogadva(jelleg):
    t = tabla()
    t["madzagok"][0]["jelleg"] = jelleg
    assert ervenyesit(t)["madzagok"][0]["jelleg"] == jelleg


@pytest.mark.parametrize("rossz", ["kapcsolat", "FELTEVES", "", None, 1, True, ["felteves"]])
def test_madzag_hibas_jelleg_elutasitva(rossz):
    t = tabla()
    t["madzagok"][0]["jelleg"] = rossz
    assert "jelleg" in hiba_uzenet(t)


def test_ag_mellett_a_jelleg_hiba():
    t = tabla()
    t["kartyak"][0]["pontok"] = [{"id": "p-1", "szoveg": "x"}]
    t["madzagok"] = [{"id": "m-1", "fajta": "ag", "a": {"kartya": "k-a", "pont": "p-1"}, "b": {"kartya": "k-b"},
                      "jelleg": "felteves"}]
    assert "jelleg" in hiba_uzenet(t)
    t["madzagok"][0].pop("jelleg")
    assert ervenyesit(t)["madzagok"][0]["fajta"] == "ag"               # jelleg nélkül az ág érvényes


# ======================================================================================== keretek

def keret(**kv) -> dict:
    return dict({"id": "c-abcdefghij", "x": -50, "y": -20, "sz": 600, "m": 300, "cim": "Csoport"}, **kv)


def test_keret_elfogadva_es_normalizalva():
    ki = ervenyesit(tabla(keretek=[keret(x=1.234567, cim="")]))
    assert ki["keretek"] == [{"id": "c-abcdefghij", "x": 1.23, "y": -20, "sz": 600, "m": 300, "cim": ""}]
    assert ervenyesit(tabla(keretek=[]))["keretek"] == []              # az üres lista is megmarad (a jelenléte jelzés)


@pytest.mark.parametrize("kv,rovid", [
    ({"id": "c-abc"}, "azonosító"), ({"id": "k-abcdefghij"}, "azonosító"), ({"id": "c-ABCDEFGHIJ"}, "azonosító"),
    ({"id": "c-abcdefghijk"}, "azonosító"), ({"id": 5}, "azonosító"),
    ({"sz": 119}, "sz"), ({"sz": 6001}, "sz"), ({"m": 79}, "m"), ({"m": 6001}, "m"),
    ({"sz": "600"}, "sz"), ({"m": True}, "m"), ({"x": float("inf")}, "x"), ({"y": float("nan")}, "y"),
    ({"x": 10_000_001}, "x"), ({"cim": 5}, "cim"), ({"cim": "a" * 501}, "cim"),
])
def test_keret_hibas_ertek_elutasitva(kv, rovid):
    assert rovid in hiba_uzenet(tabla(keretek=[keret(**kv)]))


@pytest.mark.parametrize("hianyzo", ["id", "x", "y", "sz", "m"])
def test_keret_hianyzo_mezo(hianyzo):
    k = keret()
    k.pop(hianyzo)
    hiba_uzenet(tabla(keretek=[k]))


def test_keret_hatarok_pontosan():
    ervenyesit(tabla(keretek=[keret(sz=120, m=80)]))
    ervenyesit(tabla(keretek=[keret(sz=6000, m=6000)]))
    sok = [keret(id="c-" + f"{i:010d}") for i in range(60)]
    assert len(ervenyesit(tabla(keretek=sok))["keretek"]) == 60
    assert "túl sok" in hiba_uzenet(tabla(keretek=sok + [keret(id="c-zzzzzzzzzz")]))


def test_keret_azonosito_egyedi_a_teljes_tablaban():
    assert "ismétlődő" in hiba_uzenet(tabla(keretek=[keret(), keret()]))
    t = tabla(keretek=[keret(id="c-0000000001")])
    t["kartyak"][0]["id"] = "c-0000000001"
    t["madzagok"] = []
    assert "ismétlődő" in hiba_uzenet(t)


def tagok_tabla() -> dict:
    t = tabla()
    t["kartyak"] = [
        {"id": "k-bent", "x": 0, "y": 0, "szel": 260, "cim": "Bent"},                   # felső él közepe: (130, 0)
        {"id": "k-el", "x": -130, "y": 100, "szel": 260, "cim": "Széle"},                # közép (0, 100): a keret bal szélén
        {"id": "k-kint", "x": 600, "y": 0, "szel": 260, "cim": "Kint"},                  # közép (730, 0)
        {"id": "k-sarok", "x": -200, "y": 0, "szel": 260, "cim": "Sarok"},               # közép (-70, 0): bal kívül
    ]
    t["tuk"] = [{"id": "t-bent", "x": 300, "y": 200, "cimke": "TŰ"}, {"id": "t-kint", "x": 301, "y": 200, "cimke": "X"}]
    t["madzagok"] = []
    t["keretek"] = [keret(id="c-0000000001", x=0, y=0, sz=300, m=250, cim="Egy"),
                    keret(id="c-0000000002", x=-10, y=-10, sz=2000, m=2000, cim="Fedő")]
    return t


def test_keret_tagok_a_felso_el_kozepe_es_a_tu_pontja():
    t = ervenyesit(tagok_tabla())
    t["keretek"][0]["sz"] = 300
    tagok = muveletek.keret_tagok(t)
    # kártya: közép (130,0) → az 1. keret (a szélek benne); (0,100) → a bal széle, benne; (730,0) → csak a fedő keret;
    # (-70,0) → a fedő keretben (x ≥ -10? NEM: -70 < -10) → egyikben sem
    assert tagok["c-0000000001"]["kartyak"] == ["k-bent", "k-el"]
    assert tagok["c-0000000002"]["kartyak"] == ["k-kint"]
    assert "k-sarok" not in tagok["c-0000000001"]["kartyak"] + tagok["c-0000000002"]["kartyak"]
    assert tagok["c-0000000001"]["tuk"] == ["t-bent"]                   # (300, 200) a jobb szélen: benne
    assert tagok["c-0000000002"]["tuk"] == ["t-kint"]                   # (301, 200): az első keretből kilóg → a második


def test_keret_tagok_elso_talalat_szamit_es_kartya_magassaga_nem():
    t = ervenyesit(tabla(keretek=[keret(id="c-0000000001", x=0, y=0, sz=500, m=100),
                                  keret(id="c-0000000002", x=0, y=0, sz=500, m=100)]))
    t["kartyak"][0].update(x=100, y=50)
    t["kartyak"][1].update(x=100, y=101)                               # felső él a keret ALATT → kint (hiába lógna be)
    tagok = muveletek.keret_tagok(t)
    assert tagok["c-0000000001"]["kartyak"] == ["k-a"] and tagok["c-0000000002"]["kartyak"] == []
    assert muveletek.keret_tagok(ervenyesit(tabla())) == {}            # keret nélkül üres


# ======================================================================================== javaslat

def test_javaslat_jelzo():
    t = tabla()
    t["kartyak"][0].update(javaslat=True, uj=True, forras="kutatás")
    k = ervenyesit(t)["kartyak"][0]
    assert k["javaslat"] is True and k["uj"] is True and k["forras"] == "kutatás"
    t["kartyak"][0]["javaslat"] = False
    assert "javaslat" not in ervenyesit(t)["kartyak"][0]               # a hamis = hiányzik (mint az `uj`)
    t["kartyak"][0]["javaslat"] = "igen"
    assert "javaslat" in hiba_uzenet(t)


# ======================================================================================== pinterest-tabla

def link_tabla(**lk) -> dict:
    t = tabla()
    t["kartyak"][0]["linkek"] = [dict({"id": "l-1", "tipus": "pinterest-tabla",
                                       "url": "https://www.pinterest.com/pinterest/official-news/",
                                       "azon": "pinterest/official-news", "cim": "Official news"}, **lk)]
    return t


def test_pinterest_tabla_link_elfogadva():
    lk = ervenyesit(link_tabla(kep="https://i.pinimg.com/236x/ab/cd.jpg"))["kartyak"][0]["linkek"][0]
    assert lk["azon"] == "pinterest/official-news" and lk["kep"] == "https://i.pinimg.com/236x/ab/cd.jpg"
    assert ervenyesit(link_tabla(url="https://hu.pinterest.com/valaki/tabla%C3%A1/", azon="valaki/tabla%C3%A1"))
    assert "kep" not in ervenyesit(link_tabla())["kartyak"][0]["linkek"][0]


@pytest.mark.parametrize("kv,rovid", [
    ({"azon": None}, "azon"), ({"azon": "csak-egy"}, "azon"), ({"azon": "a/b/c"}, "azon"), ({"azon": "a/ b"}, "azon"),
    ({"azon": "a" * 61 + "/b"}, "azon"), ({"azon": "a/" + "b" * 121}, "azon"), ({"azon": 5}, "azon"),
    ({"url": "http://www.pinterest.com/a/b/"}, "https"), ({"url": "https://evil.com/a/b/"}, "Pinterest"),
    ({"url": "https://pinterest.com.evil.com/a/b/"}, "Pinterest"),
    ({"kep": "https://evil.com/x.jpg"}, "pinimg.com"), ({"kep": "http://i.pinimg.com/x.jpg"}, "https"),
    ({"kep": "https://pinimg.com.evil.com/x.jpg"}, "pinimg.com"),
])
def test_pinterest_tabla_link_hibas_ertek(kv, rovid):
    assert rovid in hiba_uzenet(link_tabla(**kv))


def test_a_regi_pinterest_pin_link_valtozatlan():
    t = tabla()
    t["kartyak"][0]["linkek"] = [{"id": "l-1", "tipus": "pinterest", "url": "https://www.pinterest.com/pin/123/",
                                  "azon": "123", "kep": "https://akarmi.example/x.jpg"}]
    assert ervenyesit(t)["kartyak"][0]["linkek"][0]["kep"] == "https://akarmi.example/x.jpg"      # a pin kép-szabálya marad


# ============================================================================ kivonat és tükör

def gazdag_tabla() -> dict:
    t = tabla()
    t["madzagok"] = [
        {"id": "m-1", "a": {"kartya": "k-a"}, "b": {"kartya": "k-b"}, "cimke": "miért", "jelleg": "felteves"},
        {"id": "m-2", "a": {"kartya": "k-a"}, "b": {"tu": "t-1"}, "jelleg": "ellentmond"},
        {"id": "m-3", "a": {"kartya": "k-b"}, "b": {"tu": "t-1"}},
    ]
    t["tuk"] = [{"id": "t-1", "x": 100, "y": 100, "cimke": "Tű"}]
    t["kartyak"][0]["x"] = 10
    t["kartyak"][1].update(javaslat=True, uj=True, forras="kutatás", x=5000)
    t["kartyak"][1]["linkek"] = [{"id": "l-1", "tipus": "pinterest-tabla",
                                  "url": "https://www.pinterest.com/pinterest/official-news/",
                                  "azon": "pinterest/official-news", "cim": "Official news"}]
    t["keretek"] = [keret(id="c-0000000001", x=0, y=-10, sz=400, m=300, cim="Dobozom"),
                    keret(id="c-0000000002", x=4000, y=0, sz=200, m=200, cim="")]
    return ervenyesit(t)


def test_kivonat_az_uj_elemekkel():
    k = muveletek.kivonat(gazdag_tabla())
    assert "### Béta (javaslat)  {forrás: kutatás}  (k-b)" in k
    assert "- „Alfa” — „Béta”  [miért]  [feltevés]" in k              # címke után a jelleg
    assert "- „Alfa” — tű „Tű”  [ellentmond]" in k
    assert "- „Béta” — tű „Tű”\n" in k + "\n"                         # sima kapcsolat: jelzés nélkül
    assert "## Keretek\n- „Dobozom”: Alfa, tű „Tű”\n- „(névtelen keret)”: (üres)" in k
    assert "- link [pinterest-tabla]: Official news — https://www.pinterest.com/pinterest/official-news/" in k
    assert k.index("## Madzagok") < k.index("## Keretek")


def test_regi_tabla_kivonata_nem_valtozik():
    k = muveletek.kivonat(ervenyesit(tabla()))
    assert "Keretek" not in k and "javaslat" not in k and "[feltevés]" not in k


def test_a_markdown_tukor_ugyanazt_tartalmazza(tmp_path):
    tarolo.ir(tmp_path, "fo", gazdag_tabla(), None)
    tukor = (tmp_path / "tablak" / "fo.md").read_text(encoding="utf-8")
    assert "(javaslat)" in tukor and "[feltevés]" in tukor and "## Keretek" in tukor and "pinterest-tabla" in tukor


# ================================================================================ PUT új táblára

@pytest.fixture
def korny(tmp_path):
    k = Kornyezet(tmp_path / "adat")
    tarolo.biztosit_alap(k.mappa)
    return k


def j(adat) -> bytes:
    return json.dumps(adat).encode("utf-8")


def test_put_uj_tablat_hoz_letre_tartalommal_elozo_null(korny):
    t = gazdag_tabla()
    kod, v = kezel(korny, "PUT", "/tabla/uj-nev", "", j({"tabla": t, "elozo": None}))
    assert kod == 200 and v["valtozott"] is True
    kod, olv = kezel(korny, "GET", "/tabla/uj-nev")
    assert olv["tabla"] == t and olv["verzio"] == v["verzio"]
    assert (korny.mappa / "tablak" / "uj-nev.md").exists()


def test_put_letezo_nevre_elozo_null_409_es_nem_ir_felul(korny):
    elotte = (korny.mappa / "tablak" / "fo.json").read_bytes()
    with pytest.raises(ApiHiba) as h:
        kezel(korny, "PUT", "/tabla/fo", "", j({"tabla": gazdag_tabla(), "elozo": None}))
    assert h.value.kod == 409 and h.value.tobblet["verzio"] and h.value.tobblet["tabla"]["cim"] == "Fő tábla"
    assert (korny.mappa / "tablak" / "fo.json").read_bytes() == elotte


@pytest.mark.parametrize("nev", ["Nagy-Betu", "-kotojel", "a" * 41, "pont.pont"])
def test_put_hibas_nev_400(korny, nev):
    with pytest.raises(ApiHiba) as h:
        kezel(korny, "PUT", f"/tabla/{nev}", "", j({"tabla": tarolo.ures_tabla(), "elozo": None}))
    assert h.value.kod in (400, 404)
    assert not (korny.mappa / "tablak" / f"{nev}.json").exists()


# =========================================================================================== felvesz

def fut(mappa, *args, tabla_nev=None):
    env = dict(os.environ, PYTHONPATH=str(REPO))
    env.pop("REDSTRING_MAPPA", None)
    return subprocess.run([sys.executable, "-m", "redstring.cli", "--mappa", str(mappa), *args], capture_output=True,
                          text=True, timeout=120, env=env, cwd=str(REPO))


def kartyak(mappa, nev="fo") -> list:
    return tarolo.olvas(mappa, nev)[0]["kartyak"]


def test_felvesz_szoveg_cim_es_alpontok_ures_tablan_0_0(tmp_path):
    tarolo.biztosit_alap(tmp_path)                  # a `felvesz` új táblát nem hoz létre: legyen `fo`
    r = fut(tmp_path, "felvesz", "--szoveg", "Új ötlet\nelső pont\n\n  második   pont ")
    assert r.returncode == 0, r.stderr
    k = kartyak(tmp_path)[0]
    assert r.stdout == f"felvéve: „Új ötlet” ({k['id']}) → fo\n"
    assert (k["x"], k["y"]) == (0, 0) and k["uj"] is True and k["forras"] == "telegram"
    assert [p["szoveg"] for p in k["pontok"]] == ["első pont", "második pont"]


def test_felvesz_forras_kapcsolo_es_tabla(tmp_path):
    tarolo.ir(tmp_path, "masik", tarolo.ures_tabla("Másik"), None)
    r = fut(tmp_path, "felvesz", "--tabla", "masik", "--forras", "ugynok", "--szoveg", "X")
    assert r.returncode == 0 and r.stdout.endswith("→ masik\n")
    assert kartyak(tmp_path, "masik")[0]["forras"] == "ugynok"


def test_felvesz_hosszu_elso_sor_a_teljes_sor_alpontba_kerul(tmp_path):
    tarolo.biztosit_alap(tmp_path)                  # a `felvesz` új táblát nem hoz létre: legyen `fo`
    hosszu = "Ez egy nagyon hosszú első sor, " * 5
    r = fut(tmp_path, "felvesz", "--szoveg", hosszu)
    assert r.returncode == 0, r.stderr
    k = kartyak(tmp_path)[0]
    assert len(k["cim"]) <= 80 and k["cim"].endswith("…") and k["pontok"][0]["szoveg"] == " ".join(hosszu.split())


def test_felvesz_tul_hosszu_szoveg_hiba_es_nem_ir(tmp_path):
    tarolo.biztosit_alap(tmp_path)                  # a `felvesz` új táblát nem hoz létre: legyen `fo`
    r = fut(tmp_path, "felvesz", "--szoveg", "C\n" + "\n".join(f"p{i}" for i in range(11)))
    assert r.returncode == 1 and "túl hosszú" in r.stderr
    r = fut(tmp_path, "felvesz", "--szoveg", "C\n" + "x" * 401)
    assert r.returncode == 1 and "túl hosszú" in r.stderr
    assert kartyak(tmp_path) == []
    assert fut(tmp_path, "felvesz", "--szoveg", "C\n" + "\n".join("p" * 400 for _ in range(10))).returncode == 0


def test_felvesz_link_szoveg_nelkul_a_hoszt_a_cim_es_tipusos(tmp_path):
    tarolo.biztosit_alap(tmp_path)                  # a `felvesz` új táblát nem hoz létre: legyen `fo`
    r = fut(tmp_path, "felvesz", "--link", "https://www.example.org/cikk?x=1",
            "--link", "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert r.returncode == 0, r.stderr
    k = kartyak(tmp_path)[0]
    assert k["cim"] == "example.org"
    assert [(lk["tipus"], lk["url"]) for lk in k["linkek"]] == [
        ("web", "https://www.example.org/cikk?x=1"), ("youtube", "https://www.youtube.com/watch?v=dQw4w9WgXcQ")]


def test_felvesz_pinterest_tabla_linkje_tipusos_halozat_nelkul(tmp_path):
    tarolo.biztosit_alap(tmp_path)                  # a `felvesz` új táblát nem hoz létre: legyen `fo`
    r = fut(tmp_path, "felvesz", "--link", "https://hu.pinterest.com/pinterest/official-news/")
    assert r.returncode == 0, r.stderr
    lk = kartyak(tmp_path)[0]["linkek"][0]
    assert (lk["tipus"], lk["azon"], lk["cim"]) == ("pinterest-tabla", "pinterest/official-news", "official news")


@pytest.mark.parametrize("rossz", ["/etc/passwd", "file:///etc/passwd", "javascript:alert(1)", "ftp://x.hu/a", "valami"])
def test_felvesz_csak_http_link(tmp_path, rossz):
    tarolo.biztosit_alap(tmp_path)                  # a `felvesz` új táblát nem hoz létre: legyen `fo`
    r = fut(tmp_path, "felvesz", "--link", rossz)
    assert r.returncode == 1 and "redstring: hiba:" in r.stderr
    assert kartyak(tmp_path) == []


def test_felvesz_kep_a_kepbe_masolodik_cim_kep(tmp_path):
    tarolo.biztosit_alap(tmp_path / "adat")                  # a `felvesz` új táblát nem hoz létre: legyen `fo`
    kep = tmp_path / "telefon.png"
    kep.write_bytes(PNG)
    r = fut(tmp_path / "adat", "felvesz", "--kep", str(kep))
    assert r.returncode == 0, r.stderr
    k = kartyak(tmp_path / "adat")[0]
    lk = k["linkek"][0]
    assert k["cim"] == "Kép" and lk["tipus"] == "kep"
    assert (tmp_path / "adat" / "csatolmanyok" / "fo" / lk["azon"]).read_bytes() == PNG


def test_felvesz_nem_kep_fajl_es_hianyzo_fajl_hiba(tmp_path):
    szoveg = tmp_path / "jegyzet.txt"
    szoveg.write_text("x", encoding="utf-8")
    for ut in (szoveg, tmp_path / "nincs.png"):
        r = fut(tmp_path / "adat", "felvesz", "--kep", str(ut))
        assert r.returncode == 1 and "redstring: hiba:" in r.stderr
    assert not (tmp_path / "adat" / "tablak" / "fo.json").exists() or kartyak(tmp_path / "adat") == []


def test_felvesz_szoveg_link_es_kep_egy_kartyara(tmp_path):
    tarolo.biztosit_alap(tmp_path / "adat")                  # a `felvesz` új táblát nem hoz létre: legyen `fo`
    kep = tmp_path / "k.png"
    kep.write_bytes(PNG)
    r = fut(tmp_path / "adat", "felvesz", "--szoveg", "Vegyes\nalpont", "--link", "https://a.example/x", "--kep", str(kep))
    assert r.returncode == 0, r.stderr
    k = kartyak(tmp_path / "adat")[0]
    assert k["cim"] == "Vegyes" and [lk["tipus"] for lk in k["linkek"]] == ["web", "kep"]


def test_felvesz_tartalom_nelkul_hiba(tmp_path):
    tarolo.biztosit_alap(tmp_path)                                  # kifejezett --mappa csak MEGLÉVŐ adatmappába ír
    elotte = (tmp_path / "tablak" / "fo.json").read_bytes()
    for args in ([], ["--szoveg", ""], ["--szoveg", "  \n "], ["--forras", "x"]):
        r = fut(tmp_path, "felvesz", *args)
        assert r.returncode == 1 and "nincs mit felvenni" in r.stderr, args
    assert (tmp_path / "tablak" / "fo.json").read_bytes() == elotte  # a hibás hívás nem ír


def test_felvesz_nem_hoz_letre_uj_tablat(tmp_path):
    tarolo.biztosit_alap(tmp_path)                                  # kifejezett --mappa csak MEGLÉVŐ adatmappába ír
    r = fut(tmp_path, "felvesz", "--tabla", "nincs", "--szoveg", "X")
    assert r.returncode == 1 and "nincs ilyen tábla" in r.stderr
    assert not (tmp_path / "tablak" / "nincs.json").exists()


def test_beerkezett_oszlop_a_befoglalo_teglalaptol_balra_140_es_lepcso(tmp_path):
    t = tarolo.ures_tabla("Oszlop")
    t["kartyak"] = [{"id": "k-a", "x": 100, "y": 50, "cim": "A"}, {"id": "k-b", "x": 700, "y": -80, "cim": "B"},
                    {"id": "k-c", "x": 300, "y": 900, "cim": "C"}]
    tarolo.ir(tmp_path, "fo", t, None)
    for i in range(3):
        assert fut(tmp_path, "felvesz", "--szoveg", f"Új {i}").returncode == 0
    uj = [k for k in kartyak(tmp_path) if k.get("forras") == "telegram"]
    assert [(k["x"], k["y"]) for k in uj] == [(100 - 340, -80), (100 - 340, -80 + 140), (100 - 340, -80 + 280)]
    k = muveletek.kivonat(tarolo.olvas(tmp_path, "fo")[0])
    assert k.count("{forrás: telegram}") == 3


def test_beerkezett_oszlop_ures_tablan_is_egy_oszlopban_marad(tmp_path):
    tarolo.biztosit_alap(tmp_path)                  # a `felvesz` új táblát nem hoz létre: legyen `fo`
    for i in range(3):
        assert fut(tmp_path, "felvesz", "--szoveg", f"X{i}").returncode == 0
    assert [(k["x"], k["y"]) for k in kartyak(tmp_path)] == [(0, 0), (0, 140), (0, 280)]


def test_felvesz_a_meglevo_elemeket_nem_modositja(tmp_path):
    t = gazdag_tabla()
    tarolo.ir(tmp_path, "fo", t, None)
    elotte = copy.deepcopy(tarolo.olvas(tmp_path, "fo")[0])
    assert fut(tmp_path, "felvesz", "--szoveg", "Új").returncode == 0
    utana = tarolo.olvas(tmp_path, "fo")[0]
    assert utana["kartyak"][:2] == elotte["kartyak"] and utana["madzagok"] == elotte["madzagok"]
    assert utana["keretek"] == elotte["keretek"] and utana["tuk"] == elotte["tuk"]


def test_muveletek_felvesz_a_bemenetet_nem_modositja():
    t = tarolo.ures_tabla("X")
    mas = copy.deepcopy(t)
    uj, kid = muveletek.felvesz(t, "Cím", ["https://a.example/"], [], "telegram")
    assert t == mas and uj["kartyak"][0]["id"] == kid
    with pytest.raises(TablaHiba):
        muveletek.felvesz(t, None, [], [], "telegram")


# ================================================== felvesz: javítások (szöveg a bemenetről)

def fut_bemenettel(mappa, bemenet: str, *args):
    env = dict(os.environ, PYTHONPATH=str(REPO))
    env.pop("REDSTRING_MAPPA", None)
    return subprocess.run([sys.executable, "-m", "redstring.cli", "--mappa", str(mappa), *args], input=bemenet,
                          capture_output=True, text=True, timeout=120, env=env, cwd=str(REPO))


def test_felvesz_hianyzo_alap_tabla_nem_jon_letre(tmp_path):
    """A `felvesz` új táblát nem hoz létre — az alapértelmezett `fo`-t sem."""
    tarolo.ir(tmp_path / "ures", "masik", tarolo.ures_tabla("Másik"), None)     # meglévő adatmappa, de `fo` nélkül
    r = fut(tmp_path / "ures", "felvesz", "--szoveg", "X")
    assert r.returncode != 0 and "nincs ilyen tábla: fo" in r.stderr
    assert not (tmp_path / "ures" / "tablak" / "fo.json").exists()


def test_felvesz_szelso_koordinatan_is_ervenyes_helyet_ad():
    """(Python-fele) A „Beérkezett” oszlop helye a séma koordináta-határai közt marad."""
    t = tarolo.ures_tabla("Szél")
    t["kartyak"] = [{"id": "k-a", "x": -tarolo.MAX_KOORD, "y": 0, "cim": "Bal szél"}]
    x, y = muveletek.beerkezett_hely(ervenyesit(t))
    assert x == -tarolo.MAX_KOORD
    uj, kid = muveletek.felvesz(ervenyesit(t), "Új")                     # nem bukik el az érvényesítésen
    assert next(k for k in uj["kartyak"] if k["id"] == kid)["x"] >= -tarolo.MAX_KOORD
    t2 = tarolo.ures_tabla("Alj")
    t2["kartyak"] = [{"id": "k-a", "x": 0, "y": 0, "cim": "Saját"},
                     {"id": "k-b", "x": -340, "y": tarolo.MAX_KOORD, "cim": "Ügynök", "forras": "x"}]
    uj, kid = muveletek.felvesz(ervenyesit(t2), "Új")
    assert next(k for k in uj["kartyak"] if k["id"] == kid)["y"] <= tarolo.MAX_KOORD


def test_felvesz_szoveg_a_bemenetrol_utf8_tobb_soros(tmp_path):
    tarolo.biztosit_alap(tmp_path)
    r = fut_bemenettel(tmp_path, "Cím árvíztűrő\nelső alpont\n\nmásodik\n", "felvesz", "--szoveg", "-")
    assert r.returncode == 0, r.stderr
    k = kartyak(tmp_path)[0]
    assert k["cim"] == "Cím árvíztűrő" and [p["szoveg"] for p in k["pontok"]] == ["első alpont", "második"]


def test_felvesz_ures_bemenet_nincs_szoveg_es_a_hosszhatar_ugyanaz(tmp_path):
    tarolo.biztosit_alap(tmp_path)
    r = fut_bemenettel(tmp_path, "  \n", "felvesz", "--szoveg", "-")
    assert r.returncode != 0 and "nincs mit felvenni" in r.stderr
    r = fut_bemenettel(tmp_path, "C\n" + "\n".join(f"p{i}" for i in range(11)), "felvesz", "--szoveg", "-")
    assert r.returncode != 0 and "túl hosszú" in r.stderr and kartyak(tmp_path) == []
    r = fut_bemenettel(tmp_path, "", "felvesz", "--szoveg", "-", "--link", "https://a.example/x")
    assert r.returncode == 0 and kartyak(tmp_path)[0]["cim"] == "a.example"        # üres bemenet + link = link-felvétel


@pytest.mark.skipif(not (REPO / "skill" / "SKILL.md").exists(), reason="belső leírás (skill/SKILL.md) — a kiadásban nincs")
def test_a_skill_mintaja_idezett_heredoccal_a_shell_nem_helyettesit_be(tmp_path):
    """A SKILL.md mintája (valódi `/bin/sh -c`) a gazda szövegét SZÓ SZERINT írja a kártyára."""
    import re
    import shlex
    skill = (REPO / "skill" / "SKILL.md").read_text(encoding="utf-8")
    m = re.search(r"```bash\n(redstring felvesz --szoveg - [^\n]*<<'(\w+)')\n.*?\n\2\n```", skill, re.S)
    assert m, "a SKILL.md felvétel-mintája nem a `--szoveg -` + idézett heredoc alak"
    adat = tmp_path / "adat"
    tarolo.biztosit_alap(adat)
    sor = m.group(1).replace("redstring", f"{shlex.quote(sys.executable)} -m redstring.cli --mappa {shlex.quote(str(adat))}", 1)
    sor = sor.replace(" --link 'https://…'", "").replace(" --kep '/út/a/képhez.jpg'", "")
    jelzo = tmp_path / "jelzo"
    szoveg = ("Cím $(echo BETORT) `whoami`\n"
              f"alpont $(touch {jelzo}) `touch {jelzo}`\n"
              "kettős \"idézet\" és \\n marad")
    env = dict(os.environ, PYTHONPATH=str(REPO))
    r = subprocess.run(["/bin/sh", "-c", f"{sor}\n{szoveg}\n{m.group(2)}\n"], capture_output=True, text=True,
                       timeout=120, env=env, cwd=str(REPO))
    assert r.returncode == 0, r.stderr
    assert not jelzo.exists()                                                   # a beágyazott parancs nem futott le
    k = kartyak(adat)[0]
    assert k["cim"] == "Cím $(echo BETORT) `whoami`"
    assert [p["szoveg"] for p in k["pontok"]] == [f"alpont $(touch {jelzo}) `touch {jelzo}`",
                                                 'kettős "idézet" és \\n marad']


@pytest.mark.skipif(not all((REPO / f).exists() for f in ("skill/SKILL.md", "docs/OLVASS-EL.md")), reason="belső leírások — a kiadásban nincsenek")
def test_a_leirasok_nem_mutatnak_idezojeles_szoveg_mintat():
    for fajl in ("skill/SKILL.md", "docs/OLVASS-EL.md"):
        szoveg = (REPO / fajl).read_text(encoding="utf-8")
        assert '--szoveg "' not in szoveg and "--szoveg '" not in szoveg, fajl
        assert "SOHA" in szoveg and "<<'RS_SZOVEG_VEGE'" in szoveg, fajl
