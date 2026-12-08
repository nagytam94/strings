"""A `redstring` parancs tesztjei: minden alparancs subprocess-szel, `--mappa <tmp>`-vel; kilépőkódok; a sh-burkoló;
a Python 3.9-kompatibilitás (`/usr/bin/python3`, ha van)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from redstring import tarolo

REPO = Path(__file__).resolve().parent.parent
BURKOLO = REPO / "bin" / "redstring"
PY39 = Path("/usr/bin/python3")


def kornyezet(extra=None) -> dict:
    env = dict(os.environ, PYTHONPATH=str(REPO))
    env.pop("REDSTRING_MAPPA", None)
    env.pop("REDSTRING_FORRAS", None)                      # a környezet ne befolyásolja az alap forrást
    env.update(extra or {})
    return env


def fut(*args, env=None, python=None, cwd=None):
    """A parancs `python -m redstring.cli`-vel; visszaad: CompletedProcess (szöveges kimenettel)."""
    return subprocess.run([python or sys.executable, "-m", "redstring.cli", *args], capture_output=True, text=True,
                          timeout=120, env=env or kornyezet(), cwd=str(cwd or REPO))


@pytest.fixture
def mappa(tmp_path) -> Path:
    return tmp_path / "adat"


def peldatabla() -> dict:
    return tarolo.ervenyesit({
        "formatum": "redstring/1", "cim": "Parancs-próba",
        "kartyak": [
            {"id": "k-a", "x": 0, "y": 0, "cim": "Rádió", "jelolesek": ["kutatas"],
             "pontok": [{"id": "p-1", "szoveg": "őszi akció", "jelolesek": ["kutatas"]}]},
            {"id": "k-b", "x": 400, "y": 0, "cim": "Költség"},
        ],
        "tuk": [{"id": "t-1", "x": 200, "y": 200, "cimke": "HATÁRIDŐ"}],
        "madzagok": [
            {"id": "m-1", "a": {"kartya": "k-a", "pont": "p-1"}, "b": {"kartya": "k-b"}, "cimke": "drága"},
            {"id": "m-2", "a": {"kartya": "k-a"}, "b": {"tu": "t-1"}},
        ],
    })


def elokeszit(mappa: Path, nev="fo", tabla=None) -> None:
    tarolo.ir(mappa, nev, tabla or peldatabla(), None)


# ------------------------------------------------------------------------------- súgó, használati hiba

def test_sugo_es_verzio():
    r = fut("--help")
    assert r.returncode == 0 and all(a in r.stdout for a in ("olvas", "jeloltek", "kartya", "export", "tablak", "mentesek", "szerver"))
    assert "--mappa" in r.stdout
    for alparancs in ("olvas", "jeloltek", "kartya", "export", "tablak", "mentesek", "szerver"):
        assert fut(alparancs, "--help").returncode == 0, alparancs
    v = fut("--version")
    assert v.returncode == 0 and v.stdout.strip() == f"redstring {(REPO / 'VERSION').read_text().strip()}"


@pytest.mark.parametrize("args", [[], ["nincs-ilyen"], ["kartya"], ["olvas", "--nincs"], ["export", "--ki"],
                                  ["szerver", "--port", "x"]])
def test_hasznalati_hiba_2(args, mappa):
    r = fut("--mappa", str(mappa), *args)
    assert r.returncode == 2 and r.stderr and not mappa.exists()


# ------------------------------------------------------------------------------------- olvasás

def test_olvas_nincs_tabla_1_es_nem_hoz_letre_semmit(mappa):
    r = fut("--mappa", str(mappa), "olvas")
    assert r.returncode == 1 and "nincs ilyen tábla" in r.stderr and r.stdout == ""
    assert not mappa.exists()                                    # az olvasás nem hoz létre mappát sem
    assert fut("--mappa", str(mappa), "olvas", "--tabla", "Nagy-Nev").returncode == 1


def test_olvas_kivonat_es_json(mappa):
    elokeszit(mappa)
    r = fut("--mappa", str(mappa), "olvas")
    assert r.returncode == 0 and r.stderr == ""
    assert r.stdout.startswith("# Parancs-próba\n\n## Kártyák\n\n### Rádió  [Kutatást igényel]  (k-a)\n- őszi akció  [Kutatást igényel]  (p-1)\n")
    assert "- „Rádió › őszi akció” — „Költség”  [drága]\n" in r.stdout and "- „Rádió” — tű „HATÁRIDŐ”\n" in r.stdout
    j = fut("--mappa", str(mappa), "olvas", "--json")
    assert j.returncode == 0
    assert json.loads(j.stdout) == tarolo.olvas(mappa, "fo")[0] == peldatabla()
    assert j.stdout == (mappa / "tablak" / "fo.json").read_text(encoding="utf-8")        # a nyers tábla
    utan = fut("olvas", "--mappa", str(mappa))                                           # a kapcsoló az alparancs után is jó
    assert utan.returncode == 0 and utan.stdout == r.stdout


def test_olvas_masik_tabla_es_ures_tabla(mappa):
    elokeszit(mappa, "masik", tarolo.ures_tabla("Üres"))
    r = fut("--mappa", str(mappa), "olvas", "--tabla", "masik")
    assert r.returncode == 0 and r.stdout == "# Üres\n"
    assert fut("--mappa", str(mappa), "olvas", "--tabla", "fo").returncode == 1


def test_olvas_hibas_fajl_1(mappa):
    (mappa / "tablak").mkdir(parents=True)
    (mappa / "tablak" / "fo.json").write_text("{nem json")
    r = fut("--mappa", str(mappa), "olvas")
    assert r.returncode == 1 and "nem érvényes JSON" in r.stderr


def test_jeloltek(mappa):
    elokeszit(mappa)
    r = fut("--mappa", str(mappa), "jeloltek")
    assert r.returncode == 0
    assert r.stdout == "- Rádió\n  ↔ tű „HATÁRIDŐ”\n- Rádió › őszi akció\n  ↔ „Költség”\n"
    j = json.loads(fut("--mappa", str(mappa), "jeloltek", "--json").stdout)
    assert [(e["hol"], e["kartya"], e["pont"], e["kapcsolatok"]) for e in j] == [
        ("Rádió", "k-a", None, ["tű „HATÁRIDŐ”"]), ("Rádió › őszi akció", "k-a", "p-1", ["„Költség”"])]
    ures = fut("--mappa", str(mappa), "jeloltek", "--jeloles", "nincs-ilyen")
    assert ures.returncode == 0 and ures.stdout == "nincs jelölt elem\n"
    assert json.loads(fut("--mappa", str(mappa), "jeloltek", "--jeloles", "nincs-ilyen", "--json").stdout) == []
    assert fut("--mappa", str(mappa / "x"), "jeloltek").returncode == 1                   # nincs tábla


# ------------------------------------------------------------------------------------ kártya

def test_kartya_az_alap_tablat_letrehozza_es_kiirja_az_id_t_es_a_valtozatot(mappa):
    tarolo.ir(mappa, "masik", tarolo.ures_tabla("Másik"), None)      # kifejezett --mappa csak MEGLÉVŐ adatmappába ír; a `fo` még nincs
    r = fut("--mappa", str(mappa), "kartya", "Új ötlet")
    assert r.returncode == 0 and r.stderr == ""
    sorok = r.stdout.splitlines()
    assert sorok[0].startswith("id: k-") and sorok[1].startswith("változat: ")
    tabla, ver = tarolo.olvas(mappa, "fo")
    assert sorok[0] == f"id: {tabla['kartyak'][0]['id']}" and sorok[1] == f"változat: {ver}"
    assert tabla["kartyak"][0]["cim"] == "Új ötlet"
    assert (tabla["kartyak"][0]["forras"], tabla["kartyak"][0]["uj"]) == ("parancs", True)      # a parancsból feltett kártya mindig `uj`


def test_kartya_forrasa_env_nelkul_parancs_env_vel_az_ugynok_kapcsolovval_a_kapcsolo(mappa):
    tarolo.biztosit_alap(mappa)                                       # kifejezett --mappa csak MEGLÉVŐ adatmappába ír
    def forras_es_uj(*extra_args, env_extra=None):
        r = fut("--mappa", str(mappa), "kartya", "k", *extra_args, env=kornyezet(env_extra))
        assert r.returncode == 0, r.stderr
        k = tarolo.olvas(mappa, "fo")[0]["kartyak"][-1]
        return k.get("forras"), k.get("uj")

    assert forras_es_uj() == ("parancs", True)                                             # sem kapcsoló, sem env
    assert forras_es_uj(env_extra={"REDSTRING_FORRAS": "alfred"}) == ("alfred", True)         # env
    assert forras_es_uj("--forras", "turing", env_extra={"REDSTRING_FORRAS": "alfred"}) == ("turing", True)   # a kapcsoló nyer
    assert forras_es_uj("--forras", "turing") == ("turing", True)
    assert forras_es_uj(env_extra={"REDSTRING_FORRAS": "  "}) == ("parancs", True)             # üres env: alap
    assert forras_es_uj(env_extra={"REDSTRING_FORRAS": "x" * 60}) == ("x" * 40, True)           # a túl hosszú env levágva (1…40)
    olvas = fut("--mappa", str(mappa), "olvas").stdout
    assert "{forrás: parancs}" in olvas and "{forrás: alfred}" in olvas and "{forrás: turing}" in olvas


def test_kartya_minden_kapcsoloval(mappa):
    elokeszit(mappa)
    r = fut("--mappa", str(mappa), "kartya", "Ügynök-kártya", "--pont", "egy", "--pont", "kettő",
            "--link", "https://youtu.be/dQw4w9WgXcQ", "--link", "/Users/valaki/Desktop",
            "--jeloles", "kutatas", "--forras", "ugynok", "--tabla", "fo")
    assert r.returncode == 0, r.stderr
    tabla, _ = tarolo.olvas(mappa, "fo")
    k = tabla["kartyak"][-1]
    assert (k["cim"], k["forras"], k["uj"], k["jelolesek"]) == ("Ügynök-kártya", "ugynok", True, ["kutatas"])
    assert [p["szoveg"] for p in k["pontok"]] == ["egy", "kettő"] and [lk["tipus"] for lk in k["linkek"]] == ["youtube", "mappa"]
    olvas = fut("--mappa", str(mappa), "olvas").stdout
    assert "### Ügynök-kártya  [Kutatást igényel]  {forrás: ugynok}  (k-" in olvas
    assert "- link [youtube]: https://youtu.be/dQw4w9WgXcQ\n- link [mappa]: /Users/valaki/Desktop\n" in olvas
    assert len(tabla["kartyak"]) == 3 and (mappa / "tablak" / "fo.md").read_text(encoding="utf-8").count("Ügynök-kártya") == 2


def test_kartya_nem_letezo_tablara_hiba_es_nem_hoz_letre(mappa):
    elokeszit(mappa)
    r = fut("--mappa", str(mappa), "kartya", "x", "--tabla", "masik")
    assert r.returncode == 1 and "nincs ilyen tábla: masik" in r.stderr
    assert not (mappa / "tablak" / "masik.json").exists()
    assert fut("--mappa", str(mappa), "kartya", "x", "--tabla", "NAGY").returncode == 1


def test_kartya_ervenytelen_bemenet_1_es_nem_ir(mappa):
    elokeszit(mappa)
    elotte = (mappa / "tablak" / "fo.json").read_bytes()
    for extra in (["--link", "javascript:alert(1)"], ["--jeloles", "nincs-ilyen"], ["--forras", "x" * 41], ["--link", ""]):
        r = fut("--mappa", str(mappa), "kartya", "x", *extra)
        assert r.returncode == 1 and r.stderr.startswith("redstring: hiba:"), extra
    assert fut("--mappa", str(mappa), "kartya", "c" * 501).returncode == 1
    assert (mappa / "tablak" / "fo.json").read_bytes() == elotte


def test_kartya_tukorhiba_figyelmeztetes_de_0(mappa):
    elokeszit(mappa)
    (mappa / "tablak" / "fo.md").unlink()
    (mappa / "tablak" / "fo.md").mkdir()                          # a tükör nem írható
    r = fut("--mappa", str(mappa), "kartya", "x")
    assert r.returncode == 0 and "tükör nem frissült" in r.stderr and r.stdout.startswith("id: k-")


def test_mappa_a_kornyezeti_valtozobol(mappa):
    r = fut("kartya", "Env", env=kornyezet({"REDSTRING_MAPPA": str(mappa)}))
    assert r.returncode == 0 and (mappa / "tablak" / "fo.json").exists()
    assert "Env" in fut("olvas", env=kornyezet({"REDSTRING_MAPPA": str(mappa)})).stdout
    masik = mappa.parent / "masik-adat"
    assert fut("--mappa", str(masik), "olvas", env=kornyezet({"REDSTRING_MAPPA": str(mappa)})).returncode == 1   # a kapcsoló erősebb


# ------------------------------------------------------------------------- export, táblák, mentések

def test_export_alap_ut_es_ki(mappa, tmp_path):
    elokeszit(mappa)
    r = fut("--mappa", str(mappa), "export")
    assert r.returncode == 0
    ut = mappa / "export" / "fo.canvas"
    assert r.stdout.splitlines() == [str(ut)] and ut.exists()
    canvas = json.loads(ut.read_text(encoding="utf-8"))
    assert {n["id"] for n in canvas["nodes"]} == {"k-a", "k-b", "t-1"} and len(canvas["edges"]) == 2
    cel = tmp_path / "sajat.canvas"
    r = fut("--mappa", str(mappa), "export", "--ki", str(cel))
    assert r.returncode == 0 and r.stdout.splitlines() == [str(cel)] and cel.exists()
    assert fut("--mappa", str(mappa), "export", "--ki", str(tmp_path / "nincs-mappa" / "x.canvas")).returncode == 1
    assert fut("--mappa", str(mappa), "export", "--tabla", "nincs").returncode == 1


def test_export_ki_csak_uj_celra_es_ismert_kiterjesztesre(mappa, tmp_path):
    """Mélységi védelem: az export --ki nem ír meglévő fájlra (--felulir nélkül), és nem `.zshenv`-féle célra."""
    elokeszit(mappa)
    fut_ki = lambda *a: fut("--mappa", str(mappa), "export", "--ki", *a)
    for nev in (".zshenv", "profil", "x.sh", "x.canvas.sh", "x.CANVAS.txt"):
        r = fut_ki(str(tmp_path / nev))
        assert r.returncode == 1 and "export célja" in r.stderr and not (tmp_path / nev).exists(), (nev, r.stderr)
    for nev in ("a.canvas", "b.md", "c.json", "D.Canvas"):
        assert fut_ki(str(tmp_path / nev)).returncode == 0 and (tmp_path / nev).exists(), nev
    meglevo = tmp_path / "van.canvas"
    meglevo.write_text("REGI", encoding="utf-8")
    r = fut_ki(str(meglevo))
    assert r.returncode == 1 and "--felulir" in r.stderr and meglevo.read_text(encoding="utf-8") == "REGI"
    logo = tmp_path / "logo.canvas"
    logo.symlink_to(tmp_path / "nincs-cel.canvas")                      # lógó szimlink is „létezik”: nem követi
    assert fut_ki(str(logo)).returncode == 1 and not (tmp_path / "nincs-cel.canvas").exists()
    assert fut_ki(str(meglevo), "--felulir").returncode == 0 and meglevo.read_text(encoding="utf-8") != "REGI"
    assert fut_ki(str(tmp_path / "x.sh"), "--felulir").returncode == 1      # a kiterjesztés a --felulir-rel sem engedett
    assert fut("--mappa", str(mappa), "export").returncode == 0
    assert fut("--mappa", str(mappa), "export").returncode == 0           # az alap cél frissítése továbbra is megy


def test_export_a_kihagyottakat_kiirja(mappa):
    t = peldatabla()
    t["madzagok"].append({"id": "m-ho", "a": {"kartya": "k-a"}, "b": {"kartya": "k-a", "pont": "p-1"}, "cimke": "", "fajta": "madzag"})
    elokeszit(mappa, tabla=tarolo.ervenyesit(t))
    r = fut("--mappa", str(mappa), "export")
    assert r.returncode == 0 and len(r.stdout.splitlines()) == 2
    assert r.stdout.splitlines()[1].startswith("kihagyva: ") and "m-ho" in r.stdout


def test_tablak_es_mentesek(mappa):
    r = fut("--mappa", str(mappa), "tablak")
    assert r.returncode == 0 and r.stdout == "nincs tábla\n"
    assert not mappa.exists()
    elokeszit(mappa)
    elokeszit(mappa, "masik", tarolo.ures_tabla("Másik"))
    (mappa / "tablak" / "rossz.json").write_text("nem json")
    r = fut("--mappa", str(mappa), "tablak")
    sorok = {s.split("\t")[0]: s for s in r.stdout.splitlines()}
    assert r.returncode == 0 and set(sorok) == {"fo", "masik", "rossz"}
    assert sorok["fo"] == "fo\tParancs-próba\t2 kártya, 1 tű, 2 madzag" and sorok["masik"].endswith("0 kártya, 0 tű, 0 madzag")
    assert "HIBA" in sorok["rossz"]
    assert fut("--mappa", str(mappa), "mentesek").stdout == "nincs mentés\n"
    tarolo.ir(mappa, "fo", tarolo.ures_tabla("Átírt"), tarolo.aktualis_verzio(mappa, "fo"))
    r = fut("--mappa", str(mappa), "mentesek")
    [sor] = r.stdout.splitlines()
    azon, ido, szamok = sor.split("\t")
    assert r.returncode == 0 and azon == tarolo.mentesek(mappa, "fo")[0]["id"] and ido.endswith("Z")
    assert szamok == "2 kártya, 1 tű, 2 madzag"
    assert fut("--mappa", str(mappa), "mentesek", "--tabla", "NAGY").returncode == 1


# ---------------------------------------------------------------------------------------- szerver

def test_szerver_alparancs_idle_utan_0_kilepessel(mappa, tmp_path):
    r = fut("--mappa", str(mappa), "szerver", "--port", "0", "--idle", "0.6", "--web", str(tmp_path))
    assert r.returncode == 0 and r.stdout.startswith("Strings: http://127.0.0.1:")
    assert (mappa / "tablak" / "fo.json").exists()


# ------------------------------------------------------------------------- burkoló és Python 3.9

def test_sh_burkolo_symlinken_at_is_es_barmely_mappabol(mappa, tmp_path):
    tarolo.biztosit_alap(mappa)                                       # kifejezett --mappa csak MEGLÉVŐ adatmappába ír
    r = subprocess.run([str(BURKOLO), "--mappa", str(mappa), "kartya", "Burkolóból"], capture_output=True, text=True,
                       timeout=120, env=kornyezet({"PYTHONPATH": ""}), cwd=str(tmp_path))
    assert r.returncode == 0, r.stderr
    szimbolikus = tmp_path / "bin-teszt" / "rs"
    szimbolikus.parent.mkdir()
    szimbolikus.symlink_to(BURKOLO)
    lanc = tmp_path / "bin-teszt" / "rs2"
    lanc.symlink_to("rs")                                         # relatív, többszörös symlink
    for parancs in (szimbolikus, lanc):
        r = subprocess.run([str(parancs), "--mappa", str(mappa), "olvas"], capture_output=True, text=True, timeout=120,
                           env=kornyezet({"PYTHONPATH": ""}), cwd=str(tmp_path))
        assert r.returncode == 0 and "Burkolóból" in r.stdout, (parancs, r.stderr)
    v = subprocess.run([str(BURKOLO), "--version"], capture_output=True, text=True, timeout=120, cwd=str(tmp_path))
    assert v.returncode == 0 and v.stdout.strip().startswith("redstring ")
    assert os.access(BURKOLO, os.X_OK)


@pytest.mark.skipif(not PY39.exists(), reason="a /usr/bin/python3 nincs meg")
def test_python39_kompatibilitas(mappa, tmp_path):
    forrasok = sorted(str(p) for p in (REPO / "redstring").glob("*.py"))
    assert len(forrasok) >= 7
    r = subprocess.run([str(PY39), "-m", "py_compile", *forrasok], capture_output=True, text=True, timeout=120,
                       env=dict(os.environ, PYTHONPYCACHEPREFIX=str(tmp_path / "pyc")))
    assert r.returncode == 0, r.stderr
    r = fut("tablak", "--mappa", str(mappa), python=str(PY39))
    assert r.returncode == 0 and r.stdout == "nincs tábla\n"
    tarolo.biztosit_alap(mappa)                                       # kifejezett --mappa csak MEGLÉVŐ adatmappába ír
    k = fut("--mappa", str(mappa), "kartya", "3.9-es", "--pont", "x", python=str(PY39))
    assert k.returncode == 0, k.stderr
    assert "3.9-es" in fut("--mappa", str(mappa), "olvas", python=str(PY39)).stdout


def test_a_burkolo_a_sajat_csomagjat_futtatja_akkor_is_ha_a_futtatas_mappajaban_van_masik(tmp_path):
    """A burkoló nem függhet a futtatás mappájától: ha ott is van `redstring/` csomag (a repó másik példánya), akkor is a
    SAJÁT repója fut — különben egy munkafa parancsa a másik példány kódjával dolgozna (2026-11-17: így mértünk félre)."""
    hamis = tmp_path / "redstring"
    hamis.mkdir()
    (hamis / "__init__.py").write_text("", encoding="utf-8")
    (hamis / "cli.py").write_text("import sys\ndef _utf8():\n    pass\ndef main(argv=None):\n    print('HAMIS-CSOMAG')\n    return 7\n"
                                  "if __name__ == '__main__':\n    sys.exit(main())\n", encoding="utf-8")
    v = subprocess.run([str(BURKOLO), "--version"], capture_output=True, text=True, timeout=120, cwd=str(tmp_path))
    assert v.returncode == 0, v.stderr
    assert "HAMIS-CSOMAG" not in v.stdout
    assert (REPO / "VERSION").read_text(encoding="utf-8").strip() in v.stdout

