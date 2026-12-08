"""A műveletek tesztjei: azonosítók, végpont-nevek, a kivonat (aranyminta), a jelöltek, az ügynök kártyája."""
from __future__ import annotations

import copy
import re

import pytest

from redstring import muveletek, tarolo
from redstring.muveletek import jeloltek, kartya_hozzaad, kivonat, uj_azonosito, vegpont_neve
from redstring.tarolo import TablaHiba


def pelda_tabla() -> dict:
    """A megbízás példája táblává építve. Eltérés a szövegtől: a „Költségvetés › stúdió” madzag-végponthoz kell egy
    „Költségvetés” kártya is (k-b2, pont p-8), mert a megbízás példájában ilyen kártya nincs a listában."""
    return tarolo.ervenyesit({
        "formatum": "redstring/1", "cim": "Példa",
        "kartyak": [
            {"id": "k-a1", "x": 0, "y": 0, "cim": "Rádió-kampány", "jelolesek": ["kutatas"],
             "pontok": [{"id": "p-1", "szoveg": "őszi akció"},
                        {"id": "p-2", "szoveg": "30 mp-es szpot"},
                        {"id": "p-3", "szoveg": "női hang", "szint": 1, "jelolesek": ["kutatas"]}],
             "linkek": [{"id": "l-1", "url": "https://youtu.be/dQw4w9WgXcQ", "tipus": "youtube", "cim": "Videó címe"}]},
            {"id": "k-c3", "x": 300, "y": 0, "cim": "30 mp-es szpot",
             "pontok": [{"id": "p-9", "szoveg": "stúdió"}]},
            {"id": "k-b2", "x": 600, "y": 0, "cim": "Költségvetés", "pontok": [{"id": "p-8", "szoveg": "stúdió"}]},
        ],
        "tuk": [{"id": "t-1", "x": 500, "y": 200, "cimke": "HATÁRIDŐ"}],
        "madzagok": [
            {"id": "m-1", "a": {"kartya": "k-a1", "pont": "p-1"}, "b": {"kartya": "k-b2", "pont": "p-8"}, "cimke": "drága"},
            {"id": "m-2", "a": {"kartya": "k-a1"}, "b": {"tu": "t-1"}},
            {"id": "m-3", "a": {"kartya": "k-a1", "pont": "p-2"}, "b": {"kartya": "k-c3"}, "fajta": "ag"},
        ],
    })


ARANYMINTA = """\
## Kártyák

### Rádió-kampány  [Kutatást igényel]  (k-a1)
- őszi akció  (p-1)
- 30 mp-es szpot  → gyerek-kártya: „30 mp-es szpot” (k-c3)  (p-2)
  - női hang  [Kutatást igényel]  (p-3)
- link [youtube]: Videó címe — https://youtu.be/dQw4w9WgXcQ

### 30 mp-es szpot  (k-c3)  ← szülő: „Rádió-kampány › 30 mp-es szpot”
- stúdió  (p-9)

### Költségvetés  (k-b2)
- stúdió  (p-8)

## Tűk
- HATÁRIDŐ  (t-1)

## Madzagok
- „Rádió-kampány › őszi akció” — „Költségvetés › stúdió”  [drága]
- „Rádió-kampány” — tű „HATÁRIDŐ”

## Kutatást igényel
- Rádió-kampány
- Rádió-kampány › női hang
"""


# ----------------------------------------------------------------------------------- azonosítók

@pytest.mark.parametrize("elotag", ["k", "k-", "p", "tu"])
def test_uj_azonosito_alakja(elotag):
    a = uj_azonosito(elotag)
    assert re.fullmatch(rf"{elotag.rstrip('-')}-[a-z0-9]{{10}}", a)
    assert tarolo.ID_MINTA.fullmatch(a)


def test_uj_azonosito_egyedi():
    assert len({uj_azonosito("k") for _ in range(2000)}) == 2000


# ------------------------------------------------------------------------------------ végpont-név

def test_vegpont_neve_minden_alak():
    t = pelda_tabla()
    assert vegpont_neve(t, {"kartya": "k-a1"}) == "„Rádió-kampány”"
    assert vegpont_neve(t, {"kartya": "k-a1", "pont": "p-3"}) == "„Rádió-kampány › női hang”"
    assert vegpont_neve(t, {"tu": "t-1"}) == "tű „HATÁRIDŐ”"


