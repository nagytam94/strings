"""Mappa- és beállítás-védelem: a nullabájtos beállításfájl sérült, a beágyazott szimlink hangos hiba, a `--mappa` az író alparancsokon nem hoz létre új adatfát és nem lehet rejtett mappa."""
from __future__ import annotations

import os

import pytest

from redstring import beallitasok, kutatas, tarolo


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.delenv("REDSTRING_MAPPA", raising=False)
    return h


# ------------------------------------------------------------------ nullabájtos / csak szóköz beállításfájl = sérült

@pytest.mark.parametrize("tartalom", (b"", b"   ", b"\n\n", b"\t \n"))
def test_ures_beallitasfajl_serult_a_kutatas_ki(tmp_path, tartalom):
    (tmp_path / beallitasok.FAJL).write_bytes(tartalom)
    be, hiba = beallitasok.betolt(tmp_path)
    assert be["kutatas"] is False and hiba and "sérült" in hiba
    assert beallitasok.kutatas_ki(tmp_path) is True


def test_hianyzo_beallitasfajl_nem_hiba_pozitiv_kontroll(tmp_path):
    be, hiba = beallitasok.betolt(tmp_path)
    assert be["kutatas"] is True and hiba is None


# ------------------------------------------------------------------ beágyazott szimlink a saját alfákban

def _adat_mentesekkel(tmp_path):
    mappa, kinn = tmp_path / "adat", tmp_path / "kinn"
    kinn.mkdir()
    tarolo.ir(mappa, "fo", tarolo.ures_tabla(), None)
    (mappa / "mentesek" / "fo").mkdir(parents=True, exist_ok=True)
    return mappa, kinn


def test_aktivalas_elutasitja_a_mentesek_tablankenti_szimlinkjet(home, tmp_path):
    mappa, kinn = _adat_mentesekkel(tmp_path)
    (mappa / "mentesek" / "fo").rmdir()
    (mappa / "mentesek" / "fo").symlink_to(kinn, target_is_directory=True)
    with pytest.raises(tarolo.MappaHiba):
        tarolo.mutato_ir(mappa)                                          # a mutató írása is ugyanazt a közös ellenőrzést kapja
    tarolo._mutato_ir({"kovetkezo": str(mappa)})                         # kézzel írt mutató: az aktiválás is elutasít
    with pytest.raises(tarolo.MappaHiba) as e:
        tarolo.mutato_leptet()
    assert "mentesek/fo" in str(e.value) and "szimlink" in str(e.value)
    assert tarolo.mutato_olvas() is None


def test_aktivalas_melyen_is_talal_es_a_tiszta_fa_atmegy(home, tmp_path):
    mappa, kinn = _adat_mentesekkel(tmp_path)
    tarolo.mutato_ir(mappa)
    assert tarolo.mutato_leptet() == str(mappa)                          # pozitív kontroll: tiszta fa lép
    tarolo.mutato_visszaallit()
    (mappa / "csatolmanyok" / "fo" / "mely").mkdir(parents=True)
    (mappa / "csatolmanyok" / "fo" / "mely" / "x").symlink_to(kinn, target_is_directory=True)
    with pytest.raises(tarolo.MappaHiba):
        tarolo.mutato_ir(mappa)
    tarolo._mutato_ir({"kovetkezo": str(mappa)})
    with pytest.raises(tarolo.MappaHiba):
        tarolo.mutato_leptet()


def test_iras_es_ritkitas_elott_a_mentesek_szimlinkje_hiba(tmp_path):
    mappa, kinn = _adat_mentesekkel(tmp_path)
    (mappa / "mentesek" / "fo").rmdir()
    (mappa / "mentesek" / "fo").symlink_to(kinn, target_is_directory=True)
    (kinn / "20200101T000000Z-0123456789abcdef.json").write_text("{}")
    _, ver = tarolo.olvas(mappa, "fo")
    t = tarolo.ures_tabla("Más")
    with pytest.raises(tarolo.AlkonyvtarHiba):
        tarolo.ir(mappa, "fo", t, ver, mentes_elotte=True)               # a mentés a célon kívülre menne
    with pytest.raises(tarolo.AlkonyvtarHiba):
        tarolo._ritkit(mappa / "mentesek" / "fo", 2_000_000_000)         # a ritkítás sem töröl kívül
    assert sorted(p.name for p in kinn.iterdir()) == ["20200101T000000Z-0123456789abcdef.json"]
    assert tarolo.olvas(mappa, "fo")[1] == ver                           # a tábla sem íródott át
    with pytest.raises(tarolo.AlkonyvtarHiba):
        tarolo.mentesek(mappa, "fo")


def test_pozitiv_kontroll_valodi_mentesmappaval_ir(tmp_path):
    mappa, _ = _adat_mentesekkel(tmp_path)
    _, ver = tarolo.olvas(mappa, "fo")
    tarolo.ir(mappa, "fo", tarolo.ures_tabla("Más"), ver, mentes_elotte=True)
    assert len(list((mappa / "mentesek" / "fo").iterdir())) == 1


def test_kutatas_tablamappa_szimlinkje_hiba(tmp_path):
    mappa, kinn = tmp_path / "adat", tmp_path / "kinn"
    (mappa / "kutatas").mkdir(parents=True)
    kinn.mkdir()
    (mappa / "kutatas" / "fo").symlink_to(kinn, target_is_directory=True)
    with pytest.raises(tarolo.AlkonyvtarHiba):
        kutatas._tabla_mappa(mappa, "fo")
    (mappa / "kutatas" / "fo").unlink()
    assert kutatas._tabla_mappa(mappa, "fo") == mappa / "kutatas" / "fo"  # pozitív kontroll


