"""A JSON Canvas export tesztjei — egy külső Canvas-ellenőrző (REDSTRING_VAZLAT_PY, ha megvan) elfogadja a kimenetet."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

from redstring import export, tarolo

# Opcionális külső fogyasztó (egy Canvas-olvasó `vazlat.py`): az útját a REDSTRING_VAZLAT_PY adja; ha nincs, a teszt kimarad.
VAZLAT = Path(os.environ.get("REDSTRING_VAZLAT_PY") or "/nincs/beallitva/vazlat.py")


@pytest.fixture(scope="module")
def canvas_ellenorzo():
    """A külső Canvas-ellenőrző (csak olvasás: bájtkód sem íródik a mappájába)."""
    if not VAZLAT.exists():
        pytest.skip("a külső Canvas-ellenőrző nincs beállítva (REDSTRING_VAZLAT_PY)")
    regi = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec = importlib.util.spec_from_file_location("canvas_ellenorzo_teszt", VAZLAT)
        modul = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modul)
    finally:
        sys.dont_write_bytecode = regi
    return modul


def tabla() -> dict:
    return tarolo.ervenyesit({
        "formatum": "redstring/1", "cim": "Export",
        "jelolesek": [{"id": "kutatas", "nev": "Kutatást igényel"}, {"id": "fontos", "nev": "Fontos"}],
        "kartyak": [
            {"id": "k-a", "x": 0, "y": 0, "szel": 300, "cim": "Rádió-kampány", "jelolesek": ["kutatas"],
             "pontok": [{"id": "p-1", "szoveg": "őszi akció"},
                        {"id": "p-2", "szoveg": "szpot", "szint": 1, "jelolesek": ["kutatas", "fontos"]},
                        {"id": "p-3", "szoveg": "sor1\nsor2", "szint": 2}],
             "linkek": [{"id": "l-1", "url": "https://youtu.be/dQw4w9WgXcQ", "tipus": "youtube", "cim": "Videó [címe]"},
                        {"id": "l-2", "url": "https://example.com/a_(b)", "tipus": "web"},
                        {"id": "l-3", "url": "/Users/valaki/Doc uments", "tipus": "mappa"}]},
            {"id": "k-b", "x": 600, "y": 10.4, "szel": 260, "cim": "", "pontok": []},
            {"id": "k-c", "x": 0, "y": 500, "cim": "Alul"},
            {"id": "k-d", "x": -700, "y": 5, "cim": "Balra"},
            {"id": "k-e", "x": 5, "y": -600, "cim": "Fent"},
        ],
        "tuk": [{"id": "t-1", "x": 1000, "y": 200, "cimke": "HATÁRIDŐ"}, {"id": "t-2", "x": 0, "y": 0}],
        "madzagok": [
            {"id": "m-1", "a": {"kartya": "k-a", "pont": "p-1"}, "b": {"kartya": "k-b"}, "cimke": "drága"},
            {"id": "m-2", "a": {"kartya": "k-a"}, "b": {"tu": "t-1"}},
            {"id": "m-3", "a": {"kartya": "k-a", "pont": "p-2"}, "b": {"kartya": "k-c"}, "fajta": "ag"},
            {"id": "m-4", "a": {"kartya": "k-a"}, "b": {"kartya": "k-d"}},
            {"id": "m-5", "a": {"kartya": "k-a"}, "b": {"kartya": "k-e"}},
        ],
    })


def csomopont(c, azon):
    return next(n for n in c["nodes"] if n["id"] == azon)


def el(c, azon):
    return next(e for e in c["edges"] if e["id"] == azon)


def test_kartya_csomopont():
    c, kihagyott = export.canvas(tabla())
    assert kihagyott == []
    a = csomopont(c, "k-a")
    assert (a["type"], a["x"], a["y"], a["width"]) == ("text", 0, 0, 300)
    assert a["height"] == max(60, 44 + 22 * (3 + 3)) == 176
    assert a["text"].split("\n") == [
        "Rádió-kampány",
        "- őszi akció",
        "  - szpot [Kutatást igényel] [Fontos]",
        "    - sor1 sor2",
        "[Videó (címe)](https://youtu.be/dQw4w9WgXcQ)",
        "[https://example.com/a_(b)](https://example.com/a_%28b%29)",
        "[/Users/valaki/Doc uments](/Users/valaki/Doc%20uments)",
    ]
    b = csomopont(c, "k-b")
    assert (b["x"], b["y"], b["width"], b["height"], b["text"]) == (600, 10, 260, 60, "(névtelen kártya)")
    assert csomopont(c, "k-c")["height"] == 60 and csomopont(c, "k-c")["text"] == "Alul"


def test_tu_csomopont_a_doboz_kozepe():
    c, _ = export.canvas(tabla())
    t = csomopont(c, "t-1")
    assert (t["type"], t["text"], t["width"], t["height"], t["color"]) == ("text", "📌 HATÁRIDŐ", 160, 60, "1")
    assert (t["x"], t["y"]) == (1000 - 80, 200 - 30)
    assert csomopont(c, "t-2")["text"].startswith("📌")


def test_elek_fajtai_cimkei_es_oldalai():
    c, _ = export.canvas(tabla())
    m1 = el(c, "m-1")
    # a pont-végpont a kártyájára esik vissza; k-a középpontja (150, 88), k-b: (730, 40) → |dx| ≥ |dy| → jobb→bal
    assert (m1["fromNode"], m1["toNode"], m1["fromSide"], m1["toSide"]) == ("k-a", "k-b", "right", "left")
    assert (m1["label"], m1["toEnd"], m1["color"]) == ("drága", "none", "1")
    m2 = el(c, "m-2")
    assert (m2["toNode"], m2["fromSide"], m2["toSide"]) == ("t-1", "right", "left") and "label" not in m2
    m3 = el(c, "m-3")                                             # ág: nyíl, nincs szín; k-c középpontja (130, 530) → lefelé
    assert (m3["fromNode"], m3["toNode"], m3["fromSide"], m3["toSide"], m3["toEnd"]) == ("k-a", "k-c", "bottom", "top", "arrow")
    assert "color" not in m3 and "label" not in m3
    m4 = el(c, "m-4")                                             # balra
    assert (m4["fromSide"], m4["toSide"]) == ("left", "right")
    m5 = el(c, "m-5")                                             # felfelé
    assert (m5["fromSide"], m5["toSide"]) == ("top", "bottom")


def test_oldal_egyenlo_tavolsagnal_vizszintes():
    t = tarolo.ures_tabla()
    t["kartyak"] = [{"id": "a", "x": 0, "y": 0, "szel": 200}, {"id": "b", "x": 100, "y": 70, "szel": 200}]
    # középpontok: a (100, 30), b (200, 100): dx = 100, dy = 70 → vízszintes; majd dx = dy esetén is
    t["madzagok"] = [{"id": "m", "a": {"kartya": "a"}, "b": {"kartya": "b"}}]
    assert el(export.canvas(tabla=t)[0], "m")["fromSide"] == "right"
    t["kartyak"][1].update(x=70, y=100)                           # dx = 70 - ... : b középpontja (170, 130) → dx 70, dy 100
    assert el(export.canvas(t)[0], "m")["fromSide"] == "bottom"
    t["kartyak"][1].update(x=100, y=100)                          # b: (200, 130): dx 100 = dy 100 → |dx| ≥ |dy| → vízszintes
    assert el(export.canvas(t)[0], "m")["fromSide"] == "right"


def test_onhurok_kimarad_es_jelentve_van():
    t = tabla()
    t["madzagok"] += [
        {"id": "m-ho", "a": {"kartya": "k-a"}, "b": {"kartya": "k-a", "pont": "p-1"}, "cimke": "", "fajta": "madzag"},
        {"id": "m-pp", "a": {"kartya": "k-a", "pont": "p-1"}, "b": {"kartya": "k-a", "pont": "p-2"}, "cimke": "", "fajta": "madzag"},
    ]
    c, kihagyott = export.canvas(tarolo.ervenyesit(t))
    assert {e["id"] for e in c["edges"]} == {"m-1", "m-2", "m-3", "m-4", "m-5"}
    assert len(kihagyott) == 2
    assert "m-ho" in kihagyott[0] and "m-pp" in kihagyott[1] and "Rádió-kampány" in kihagyott[0]


def test_ures_tabla():
    assert export.canvas(tarolo.ures_tabla()) == ({"nodes": [], "edges": []}, [])


def test_kulso_ellenorzo_elfogadja(canvas_ellenorzo):
    c, _ = export.canvas(tabla())
    tiszta = canvas_ellenorzo.ervenyesit(c)
    assert len(tiszta["nodes"]) == 7 and len(tiszta["edges"]) == 5
    # önhurkos éllel együtt is elfogadja (az az él kimarad, nem kerül a fájlba)
    t = tabla()
    t["madzagok"].append({"id": "m-ho", "a": {"kartya": "k-a"}, "b": {"kartya": "k-a", "pont": "p-1"}, "cimke": "", "fajta": "madzag"})
    c2, kih = export.canvas(tarolo.ervenyesit(t))
    assert len(kih) == 1 and canvas_ellenorzo.ervenyesit(c2)
    assert canvas_ellenorzo.ervenyesit(export.canvas(tarolo.ures_tabla())[0]) == {"nodes": [], "edges": []}


def test_a_kulso_ellenorzo_elutasitja_az_onhurkot_ezert_kell_a_kihagyas(canvas_ellenorzo):
    """Pozitív kontroll: ha az önhurkot NEM hagynánk ki, a külső ellenőrző elutasítaná."""
    c, _ = export.canvas(tabla())
    c["edges"].append({"id": "x", "fromNode": "k-a", "toNode": "k-a"})
    with pytest.raises(canvas_ellenorzo.VazlatHiba):
        canvas_ellenorzo.ervenyesit(c)


def test_kiir_fajl_atomi_es_ujraolvashato(tmp_path, canvas_ellenorzo):
    cel = tmp_path / "ki" / "fo.canvas"
    with pytest.raises(OSError):
        export.kiir(cel, tabla())                                  # a szülőmappa nincs meg: hiba, nem hallgat
    cel.parent.mkdir()
    kihagyott = export.kiir(cel, tabla())
    assert kihagyott == []
    adat = json.loads(cel.read_text(encoding="utf-8"))
    assert canvas_ellenorzo.ervenyesit(adat)
    assert cel.read_text(encoding="utf-8").startswith('{\n\t"nodes"')          # tabulátoros, mint az Obsidiané
    assert [p.name for p in cel.parent.iterdir()] == ["fo.canvas"]               # nincs ideiglenes fájl
    export.kiir(cel, tarolo.ures_tabla())                                       # felülírás
    assert json.loads(cel.read_text(encoding="utf-8")) == {"nodes": [], "edges": []}


def test_alap_ut(tmp_path):
    ut = export.alap_ut(tmp_path / "adat", "masodik")
    assert ut == tmp_path / "adat" / "export" / "masodik.canvas"
    assert (ut.parent.stat().st_mode & 0o777) == 0o700