def test_vegpont_neve_ures_cimek_es_hosszu_pont():
    t = tarolo.ervenyesit({"formatum": "redstring/1", "cim": "x", "tuk": [{"id": "t", "x": 0, "y": 0}], "madzagok": [],
                           "kartyak": [{"id": "k", "x": 0, "y": 0, "cim": "  \n ",
                                        "pontok": [{"id": "p60", "szoveg": "a" * 60}, {"id": "p61", "szoveg": "b" * 61},
                                                   {"id": "psor", "szoveg": "elso\nmasodik   harmadik"}]}]})
    assert vegpont_neve(t, {"kartya": "k"}) == "„(névtelen kártya)”"
    assert vegpont_neve(t, {"tu": "t"}) == "tű „(névtelen)”"
    assert vegpont_neve(t, {"kartya": "k", "pont": "p60"}) == "„(névtelen kártya) › " + "a" * 60 + "”"        # pont 60: nincs „…”
    assert vegpont_neve(t, {"kartya": "k", "pont": "p61"}) == "„(névtelen kártya) › " + "b" * 60 + "…”"      # 61: levágva
    assert vegpont_neve(t, {"kartya": "k", "pont": "psor"}) == "„(névtelen kártya) › elso masodik harmadik”"
    assert vegpont_neve(t, {"kartya": "nincs"}) == "„(hiányzó elem)”"


# ------------------------------------------------------------------------------------- kivonat

def test_kivonat_aranyminta():
    assert kivonat(pelda_tabla()) == ARANYMINTA


def test_kivonat_a_megbizas_peldaszovegevel_egyezik_a_koltsegvetes_szakasz_nelkul():
    """A megbízás példájából csak a „Költségvetés” kártya-szakasz hiányzik (a példában ilyen kártya nincs)."""
    szoveg = kivonat(pelda_tabla()).replace("### Költségvetés  (k-b2)\n- stúdió  (p-8)\n\n", "")
    assert "### 30 mp-es szpot  (k-c3)  ← szülő: „Rádió-kampány › 30 mp-es szpot”\n- stúdió  (p-9)\n\n## Tűk" in szoveg
    assert szoveg.startswith("## Kártyák\n\n### Rádió-kampány  [Kutatást igényel]  (k-a1)\n- őszi akció  (p-1)\n")
    assert szoveg.endswith("## Kutatást igényel\n- Rádió-kampány\n- Rádió-kampány › női hang\n")


def test_kivonat_ures_es_csak_egy_szakasz():
    assert kivonat(tarolo.ures_tabla()) == ""
    t = tarolo.ures_tabla()
    t["tuk"] = [{"id": "t-1", "x": 0, "y": 0, "cimke": ""}]
    assert kivonat(t) == "## Tűk\n- (névtelen)  (t-1)\n"
    t = tarolo.ures_tabla()
    t["kartyak"] = [{"id": "k-1", "x": 0, "y": 0, "cim": ""}]
    assert kivonat(t) == "## Kártyák\n\n### (névtelen kártya)  (k-1)\n"


def test_kivonat_agak_nem_szerepelnek_a_madzagok_alatt():
    t = pelda_tabla()
    t["madzagok"] = [m for m in t["madzagok"] if m["fajta"] == "ag"]
    szoveg = kivonat(t)
    assert "## Madzagok" not in szoveg and "→ gyerek-kártya" in szoveg and "← szülő" in szoveg
    t["madzagok"].append({"id": "m-7", "a": {"tu": "t-1"}, "b": {"kartya": "k-c3"}, "cimke": "", "fajta": "madzag"})
    assert "## Madzagok\n- tű „HATÁRIDŐ” — „30 mp-es szpot”\n" in kivonat(t)


def test_kivonat_forras_tobb_jeloles_es_tobbsoros_szoveg():
    t = pelda_tabla()
    t["jelolesek"].append({"id": "fontos", "nev": "Fontos"})
    t["kartyak"][0]["jelolesek"] = ["kutatas", "fontos"]
    t["kartyak"][0]["forras"] = "ugynok"
    t["kartyak"][0]["pontok"][0]["szoveg"] = "első sor\nmásodik sor"
    szoveg = kivonat(t)
    assert "### Rádió-kampány  [Kutatást igényel] [Fontos]  {forrás: ugynok}  (k-a1)\n" in szoveg
    assert "- első sor második sor  (p-1)\n" in szoveg
    assert "## Fontos\n- Rádió-kampány\n" in szoveg
    assert kivonat(t).count("## Kutatást igényel") == 1


def test_kivonat_a_jeloles_neve_a_definiciobol_jon():
    t = pelda_tabla()
    t["jelolesek"][0]["nev"] = "Utánajárás"
    szoveg = kivonat(t)
    assert "[Utánajárás]" in szoveg and "## Utánajárás" in szoveg and "Kutatást igényel" not in szoveg


def test_kivonat_nem_modositja_a_bemenetet():
    t = pelda_tabla()
    eredeti = copy.deepcopy(t)
    kivonat(t)
    assert t == eredeti


# -------------------------------------------------------------------------------------- jelöltek

