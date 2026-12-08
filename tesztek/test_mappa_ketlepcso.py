"""A mappa-csere két lépcsője: a panel „következő”-t ír, az app induláskor lépteti „aktív”-vá; a CLI és az
app is CSAK az aktívat követi; a hiányzó aktív mappa hangos hiba (sosem csendes visszaesés a ~/RedString-re);
a /Volumes ebben a kiadásban nem cél. Ideiglenes HOME — az élő adathoz nem nyúl."""
from __future__ import annotations

import json
import os

import pytest

from redstring import beallitasok, cli, szerver, tarolo


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.delenv("REDSTRING_MAPPA", raising=False)
    return h


def _mutato(h):
    return json.loads((h / "Library" / "Application Support" / "Strings" / "mappa.json").read_text(encoding="utf-8"))


def test_a_csere_csak_kovetkezo_a_cli_az_aktivat_koveti(home):
    mappa = home / "RedString"
    tarolo.biztosit_alap(mappa)
    uj = home / "Uj"
    uj.mkdir()
    beallitasok.mappa_csere(mappa, str(uj))
    assert _mutato(home) == {"kovetkezo": os.path.realpath(uj)}
    assert tarolo.alap_mappa() == home / "RedString"                 # a CLI még a mostanit használja (egyezik az app mappájával)
    assert tarolo.mutato_leptet() == os.path.realpath(uj)            # az app indulása
    assert _mutato(home) == {"aktiv": os.path.realpath(uj)}
    assert tarolo.alap_mappa() == uj.resolve()


def test_nem_leptet_nemletezo_vagy_nem_irhato_mappara(home):
    tarolo.mutato_ir(home / "nincs")
    assert tarolo.mutato_leptet() is None and _mutato(home) == {"kovetkezo": str(home / "nincs")}
    assert tarolo.alap_mappa() == home / "RedString"
    ro = home / "ro"
    ro.mkdir()
    ro.chmod(0o500)
    try:
        tarolo.mutato_ir(ro)
        assert tarolo.mutato_leptet() is None                         # nem írható → marad az eddigi
    finally:
        ro.chmod(0o700)


def test_hianyzo_aktiv_mappa_hangos_hiba_cli_es_szerver(home, capsys):
    tarolo.mutato_ir(home / "Kulso")
    (home / "Kulso").mkdir()
    tarolo.mutato_leptet()
    (home / "Kulso").rmdir()                                          # „kihúzott meghajtó”
    with pytest.raises(tarolo.MappaHiba):
        tarolo.alap_mappa()
    assert cli.main(["tablak"]) != 0
    hiba = capsys.readouterr().err
    assert str(home / "Kulso") in hiba and "mappa-alap" in hiba
    assert not (home / "RedString").exists()                          # sehova nem írt csendben
    assert szerver.main(["--port", "0"]) == 1
    assert str(home / "Kulso") in capsys.readouterr().err
    assert cli.main(["mappa-alap"]) == 0                              # a kivezető út: csak a mutatót törli
    assert not (home / "Library" / "Application Support" / "Strings" / "mappa.json").exists()
    assert tarolo.alap_mappa() == home / "RedString"


def test_vissza_az_alaphoz_is_ketlepcsos_es_nem_torol_adatot(home):
    uj = home / "Uj"
    uj.mkdir()
    (uj / "adat.txt").write_text("x", encoding="utf-8")
    tarolo.mutato_ir(uj)
    tarolo.mutato_leptet()
    beallitasok.mappa_alapra()
    assert tarolo.alap_mappa() == uj.resolve()                        # az app újraindításáig minden a mostanit használja
    tarolo.mutato_leptet()
    assert tarolo.alap_mappa() == home / "RedString" and not (home / "Library" / "Application Support" / "Strings" / "mappa.json").exists()
    assert (uj / "adat.txt").read_text(encoding="utf-8") == "x"       # adat nem törlődött


def test_volumes_nem_cel_es_az_oserror_erthetoen_bukik(home, monkeypatch):
    mappa = home / "RedString"
    tarolo.biztosit_alap(mappa)
    uj = home / "Uj"
    uj.mkdir()
    valodi = os.path.realpath
    monkeypatch.setattr(os.path, "realpath", lambda p, **k: "/Volumes/Kulso/Uj" if str(p) == str(uj) else valodi(p, **k))
    with pytest.raises(beallitasok.BeallitasHiba, match="külső meghajtó"):
        beallitasok.cel_ellenoriz(str(uj), mappa)
    monkeypatch.undo()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(beallitasok, "masol", lambda *a: (_ for _ in ()).throw(OSError(45, "Operation not supported")))
    with pytest.raises(beallitasok.BeallitasHiba, match="nem sikerült") as e:
        beallitasok.mappa_csere(mappa, str(uj))
    assert e.value.kod == 500 and tarolo.mutato_kovetkezo() is None   # nem íródott mutató
