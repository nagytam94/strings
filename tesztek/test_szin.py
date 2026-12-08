"""A tű és a szabad madzag `szin` mezője (SZIN.md): séma, öröklés, kivonat / tükör, export, képesség-jelző.
Hálózat nincs, a valódi `~/RedString` érintetlen (minden ideiglenes mappán)."""
from __future__ import annotations

import json

import pytest

from redstring import export, muveletek, tarolo
from redstring.api import Kornyezet, kezel
from redstring.tarolo import SZINEK, TablaHiba, ervenyesit

KULCSOK = ["piros", "narancs", "sarga", "zold", "turkiz", "kek", "lila", "szurke"]
NEVEK = ["piros", "narancs", "sárga", "zöld", "türkiz", "kék", "lila", "szürke"]


def tabla() -> dict:
    t = tarolo.ures_tabla("Szín")
    t["kartyak"] = [{"id": "k-a", "x": 0, "y": 0, "cim": "Alfa"}, {"id": "k-b", "x": 400, "y": 0, "cim": "Béta"}]
    t["tuk"] = [{"id": "t-1", "x": 100, "y": 100, "cimke": "Tű", "szin": "kek"},
                {"id": "t-2", "x": 200, "y": 100, "cimke": "Másik", "szin": "zold"}]
    t["madzagok"] = [{"id": "m-1", "a": {"kartya": "k-a"}, "b": {"kartya": "k-b"}}]
    return t


def hiba_uzenet(t: dict) -> str:
    with pytest.raises(TablaHiba) as h:
        ervenyesit(t)
    return str(h.value)


# ------------------------------------------------------------------------------------------- séma

def test_a_szinkeszlet_pontosan_a_nyolc_kulcs_magyar_nevekkel():
    assert list(SZINEK) == KULCSOK and list(SZINEK.values()) == NEVEK


@pytest.mark.parametrize("szin", KULCSOK[1:])
def test_tu_szin_elfogadva(szin):
    t = tabla()
    t["tuk"][0]["szin"] = szin
    assert ervenyesit(t)["tuk"][0]["szin"] == szin


def test_tu_piros_elhagyva():
    t = tabla()
    t["tuk"][0]["szin"] = "piros"
    assert "szin" not in ervenyesit(t)["tuk"][0]


@pytest.mark.parametrize("rossz", ["rózsaszín", "Kek", "kék", "", 3, None, ["kek"], {"a": 1}, True])
def test_tu_hibas_szin_elutasitva_nem_dobodik_el_nemán(rossz):
    t = tabla()
    t["tuk"][0]["szin"] = rossz
    assert "tuk[0].szin" in hiba_uzenet(t)


@pytest.mark.parametrize("szin", KULCSOK)
def test_madzag_szin_elfogadva_a_piros_is_tarolt(szin):
    t = tabla()
    t["madzagok"][0]["szin"] = szin
    assert ervenyesit(t)["madzagok"][0]["szin"] == szin


@pytest.mark.parametrize("rossz", ["rózsaszín", "Kek", "", 3, None, ["kek"], False])
def test_madzag_hibas_szin_elutasitva(rossz):
    t = tabla()
    t["madzagok"][0]["szin"] = rossz
    assert "madzagok[0].szin" in hiba_uzenet(t)


def test_ag_mellett_a_szin_hiba():
    t = tabla()
    t["madzagok"] = [{"id": "m-1", "a": {"kartya": "k-a", "pont": "p-1"}, "b": {"kartya": "k-b"}, "fajta": "ag",
                      "szin": "kek"}]
    t["kartyak"][0]["pontok"] = [{"id": "p-1", "szoveg": "x"}]
    assert "szin" in hiba_uzenet(t)
    t["madzagok"][0].pop("szin")
    assert ervenyesit(t)["madzagok"][0]["fajta"] == "ag"


def test_regi_tabla_valtozatlan_es_nem_kap_szin_mezot():
    t = tabla()
    for x in t["tuk"]:
        x.pop("szin")
    ki = ervenyesit(t)
    assert all("szin" not in x for x in ki["tuk"] + ki["madzagok"])
    assert ervenyesit(ki) == ki


def test_a_jelleg_es_a_szin_fuggetlen():
    t = tabla()
    t["madzagok"][0].update(jelleg="ellentmond", szin="lila")
    m = ervenyesit(t)["madzagok"][0]
    assert (m["jelleg"], m["szin"]) == ("ellentmond", "lila")


# --------------------------------------------------------------------------- tényleges szín

def teny(m: dict) -> str:
    t = tabla()
    t["madzagok"] = [dict(m, id="m-9")]
    ki = ervenyesit(t)
    return muveletek.madzag_szin(ki, ki["madzagok"][0])