def test_jeloltek_kapcsolatokkal():
    t = pelda_tabla()
    t["madzagok"].append({"id": "m-5", "a": {"kartya": "k-a1", "pont": "p-3"}, "b": {"kartya": "k-c3"}, "cimke": "", "fajta": "madzag"})
    assert jeloltek(t) == [
        {"hol": "Rádió-kampány", "kartya": "k-a1", "pont": None, "kapcsolatok": ["tű „HATÁRIDŐ”"]},
        {"hol": "Rádió-kampány › női hang", "kartya": "k-a1", "pont": "p-3", "kapcsolatok": ["„30 mp-es szpot”"]},
    ]
    assert jeloltek(t, "kutatas") == jeloltek(t)


def test_jeloltek_a_masik_veg_neve_es_az_ag_is_kapcsolat():
    t = pelda_tabla()
    t["kartyak"][0]["pontok"][1]["jelolesek"] = ["kutatas"]              # p-2: az ág szülő-pontja
    t["kartyak"][1]["jelolesek"] = ["kutatas"]                           # k-c3: az ág gyerek-kártyája
    ki = {(e["kartya"], e["pont"]): e["kapcsolatok"] for e in jeloltek(t)}
    assert ki[("k-a1", "p-2")] == ["„30 mp-es szpot”"]
    assert ki[("k-c3", None)] == ["„Rádió-kampány › 30 mp-es szpot”"]
    assert ki[("k-a1", None)] == ["tű „HATÁRIDŐ”"]                       # a pont-szintű madzagok nem a kártyáéi


def test_jeloltek_masik_jeloles_es_nincs_talalat():
    t = pelda_tabla()
    assert jeloltek(t, "nincs-ilyen") == []
    t["jelolesek"].append({"id": "fontos", "nev": "Fontos"})
    t["kartyak"][2]["jelolesek"] = ["fontos"]
    assert jeloltek(t, "fontos") == [{"hol": "Költségvetés", "kartya": "k-b2", "pont": None,
                                      "kapcsolatok": []}]
    assert jeloltek(tarolo.ures_tabla()) == []


# ------------------------------------------------------------------------------- kartya_hozzaad

def test_kartya_hozzaad_alap():
    t = pelda_tabla()
    eredeti = copy.deepcopy(t)
    uj, kid = kartya_hozzaad(t, "Új ötlet")
    assert t == eredeti                                                   # a bemenetet nem módosítja
    assert tarolo.ervenyesit(uj) == uj
    k = uj["kartyak"][-1]
    assert k["id"] == kid and re.fullmatch(r"k-[a-z0-9]{10}", kid)
    assert (k["cim"], k["szel"], k["pontok"], k["linkek"], k["jelolesek"]) == ("Új ötlet", 260, [], [], [])
    assert "uj" not in k and "forras" not in k
    assert len(uj["kartyak"]) == 4 and uj["kartyak"][:3] == t["kartyak"]


def _atfedo_parok(kartyak: list) -> list:
    """Az (id, id) párok, amelyek (becsült) befoglaló téglalapja átfed — margó nélkül, szigorúan."""
    dobozok = [(k["id"], (k["x"], k["y"], k["x"] + k.get("szel", 260),
                          k["y"] + 70 + 32 * len(k.get("pontok", [])) + 60 * len(k.get("linkek", [])))) for k in kartyak]   # saját becslés
    return [(a, b) for i, (a, da) in enumerate(dobozok) for b, db in dobozok[i + 1:]
            if da[0] < db[2] and db[0] < da[2] and da[1] < db[3] and db[1] < da[3]]


def test_kartya_hozzaad_ures_tablan_a_nezet_kozepe_korul():
    t = tarolo.ures_tabla()
    t["nezet"] = {"kx": 100, "ky": 50, "nagyitas": 1}
    t["kartyak"] = []
    t, _ = kartya_hozzaad(t, "első", forras="ugynok")
    assert (t["kartyak"][0]["x"], t["kartyak"][0]["y"]) == (100 - 130, 50 - 60)
    assert t["kartyak"][0].get("uj") is True


def test_kartya_hozzaad_tiz_kartya_nulla_atfedes():
    t = tarolo.ures_tabla()
    t["kartyak"] = []
    for i in range(10):
        t, _ = kartya_hozzaad(t, f"kártya {i}", pontok=["a", "b", "c"][: i % 4], linkek=["https://example.com/x"] if i % 3 == 0 else ())
    assert len(t["kartyak"]) == 10
    assert _atfedo_parok(t["kartyak"]) == []
    assert len({(k["x"], k["y"]) for k in t["kartyak"]}) == 10


