"""`redstring uj-tabla` — üres tábla az app útján; csak hozzáad."""
from __future__ import annotations

from redstring import tarolo
from tesztek.test_cli import fut


def test_uj_tabla_letrejon_listaban_latszik_es_kartya_irhato_ra(tmp_path):
    m = str(tmp_path / "adat")
    tarolo.biztosit_alap(tmp_path / "adat")                                   # kifejezett --mappa csak MEGLÉVŐ adatmappába ír
    r = fut("--mappa", m, "uj-tabla", "Nyári Terv", "--forras", "claude")
    assert r.returncode == 0 and "tábla: nyari-terv" in r.stdout, r.stderr
    assert "nyari-terv\tNyári Terv\t0 kártya" in fut("--mappa", m, "tablak").stdout
    assert (tmp_path / "adat" / "tablak" / "nyari-terv.md").is_file()          # a tükör is megvan, mint az app útján
    assert fut("--mappa", m, "kartya", "Első", "--tabla", "nyari-terv").returncode == 0
    assert "### Első" in fut("--mappa", m, "olvas", "--tabla", "nyari-terv").stdout


def test_uj_tabla_letezot_nem_ir_felul(tmp_path):
    m = tmp_path / "adat"
    tarolo.biztosit_alap(m)                                         # kifejezett --mappa csak MEGLÉVŐ adatmappába ír
    assert fut("--mappa", str(m), "uj-tabla", "Egy", "--nev", "egy").returncode == 0
    fut("--mappa", str(m), "kartya", "Megmarad", "--tabla", "egy")
    elotte = (m / "tablak" / "egy.json").read_bytes()
    r = fut("--mappa", str(m), "uj-tabla", "Más cím", "--nev", "egy")
    assert r.returncode == 1 and "már van" in r.stderr
    assert (m / "tablak" / "egy.json").read_bytes() == elotte


def test_uj_tabla_ervenytelen_nev_hiba_es_nem_ir(tmp_path):
    m = tmp_path / "adat"
    tarolo.biztosit_alap(m)                                         # kifejezett --mappa csak MEGLÉVŐ adatmappába ír
    for args in (["😀"], ["Cím", "--nev", "Rossz Név"], ["Cím", "--nev", "../fo"]):
        r = fut("--mappa", str(m), "uj-tabla", *args)
        assert r.returncode == 1 and "érvénytelen táblanév" in r.stderr, args
    assert [t["nev"] for t in tarolo.lista(m)] == ["fo"]            # csak a kiinduló tábla
