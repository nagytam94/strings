"""`redstring madzag` — madzag két MEGLÉVŐ kártya közé: csak hozzáad, „ÚJ · forrás” jelet kap (mint az ügynök kártyája)."""
from __future__ import annotations

import json

import pytest

from redstring import tarolo
from tesztek.test_cli import fut, kornyezet


@pytest.fixture
def mappa(tmp_path):
    return tmp_path / "adat"


def _tabla(mappa, extra_madzag=()):
    tarolo.ir(mappa, "fo", tarolo.ervenyesit({
        "formatum": "redstring/1", "cim": "T",
        "kartyak": [{"id": "k-a", "x": 0, "y": 0, "cim": "Rádió", "pontok": [{"id": "p-1", "szoveg": "x"}]},
                    {"id": "k-b", "x": 400, "y": 0, "cim": "Költség"},
                    {"id": "k-c", "x": 800, "y": 0, "cim": "Költség"}],
        "tuk": [], "madzagok": list(extra_madzag)}), None)


def _json(mappa):
    return json.loads((mappa / "tablak" / "fo.json").read_text(encoding="utf-8"))


def test_madzag_ket_kartya_kozt_forras_jellel_es_cimkevel(mappa):
    _tabla(mappa)
    r = fut("--mappa", str(mappa), "madzag", "k-a", "k-b", "--cimke", "ugyanaz a téma", "--forras", "claude")
    assert r.returncode == 0, r.stderr
    (m,) = _json(mappa)["madzagok"]
    assert (m["a"], m["b"], m["cimke"], m["forras"], m["uj"]) == ({"kartya": "k-a"}, {"kartya": "k-b"}, "ugyanaz a téma", "claude", True)
    assert "id: m-" in r.stdout
    assert "{forrás: claude}" in fut("--mappa", str(mappa), "olvas").stdout     # az `olvas` kivonatában is látszik


def test_madzag_alap_forras_a_kornyezetbol_es_nem_nyul_a_tobbihez(mappa):
    _tabla(mappa, [{"id": "m-0", "a": {"kartya": "k-a"}, "b": {"kartya": "k-c"}, "cimke": "régi"}])
    elotte = _json(mappa)
    r = fut("--mappa", str(mappa), "madzag", "k-b", "k-c", env=kornyezet({"REDSTRING_FORRAS": "mini"}))
    assert r.returncode == 0, r.stderr
    utana = _json(mappa)
    assert utana["madzagok"][0] == elotte["madzagok"][0] and utana["kartyak"] == elotte["kartyak"]
    assert utana["madzagok"][1]["forras"] == "mini" and len(utana["madzagok"]) == 2


@pytest.mark.parametrize("args, uzenet", [
    (["k-a", "k-x"], "nincs ilyen kártya"),
    (["k-a", "k-a"], "ugyanaz a kártya"),
    (["k-a", "Költség"], "több kártya viseli"),                      # a cím nem egyértelmű: hiba, nem találgat
    (["k-a", "k-b"], "már van madzag"),                              # duplikátum (fordított irányban is)
])
def test_madzag_hibak_rc1_es_nem_ir(mappa, args, uzenet):
    _tabla(mappa, [{"id": "m-0", "a": {"kartya": "k-b"}, "b": {"kartya": "k-a"}, "cimke": ""}])
    elotte = (mappa / "tablak" / "fo.json").read_bytes()
    r = fut("--mappa", str(mappa), "madzag", *args)
    assert r.returncode == 1 and uzenet in r.stderr
    assert (mappa / "tablak" / "fo.json").read_bytes() == elotte


def test_madzag_nem_letezo_tablara_hiba(mappa):
    tarolo.biztosit_alap(mappa)                                       # kifejezett --mappa csak MEGLÉVŐ adatmappába ír
    r = fut("--mappa", str(mappa), "madzag", "k-a", "k-b", "--tabla", "nincs")
    assert r.returncode == 1 and "nincs ilyen tábla" in r.stderr