def test_kartya_hozzaad_meglevo_elrendezes_mellett_nem_fed_at():
    t = tarolo.ures_tabla()
    t["nezet"] = {"kx": 100, "ky": 50, "nagyitas": 1}
    t["kartyak"] = [
        {"id": "k-a", "x": -30, "y": -10, "szel": 260, "cim": "A", "pontok": [{"id": "p-1", "szoveg": "x"}] * 1},
        {"id": "k-b", "x": 300, "y": -10, "szel": 400, "cim": "B"},                      # széles
        {"id": "k-c", "x": -30, "y": 150, "szel": 260, "cim": "C",
         "pontok": [{"id": f"p-{i}", "szoveg": "y"} for i in range(2, 12)]},            # magas
    ]
    t = tarolo.ervenyesit(t)
    assert _atfedo_parok(t["kartyak"]) == []
    for i in range(6):
        t, _ = kartya_hozzaad(t, f"új {i}", pontok=["egy", "kettő"])
    assert _atfedo_parok(t["kartyak"]) == []
    t, _ = kartya_hozzaad(t, "emberi")
    assert _atfedo_parok(t["kartyak"]) == []


def test_felvesz_a_beerkezett_oszlopban_marad_atfedes_nelkul():
    t = tarolo.ures_tabla()
    t["kartyak"] = [{"id": "k-a", "x": 0, "y": 0, "szel": 260, "cim": "saját"}]
    t = tarolo.ervenyesit(t)
    xek = set()
    for i in range(8):
        t, kid = muveletek.felvesz(t, f"bejövő {i}\nelső\nmásodik\nharmadik")
        xek.add(next(k for k in t["kartyak"] if k["id"] == kid)["x"])
    assert len(xek) == 1                                  # ugyanabban az oszlopban
    assert _atfedo_parok(t["kartyak"]) == []


def test_kartya_hozzaad_pontok_linkek_jelolesek():
    uj, kid = kartya_hozzaad(
        pelda_tabla(), "Kampány", pontok=["egy", {"szoveg": "kettő", "szint": 1}, {"szoveg": "három"}],
        linkek=["https://youtu.be/dQw4w9WgXcQ?t=30", "https://example.com/x", "/Users/valaki/Desktop", "~/Desktop"],
        jelolesek=["kutatas"], forras="turing")
    k = next(k for k in uj["kartyak"] if k["id"] == kid)
    assert [(p["szoveg"], p["szint"]) for p in k["pontok"]] == [("egy", 0), ("kettő", 1), ("három", 0)]
    assert k["jelolesek"] == ["kutatas"] and k["forras"] == "turing" and k["uj"] is True
    yt, web, mappa1, mappa2 = k["linkek"]
    assert (yt["tipus"], yt["azon"], yt["url"]) == ("youtube", "dQw4w9WgXcQ", "https://youtu.be/dQw4w9WgXcQ?t=30")
    assert yt["kep"] == "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg" and "cim" not in yt
    assert (web["tipus"], web["cim"], web["url"]) == ("web", "example.com", "https://example.com/x")
    assert (mappa1["tipus"], mappa1["url"], mappa1["azon"]) == ("mappa", "/Users/valaki/Desktop", "/Users/valaki/Desktop")
    assert mappa2["url"].startswith("/") and mappa2["tipus"] == "mappa"
    azonositok = [k["id"]] + [p["id"] for p in k["pontok"]] + [lk["id"] for lk in k["linkek"]]
    assert len(set(azonositok)) == len(azonositok)


def test_kartya_hozzaad_ervenytelen_bemenet():
    t = pelda_tabla()
    for kwargs, resz in (({"linkek": ["javascript:alert(1)"]}, "linkek[0]"),
                         ({"linkek": ["https://ok.hu", ""]}, "linkek[1]"),
                         ({"jelolesek": ["nincs-ilyen"]}, "jelolesek[0]"),
                         ({"jelolesek": ["kutatas", "kutatas"]}, "jelolesek[1]"),
                         ({"pontok": [{"szoveg": "x", "szint": 9}]}, "szint"),
                         ({"pontok": [{"nincs-szoveg": 1}]}, "szoveg"),
                         ({"pontok": [5]}, "pontok[0]"),
                         ({"pontok": "szöveg"}, "pontok"),
                         ({"linkek": "https://a.hu"}, "linkek"),
                         ({"jelolesek": "kutatas"}, "jelolesek"),
                         ({"forras": ""}, "forras"),
                         ({"forras": "x" * 41}, "forras")):
        with pytest.raises(TablaHiba) as h:
            kartya_hozzaad(t, "x", **kwargs)
        assert resz in str(h.value), kwargs
    for cim in ("x" * 501, None, 5):
        with pytest.raises(TablaHiba):
            kartya_hozzaad(t, cim)
    assert kartya_hozzaad(t, "")[0]["kartyak"][-1]["cim"] == ""           # az üres cím érvényes
