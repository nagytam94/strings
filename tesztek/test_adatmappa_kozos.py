"""Az adatmappa EGYETLEN közös ellenőrzője (`tarolo.adatmappa_ellenoriz`) minden mappa-forrásra; a Markdown-tükör foglalt
nevei és az idegen fájl felülírásának tilalma; a kutatás napi számlálója sikertelen felvételnél nem nő.

Minden vizsgálat pozitív kontrollal: a tiszta / szabályos eset átmegy (különben a mérő vak lenne)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from redstring import beallitasok, kutatas, szerver, tarolo
from tesztek.test_cli import fut, kornyezet
from tesztek.test_kutatas import alap_tabla

IRO = (
    ["kartya", "KANARI", "--pont", "@~/priv/creds"],
    ["uj-tabla", "KANARI"],
    ["felvesz", "--szoveg", "KANARI"],
    ["madzag", "a", "b"],
    ["csatol", "a", "https://example.com"],
)
MINDEN_PARANCS = IRO + (["olvas"], ["tablak"], ["mentesek"], ["kutatasok"], ["jeloltek"], ["mappa"])


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.delenv("REDSTRING_MAPPA", raising=False)
    return h


def _fa(gyoker: Path) -> list:
    """A fa fájllistája; az értelmező saját gyorsítótára (macOS: `~/Library/Caches/com.apple.python`) nem számít."""
    return sorted(str(p.relative_to(gyoker)) for p in gyoker.rglob("*") if str(p.relative_to(gyoker)) != "Library" and "Library/Caches" not in str(p.relative_to(gyoker)))


# ------------------------------------------------------------------ (A) a közös ellenőrző maga

def test_kozos_rejtett_komponens_megadott_es_feloldott_uton(tmp_path):
    rejtett = tmp_path / ".claude" / "rules"
    rejtett.mkdir(parents=True)
    with pytest.raises(tarolo.RejtettMappaHiba):
        tarolo.adatmappa_ellenoriz(rejtett)
    (tmp_path / "ártatlan").symlink_to(rejtett, target_is_directory=True)
    with pytest.raises(tarolo.RejtettMappaHiba):                         # a szimlinken át (realpath) sem
        tarolo.adatmappa_ellenoriz(tmp_path / "ártatlan")
    jo = tmp_path / "jo"
    jo.mkdir()
    assert tarolo.adatmappa_ellenoriz(jo) == jo.resolve()                 # pozitív kontroll (a FELOLDOTT utat adja vissza)
    (tmp_path / "jo-link").symlink_to(jo, target_is_directory=True)
    assert tarolo.adatmappa_ellenoriz(tmp_path / "jo-link") == jo.resolve()   # maga az adatmappa lehet szimlink (a visszaadott út a feloldott)


@pytest.mark.parametrize("mit", ("mappa_link", "fajl_link", "logo_link"))
def test_kozos_barmely_melysegu_szimlink_hiba(tmp_path, mit):
    m, kinn = tmp_path / "adat", tmp_path / "kinn"
    (m / "mentesek" / "fo" / "mely").mkdir(parents=True)
    kinn.mkdir()
    (kinn / "f").write_text("x")
    cel = m / "mentesek" / "fo" / "mely" / "x"
    {"mappa_link": lambda: cel.symlink_to(kinn, target_is_directory=True),
     "fajl_link": lambda: cel.symlink_to(kinn / "f"),
     "logo_link": lambda: cel.symlink_to(tmp_path / "nincs-ilyen")}[mit]()          # lógó szimlink is hiba
    with pytest.raises(tarolo.AlkonyvtarHiba):
        tarolo.adatmappa_ellenoriz(m)
    cel.unlink()
    assert tarolo.adatmappa_ellenoriz(m) == m                             # pozitív kontroll


def test_alap_mappa_mindharom_forrasa_a_kozos_szabalyt_kapja(home, tmp_path, monkeypatch):
    rejtett = home / ".claude" / "rules"
    rejtett.mkdir(parents=True)
    # 1. env
    monkeypatch.setenv("REDSTRING_MAPPA", str(rejtett))
    with pytest.raises(tarolo.RejtettMappaHiba):
        tarolo.alap_mappa()
    monkeypatch.setenv("REDSTRING_MAPPA", str(tmp_path / "env-jo"))
    assert tarolo.alap_mappa() == tmp_path / "env-jo"                      # pozitív kontroll
    monkeypatch.delenv("REDSTRING_MAPPA")
    # 2. mutató `aktiv` (kézzel / régi program írta)
    tarolo._mutato_ir({"aktiv": str(rejtett)})
    with pytest.raises(tarolo.RejtettMappaHiba):
        tarolo.alap_mappa()
    jo = home / "Adat"
    jo.mkdir()
    tarolo._mutato_ir({"aktiv": str(jo)})
    assert tarolo.alap_mappa() == jo
    tarolo._mutato_ir({})
    # 3. ~/RedString mint szimlink rejtett helyre
    (home / "RedString").symlink_to(rejtett, target_is_directory=True)
    with pytest.raises(tarolo.RejtettMappaHiba):
        tarolo.alap_mappa()
    (home / "RedString").unlink()
    assert tarolo.alap_mappa() == home / "RedString"                       # pozitív kontroll


def test_alapmappa_szimlinkes_alfaval_hiba(home):
    (home / "RedString" / "mentesek" / "fo").mkdir(parents=True)
    kinn = home / "kinn"
    kinn.mkdir()
    (home / "RedString" / "mentesek" / "fo" / "x").symlink_to(kinn / "nincs")      # lógó, mély
    with pytest.raises(tarolo.AlkonyvtarHiba):
        tarolo.alap_mappa()


def test_mutato_ir_a_kozos_szabalyt_kapja(home):
    rejtett = home / ".claude" / "rules"
    rejtett.mkdir(parents=True)
    with pytest.raises(tarolo.RejtettMappaHiba):
        tarolo.mutato_ir(rejtett)
    assert tarolo.mutato_kovetkezo() is None
    jo = home / "Adat"
    jo.mkdir()
    tarolo.mutato_ir(jo)                                                   # pozitív kontroll
    assert tarolo.mutato_kovetkezo() == str(jo)


def test_mutato_leptet_rejtett_kovetkezot_nem_aktival(home):
    rejtett = home / ".claude" / "rules"
    rejtett.mkdir(parents=True)
    tarolo._mutato_ir({"kovetkezo": str(rejtett)})
    with pytest.raises(tarolo.RejtettMappaHiba):
        tarolo.mutato_leptet()
    assert tarolo.mutato_olvas() is None


@pytest.mark.parametrize("hogyan", ("visszaallit", "alapra", "leptet_alap"))
def test_visszavaltas_az_alapra_a_teljes_ellenorzest_futtatja(home, hogyan):
    """A hibás (mély / lógó szimlinkes) alapmappára a visszaváltás sem megy át; a mutató nem változik."""
    jo = home / "Adat"
    jo.mkdir()
    (home / "RedString" / "mentesek" / "fo").mkdir(parents=True)
    (home / "RedString" / "mentesek" / "fo" / "x").symlink_to(home / "nincs-ilyen")     # lógó, a második szinten
    tarolo._mutato_ir({"aktiv": str(jo), "kovetkezo": tarolo.KOVETKEZO_ALAP})
    muvelet = {"visszaallit": tarolo.mutato_visszaallit, "alapra": tarolo.mutato_alapra, "leptet_alap": tarolo.mutato_leptet}[hogyan]
    with pytest.raises(tarolo.AlkonyvtarHiba):
        muvelet()
    assert tarolo.mutato_olvas() == str(jo)                                # a választás érintetlen
    (home / "RedString" / "mentesek" / "fo" / "x").unlink()                # pozitív kontroll: javítva átmegy
    muvelet()
    if hogyan == "alapra":
        assert tarolo.mutato_kovetkezo() == tarolo.KOVETKEZO_ALAP and tarolo.mutato_olvas() == str(jo)    # kétlépcsős: a kérés rögzült
    else:
        assert tarolo.mutato_olvas() is None


def test_cli_mappa_alap_hibas_alapra_nem_valt(home):
    jo = home / "Adat"
    jo.mkdir()
    tarolo._mutato_ir({"aktiv": str(jo)})
    (home / "RedString" / "export").mkdir(parents=True)
    (home / "RedString" / "export" / "x").symlink_to(home / "nincs")
    r = fut("mappa-alap", env=kornyezet({"HOME": str(home)}))
    assert r.returncode == 1 and "szimlink" in r.stderr, r.stderr
    assert tarolo.mutato_olvas() == str(jo)
    (home / "RedString" / "export" / "x").unlink()
    r = fut("mappa-alap", env=kornyezet({"HOME": str(home)}))
    assert r.returncode == 0 and tarolo.mutato_olvas() is None


# ------------------------------------------------------------------ Beállítások-csere ugyanazt a szabályt kapja

def test_beallitasok_csere_rejtett_celt_elutasit_mint_a_cli(home):
    mostani = home / "RedString"
    tarolo.ir(mostani, "fo", tarolo.ures_tabla(), None)
    rejtett = home / ".claude" / "rules"
    rejtett.mkdir(parents=True)
    r = fut("olvas", "--mappa", str(rejtett), env=kornyezet({"HOME": str(home)}))
    assert r.returncode == 1 and "rejtett" in r.stderr
    with pytest.raises(beallitasok.BeallitasHiba) as e:
        beallitasok.mappa_csere(mostani, str(rejtett))
    assert "rejtett" in str(e.value)
    assert list(rejtett.iterdir()) == [] and tarolo.mutato_kovetkezo() is None
    # a szimlinken át sem
    (home / "ártatlan").symlink_to(rejtett, target_is_directory=True)
    with pytest.raises(beallitasok.BeallitasHiba):
        beallitasok.mappa_csere(mostani, str(home / "ártatlan"))
    # pozitív kontroll: szabályos cél átmegy
    jo = home / "Uj"
    jo.mkdir()
    assert beallitasok.mappa_csere(mostani, str(jo))["ujrainditas"] is True
    assert tarolo.mutato_kovetkezo() == str(jo)


def test_beallitasok_csere_szimlinkes_alfaju_celt_masolas_elott_elutasit(home):
    mostani = home / "RedString"
    tarolo.ir(mostani, "fo", tarolo.ures_tabla(), None)
    uj = home / "Uj"
    (uj / "export").mkdir(parents=True)
    (uj / "export" / "x").symlink_to(home / "nincs")
    with pytest.raises(beallitasok.BeallitasHiba):
        beallitasok.mappa_csere(mostani, str(uj))
    assert not (uj / "tablak").exists()                                    # semmi nem másolódott


def test_beallitasok_mappa_alapra_hibas_alapra_nem_valt(home):
    jo = home / "Adat"
    jo.mkdir()
    tarolo._mutato_ir({"aktiv": str(jo)})
    (home / "RedString" / "tablak").mkdir(parents=True)
    (home / "RedString" / "tablak" / "x.json").symlink_to(home / "nincs")
    with pytest.raises(beallitasok.BeallitasHiba):
        beallitasok.mappa_alapra()
    assert tarolo._mutato_adat() == {"aktiv": str(jo)}


# ------------------------------------------------------------------ CLI: minden forrás, minden alparancs, nincs nyom

@pytest.mark.parametrize("parancs", MINDEN_PARANCS, ids=lambda p: p[0])
@pytest.mark.parametrize("forras", ("env", "mutato", "alap_szimlink", "globalis", "alparancs"))
def test_cli_rejtett_adatmappa_minden_forrasbol_elutasitva(tmp_path, parancs, forras):
    h = tmp_path / "home"
    cel = h / ".claude" / "rules"
    cel.mkdir(parents=True)
    env = kornyezet({"HOME": str(h)})
    argv = list(parancs)
    if forras == "env":
        env["REDSTRING_MAPPA"] = str(cel)
    elif forras == "mutato":
        mut = h / "Library" / "Application Support" / "Strings"
        mut.mkdir(parents=True)
        (mut / "mappa.json").write_text('{"aktiv": "%s"}' % cel)
    elif forras == "alap_szimlink":
        (h / "RedString").symlink_to(cel, target_is_directory=True)
    elif forras == "globalis":
        argv = ["--mappa", str(cel), *parancs]
    else:
        argv = [*parancs, "--mappa", str(cel)]
    elotte = _fa(h)
    r = fut(*argv, env=env)
    assert r.returncode == 1 and ("rejtett" in r.stderr or "mappa" in r.stderr), (r.returncode, r.stderr)
    assert _fa(h) == elotte and list(cel.iterdir()) == []                   # semmi nem keletkezett


def test_cli_env_mappa_pozitiv_kontroll_ir(tmp_path):
    m = tmp_path / "adat"
    r = fut("uj-tabla", "Jó", env=kornyezet({"REDSTRING_MAPPA": str(m), "HOME": str(tmp_path / "h")}))
    assert r.returncode == 0 and (m / "tablak" / "jo.json").is_file()


@pytest.mark.parametrize("alak", ("env", "alap"))
def test_cli_szimlinkes_alfaju_mappa_minden_forrasbol_hiba(tmp_path, alak):
    h = tmp_path / "home"
    m = tmp_path / "adat" if alak == "env" else h / "RedString"
    (m / "csatolmanyok" / "fo").mkdir(parents=True)
    (m / "csatolmanyok" / "fo" / "x").symlink_to(tmp_path / "nincs")       # lógó, mély
    env = kornyezet({"HOME": str(h)} | ({"REDSTRING_MAPPA": str(m)} if alak == "env" else {}))
    r = fut("olvas", env=env)
    assert r.returncode == 1 and "szimlink" in r.stderr, r.stderr
    (m / "csatolmanyok" / "fo" / "x").unlink()
    assert fut("tablak", env=env).returncode == 0                           # pozitív kontroll


def test_szerver_mappa_kapcsolo_rejtett_utat_nem_fogad(tmp_path):
    """A `redstring-szerver --mappa` is a közös ellenőrzést kapja (külön folyamat, `--idle`: a régi kód sem akadhat el örökre)."""
    import subprocess
    rejtett = tmp_path / ".claude" / "rules"
    rejtett.mkdir(parents=True)
    r = subprocess.run([sys.executable, "-m", "redstring.szerver", "--port", "0", "--idle", "2", "--mappa", str(rejtett)],
                       capture_output=True, text=True, timeout=60, env=kornyezet({"HOME": str(tmp_path / "h")}),
                       cwd=str(Path(__file__).resolve().parent.parent))
    assert r.returncode == 1 and "rejtett" in r.stderr, (r.returncode, r.stderr)
    assert list(rejtett.iterdir()) == []


def test_kutato_munkas_inditasa_rejtett_mappara_hiba(tmp_path):
    rejtett = tmp_path / ".claude" / "rules"
    rejtett.mkdir(parents=True)
    with pytest.raises(tarolo.RejtettMappaHiba):
        kutatas.alap_munkas_indit(rejtett)
    assert list(rejtett.iterdir()) == []


# ------------------------------------------------------------------ foglalt nevek, a tükör nem ír felül idegen fájlt

FOGLALT = ("claude", "agents", "agent", "gemini", "skill", "readme")


@pytest.mark.parametrize("nev", FOGLALT)
def test_foglalt_nev_letrehozasa_hangos_hiba_nincs_fajl(tmp_path, nev):
    for alak in (nev, nev.upper(), nev.capitalize()):
        assert tarolo.nev_foglalt(alak)
    with pytest.raises(tarolo.TablaHiba) as e:
        tarolo.ir(tmp_path, nev, tarolo.ures_tabla(), None)
    assert "foglalt" in str(e.value)
    assert not (tmp_path / "tablak" / f"{nev}.json").exists() and not (tmp_path / "tablak" / f"{nev}.md").exists()


@pytest.mark.parametrize("cim", ("Claude", "claude", "AGENTS", "Agents", "Gemini", "SKILL", "ReadMe"))
def test_cli_uj_tabla_foglalt_cimmel_hiba_nincs_fajl(tmp_path, cim):
    m = tmp_path / "adat"
    r = fut("uj-tabla", cim, env=kornyezet({"REDSTRING_MAPPA": str(m), "HOME": str(tmp_path / "h")}))
    assert r.returncode == 1 and "foglalt" in r.stderr, r.stderr
    nevek = {p.name.lower() for p in m.rglob("*")} if m.exists() else set()
    assert not {f"{n}.md" for n in FOGLALT} & nevek and not {f"{n}.json" for n in FOGLALT} & nevek


def test_cli_uj_tabla_kifejezett_nevvel_is_foglalt(tmp_path):
    m = tmp_path / "adat"
    r = fut("uj-tabla", "Jegyzet", "--nev", "claude", env=kornyezet({"REDSTRING_MAPPA": str(m), "HOME": str(tmp_path / "h")}))
    assert r.returncode == 1 and "foglalt" in r.stderr
    assert not (m / "tablak" / "claude.json").exists()
    r = fut("uj-tabla", "Jegyzet", "--nev", "jegyzet", env=kornyezet({"REDSTRING_MAPPA": str(m), "HOME": str(tmp_path / "h")}))
    assert r.returncode == 0 and (m / "tablak" / "jegyzet.md").is_file()      # pozitív kontroll


def test_foglalt_nevu_letezo_tablanak_nincs_tukre(tmp_path):
    """Régi adat: a `claude.json` megvan (más verzió hozta létre) — írható marad, de a `claude.md` tükör nem készül."""
    t = tmp_path / "tablak"
    t.mkdir()
    (t / "claude.json").write_bytes(tarolo.sorosit(tarolo.ures_tabla("Régi")))
    _, ver = tarolo.olvas(tmp_path, "claude")
    r = tarolo.ir(tmp_path, "claude", tarolo.ures_tabla("Új cím"), ver)
    assert r["valtozott"] and "foglalt" in (r["tukor_hiba"] or "")
    assert not (t / "claude.md").exists() and not (t / "CLAUDE.md").exists()


@pytest.mark.parametrize("idegen", ("CLAUDE.md", "AGENTS.md", "FO.md", "Fo.md", "fo.md"))
def test_idegen_fajlt_a_tukor_nem_ir_felul(tmp_path, idegen):
    """A Mac alapkötete kis-nagybetű-érzéketlen: a `fo.md` a meglévő `FO.md` fájlt is érné. Az idegen tartalom sosem változik."""
    t = tmp_path / "tablak"
    t.mkdir()
    (t / idegen).write_text("# a felhasználó saját jegyzete\nne bántsd\n")
    r = tarolo.ir(tmp_path, "fo", tarolo.ures_tabla(), None)
    assert (t / "fo.json").is_file()                                       # a tábla maga mentve van
    assert (t / idegen).read_text() == "# a felhasználó saját jegyzete\nne bántsd\n"
    if idegen.lower() == "fo.md":
        assert r["tukor_hiba"] and "nem a Strings tükre" in r["tukor_hiba"]
    if idegen == "CLAUDE.md":
        assert r["tukor_hiba"] is None and (t / "fo.md").is_file()          # másik név: a tükör rendben megszületik


def test_idegen_claude_md_mellett_tablairas_nem_nyul_hozza(tmp_path):
    t = tmp_path / "adat" / "tablak"
    t.mkdir(parents=True)
    (t / "CLAUDE.md").write_text("saját memória\n")
    r = fut("kartya", "X", "--tabla", "fo", env=kornyezet({"REDSTRING_MAPPA": str(tmp_path / "adat"), "HOME": str(tmp_path / "h")}))
    assert r.returncode == 0, r.stderr
    assert (t / "CLAUDE.md").read_text() == "saját memória\n"
    assert not (t / "claude.md").exists() or (t / "claude.md").samefile(t / "CLAUDE.md")


def test_idegen_szimlink_es_fifo_tukor_nem_kovetett(tmp_path):
    t = tmp_path / "tablak"
    t.mkdir()
    cel = tmp_path / "kinn.txt"
    cel.write_text("kívül")
    (t / "fo.md").symlink_to(cel)
    r = tarolo.ir(tmp_path, "fo", tarolo.ures_tabla(), None)
    assert r["tukor_hiba"] and cel.read_text() == "kívül" and (t / "fo.md").is_symlink()


def test_sajat_tukor_frissul_a_regi_alakot_is_felismeri(tmp_path):
    t = tmp_path / "tablak"
    tarolo.ir(tmp_path, "fo", tarolo.ures_tabla("Első"), None)
    md = t / "fo.md"
    assert md.read_text().splitlines()[1].startswith(tarolo.TUKOR_JELZO)
    _, ver = tarolo.olvas(tmp_path, "fo")
    r = tarolo.ir(tmp_path, "fo", tarolo.ures_tabla("Második"), ver)
    assert r["tukor_hiba"] is None and md.read_text().startswith("# Második\n")        # pozitív kontroll: a saját tükör frissül
    md.write_text("# Régi\n<!-- Strings tükör — automatikusan íródik, ne szerkeszd · forrás: fo.json · változat: 0123 -->\n")
    _, ver = tarolo.olvas(tmp_path, "fo")
    r = tarolo.ir(tmp_path, "fo", tarolo.ures_tabla("Harmadik"), ver)
    assert r["tukor_hiba"] is None and md.read_text().startswith("# Harmadik\n")


def test_a_tukort_nem_olvassa_be_semmi_ami_eltorne(tmp_path):
    """Az export, a kivonat és a lista a `tablak/*.md` fájlokat NEM olvassa: idegen / hiányzó tükör nem töri el őket."""
    from redstring import export
    tarolo.ir(tmp_path, "fo", tarolo.ures_tabla(), None)
    (tmp_path / "tablak" / "fo.md").unlink()
    (tmp_path / "tablak" / "CLAUDE.md").write_text("idegen")
    assert [x["nev"] for x in tarolo.lista(tmp_path)] == ["fo"]
    tabla, _ = tarolo.olvas(tmp_path, "fo")
    export.kiir(tmp_path / "ki.canvas", tabla)
    assert (tmp_path / "ki.canvas").is_file()


# ------------------------------------------------------------------ a napi számláló csak sikeres felvételnél nő

def _kutatas_be(monkeypatch):
    monkeypatch.delenv("REDSTRING_KUTATAS", raising=False)


def test_napi_szamlalo_nem_no_sikertelen_felvetelnel(tmp_path, monkeypatch):
    _kutatas_be(monkeypatch)
    m = tmp_path / "adat"
    tarolo.ir(m, "fo", alap_tabla(), None)
    ma0 = kutatas.plafon(m)["ma"]
    kutatas.kerelem_letrehoz(m, "fo", "k-a", None)
    assert kutatas.plafon(m)["ma"] == ma0 + 1                              # pozitív kontroll: a sikeres felvétel számít
    naplo = kutatas._naplo_ut(m)
    meret = naplo.stat().st_size
    # a kérés-fájl írása elbukik (a napló már megvolt) → a naplósor visszavonódik
    eredeti = kutatas._ir_kerelem

    def hibas(*a, **k):
        raise OSError("teszt: elfogyott a hely")
    monkeypatch.setattr(kutatas, "_ir_kerelem", hibas)
    with pytest.raises(OSError):
        kutatas.kerelem_letrehoz(m, "fo", "k-b", None)
    assert naplo.stat().st_size == meret and kutatas.plafon(m)["ma"] == ma0 + 1
    monkeypatch.setattr(kutatas, "_ir_kerelem", eredeti)
    kutatas.kerelem_letrehoz(m, "fo", "k-b", None)
    assert kutatas.plafon(m)["ma"] == ma0 + 2                              # a következő sikeres felvétel újra számít


def test_napi_szamlalo_nem_no_szimlinkes_kutatasmappanal(tmp_path, monkeypatch):
    _kutatas_be(monkeypatch)
    m, kinn = tmp_path / "adat", tmp_path / "kinn"
    tarolo.ir(m, "fo", alap_tabla(), None)
    kinn.mkdir()
    (m / "kutatas").mkdir()
    (m / "kutatas" / "fo").symlink_to(kinn, target_is_directory=True)
    with pytest.raises(tarolo.AlkonyvtarHiba):
        kutatas.kerelem_letrehoz(m, "fo", "k-a", None)
    naplo = kutatas._naplo_ut(m)
    assert not naplo.exists() or naplo.stat().st_size == 0                 # a napló sem íródott
    assert list(kinn.iterdir()) == []
    (m / "kutatas" / "fo").unlink()
    kutatas.kerelem_letrehoz(m, "fo", "k-a", None)                         # pozitív kontroll
    assert kutatas.plafon(m)["ma"] == 1