# ------------------------------------------------------------------ `--mappa` az író alparancsokon (nincs új adatfa, nincs rejtett mappa)

from tesztek.test_cli import fut, kornyezet

IRO_PARANCSOK = (
    ["kartya", "KANARI", "--pont", "@~/priv/creds"],
    ["uj-tabla", "KANARI"],
    ["felvesz", "--szoveg", "KANARI"],
    ["madzag", "a", "b"],
    ["csatol", "a", "https://example.com"],
)


def _nincs_nyom(gyoker):
    return [p for p in gyoker.rglob("*") if p.name in ("tablak", "fo.md", "fo.json", "mentesek", "rules", "ujmappa")]


@pytest.mark.parametrize("parancs", IRO_PARANCSOK, ids=lambda p: p[0])
@pytest.mark.parametrize("alak", ("globalis", "alparancs"))
def test_iro_alparancs_rejtett_mappaba_nem_ir(tmp_path, parancs, alak):
    h = tmp_path / "home"
    (h / ".claude").mkdir(parents=True)
    cel = h / ".claude" / "rules"
    argv = (["--mappa", str(cel), *parancs] if alak == "globalis" else [*parancs, "--mappa", str(cel)])
    r = fut(*argv, env=kornyezet({"HOME": str(h)}))
    assert r.returncode == 1 and "rejtett" in r.stderr, r.stderr
    assert not cel.exists() and _nincs_nyom(h) == []


def test_relativ_claude_rules_a_munkamappabol_sem_ir(tmp_path):
    cwd = tmp_path / "proj"
    cwd.mkdir()
    r = fut("kartya", "KANARI", "--mappa", ".claude/rules", cwd=cwd)
    assert r.returncode == 1 and "rejtett" in r.stderr
    assert list(cwd.iterdir()) == []


def test_rejtett_mappa_minden_alparancson_elutasitva_es_a_szimlinkes_tilalom(tmp_path):
    h = tmp_path / "home"
    rejtett = h / ".claude" / "rules"
    rejtett.mkdir(parents=True)
    for alparancs in (["olvas"], ["tablak"], ["mentesek"], ["export"], ["mappa"], ["kutatasok"], ["jeloltek"]):
        r = fut("--mappa", str(rejtett), *alparancs, env=kornyezet({"HOME": str(h)}))
        assert r.returncode == 1 and "rejtett" in r.stderr, alparancs
    (tmp_path / "ártatlan").symlink_to(rejtett, target_is_directory=True)      # szimlinken át sem
    r = fut("kartya", "X", "--mappa", str(tmp_path / "ártatlan"), env=kornyezet({"HOME": str(h)}))
    assert r.returncode == 1 and "rejtett" in r.stderr
    assert list(rejtett.iterdir()) == []


def test_iro_alparancs_nem_letezo_nem_rejtett_mappaba_sem_ir(tmp_path):
    uj = tmp_path / "ujmappa"
    for parancs in IRO_PARANCSOK:
        r = fut("--mappa", str(uj), *parancs)
        assert r.returncode == 1 and "nem létező / érvénytelen" in r.stderr and "semmit nem írtam" in r.stderr, parancs
    assert not uj.exists()


@pytest.mark.parametrize("elokeszit", ("ures_tablak", "serult_json", "tablak_szimlink", "tablak_fajl"))
def test_nem_ervenyes_adatmappa_elutasitva(tmp_path, elokeszit):
    m = tmp_path / "m"
    m.mkdir()
    if elokeszit == "ures_tablak":
        (m / "tablak").mkdir()
    elif elokeszit == "serult_json":
        (m / "tablak").mkdir()
        (m / "tablak" / "fo.json").write_text("{nem json")
    elif elokeszit == "tablak_szimlink":
        valodi = tmp_path / "valodi"
        tarolo.ir(valodi, "fo", tarolo.ures_tabla(), None)
        (m / "tablak").symlink_to(valodi / "tablak", target_is_directory=True)
    else:
        (m / "tablak").write_text("x")
    elotte = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*"))
    r = fut("kartya", "X", "--mappa", str(m))
    assert r.returncode == 1 and "semmit nem írtam" in r.stderr
    assert sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*")) == elotte      # egyetlen új fájl / mappa sem


def test_meglevo_adatmappaba_iras_megy_pozitiv_kontroll_es_az_olvaso_nincs_tiltva(tmp_path):
    m = tmp_path / "adat"
    tarolo.biztosit_alap(m)
    assert fut("--mappa", str(m), "kartya", "Egy").returncode == 0
    assert fut("kartya", "Kettő", "--mappa", str(m)).returncode == 0
    assert "### Kettő" in fut("olvas", "--mappa", str(m)).stdout
    assert fut("--mappa", str(m), "uj-tabla", "Másik").returncode == 0


def test_aktiv_mappa_es_env_valtozatlan_uj_adatmappat_az_env_hoz_letre(tmp_path):
    uj = tmp_path / "env-adat"
    r = fut("kartya", "Env", env=kornyezet({"REDSTRING_MAPPA": str(uj), "HOME": str(tmp_path / "h")}))
    assert r.returncode == 0, r.stderr
    assert (uj / "tablak" / "fo.json").is_file()