def test_tenyleges_szin_sajat_aztan_a_vege_aztan_b_vege_aztan_piros():
    assert teny({"a": {"kartya": "k-a"}, "b": {"kartya": "k-b"}}) == "piros"
    assert teny({"a": {"kartya": "k-a"}, "b": {"tu": "t-1"}}) == "kek"
    assert teny({"a": {"tu": "t-2"}, "b": {"tu": "t-1"}}) == "zold"                 # mindkét vég tű: az `a`
    assert teny({"a": {"kartya": "k-a"}, "b": {"tu": "t-1"}, "szin": "lila"}) == "lila"
    assert teny({"a": {"kartya": "k-a"}, "b": {"tu": "t-1"}, "szin": "piros"}) == "piros"   # a piros TÁROLT: felülír


def test_piros_tu_madzagja_piros():
    t = tabla()
    t["tuk"][0].pop("szin")
    t["madzagok"] = [{"id": "m-9", "a": {"kartya": "k-a"}, "b": {"tu": "t-1"}}]
    ki = ervenyesit(t)
    assert muveletek.madzag_szin(ki, ki["madzagok"][0]) == "piros"


# ------------------------------------------------------------------------------ kivonat és tükör

def gazdag() -> dict:
    t = tabla()
    t["tuk"][0]["meret"] = "fo"
    t["tuk"].append({"id": "t-3", "x": 300, "y": 100, "cimke": "Sima"})
    t["madzagok"] = [
        {"id": "m-1", "a": {"kartya": "k-a"}, "b": {"tu": "t-1"}},                                    # örökölt: kék
        {"id": "m-2", "a": {"kartya": "k-a"}, "b": {"kartya": "k-b"}, "szin": "sarga", "cimke": "miért",
         "jelleg": "felteves"},
        {"id": "m-3", "a": {"kartya": "k-b"}, "b": {"tu": "t-2"}, "szin": "piros"},                   # kimondott piros
        {"id": "m-4", "a": {"kartya": "k-b"}, "b": {"tu": "t-3"}},                                    # piros tű: semmi
    ]
    return ervenyesit(t)


def test_kivonat_a_tu_szinevel():
    k = muveletek.kivonat(gazdag())
    assert "- tű „Tű” (fő téma, kék)  (t-1)" in k
    assert "- tű „Másik” (zöld)  (t-2)" in k
    assert "- Sima  (t-3)" in k                                                    # piros: változatlan alak


def test_kivonat_a_madzag_tenyleges_szinevel():
    k = muveletek.kivonat(gazdag())
    assert "- „Alfa” — tű „Tű”  [kék]\n" in k + "\n"                                # örökölt szín is kiíródik
    assert "- „Alfa” — „Béta”  [miért]  [feltevés]  [sárga]" in k                  # címke, jelleg, szín sorrend
    assert "- „Béta” — tű „Másik”\n" in k + "\n"                                    # kimondott piros: nem íródik ki
    assert "- „Béta” — tű „Sima”\n" in k + "\n"


def test_kivonat_szin_nelkul_pontosan_a_regi():
    t = tabla()
    for x in t["tuk"]:
        x.pop("szin")
    t["tuk"][0]["meret"] = "fo"
    k = muveletek.kivonat(ervenyesit(t))
    assert "- tű „Tű” (fő téma)  (t-1)" in k and "- Másik  (t-2)" in k


def test_a_markdown_tukor_is_tartalmazza_a_szint(tmp_path):
    r = tarolo.ir(tmp_path, "fo", gazdag(), None)
    assert r["tukor_hiba"] is None
    tukor = (tmp_path / "tablak" / "fo.md").read_text(encoding="utf-8")
    assert "tű „Tű” (fő téma, kék)" in tukor and "[sárga]" in tukor and "- „Alfa” — tű „Tű”  [kék]" in tukor


# ------------------------------------------------------------------------------------------ export

def test_export_a_tu_es_a_madzag_tenyleges_szinet_adja():
    adat, _ = export.canvas(gazdag())
    csucs = {n["id"]: n["color"] for n in adat["nodes"] if n["id"].startswith("t-")}
    assert csucs == {"t-1": "#3b6fb6", "t-2": "4", "t-3": "1"}
    el = {e["id"]: e["color"] for e in adat["edges"]}
    assert el == {"m-1": "#3b6fb6", "m-2": "3", "m-3": "1", "m-4": "1"}


# ---------------------------------------------------------------------------- képesség-jelző

def test_egeszseg_kepessegek_listaja(tmp_path):
    kod, adat = kezel(Kornyezet(tmp_path), "GET", "/egeszseg")
    assert kod == 200 and adat["kepessegek"] == ["szin"]


def test_a_szin_a_put_utan_a_lemezrol_is_megvan(tmp_path):
    k = Kornyezet(tmp_path)
    tarolo.biztosit_alap(tmp_path)
    ver = kezel(k, "GET", "/tabla/fo")[1]["verzio"]
    kod, _ = kezel(k, "PUT", "/tabla/fo", torzs=json.dumps({"tabla": gazdag(), "elozo": ver}).encode())
    assert kod == 200
    t = kezel(k, "GET", "/tabla/fo")[1]["tabla"]
    assert t["tuk"][0]["szin"] == "kek" and t["madzagok"][1]["szin"] == "sarga" and t["madzagok"][2]["szin"] == "piros"
