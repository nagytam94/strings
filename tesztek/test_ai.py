"""AI-hozzáférés: a burkoló Python-választása, a `parancs-telepites`, és az AGENTS.md / SKILL.md parancsmintái."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

GYOKER = Path(__file__).resolve().parent.parent
BURKOLO = GYOKER / "bin" / "redstring"
ARCH = os.uname().machine


def _doksi(nev: str) -> Path:
    """A publikus fában a gyökérben, a belső repóban a kiadas/publikus/ alatt."""
    for ut in (GYOKER / nev, GYOKER / "kiadas" / "publikus" / nev):
        if ut.is_file():
            return ut
    pytest.fail(f"nincs {nev}")


def _bundle(tmp: Path, python_tartalom: str | None) -> Path:
    """Strings.app-szerű elrendezés; a burkoló másolata a Resources/app/bin alatt. Visszaad: a burkoló útját."""
    res = tmp / "Strings.app" / "Contents" / "Resources"
    (res / "app" / "bin").mkdir(parents=True)
    burk = res / "app" / "bin" / "redstring"
    shutil.copy(BURKOLO, burk)
    if python_tartalom is not None:
        py = res / f"python-{ARCH}" / "bin" / "python3"
        py.parent.mkdir(parents=True)
        py.write_text(python_tartalom)
        py.chmod(0o755)
    return burk


# a hamis Python: a verzió-ellenőrzés (-c) átmegy, a tényleges futtatás kiírja, hogy ő volt
HAMIS_PY = '#!/bin/sh\n[ "$1" = "-c" ] && case "$2" in *version_info*) exit 0;; esac\necho "HAMIS-PY $0"\n'
REGI_PY = '#!/bin/sh\n[ "$1" = "-c" ] && case "$2" in *version_info*) exit 1;; esac\necho "NEM-FUTHAT"\n'


def _fut(burk: Path, *args: str, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(["/bin/sh", str(burk), *args], capture_output=True, text=True, timeout=60, **kw)


def test_burkolo_bundle_a_sajat_pythont_hasznalja(tmp_path):
    burk = _bundle(tmp_path, HAMIS_PY)
    ki = _fut(burk, "--version")
    assert ki.returncode == 0 and "HAMIS-PY" in ki.stdout and f"python-{ARCH}" in ki.stdout, ki.stdout + ki.stderr


def test_burkolo_bundle_symlinken_at_is(tmp_path):
    burk = _bundle(tmp_path, HAMIS_PY)
    link = tmp_path / "bin" / "redstring"
    link.parent.mkdir()
    link.symlink_to(burk)
    ki = _fut(link)
    assert "HAMIS-PY" in ki.stdout, ki.stdout + ki.stderr


def test_burkolo_regi_bundle_python_ertheto_hiba(tmp_path):
    burk = _bundle(tmp_path, REGI_PY)
    ki = _fut(burk, "--version")
    assert ki.returncode == 1 and "3.9" in ki.stderr and "NEM-FUTHAT" not in ki.stdout, ki.stdout + ki.stderr


def test_burkolo_bundle_python_nelkul_a_rendes_sorrend(tmp_path):
    """Nincs python-<arch> a bundle-ben: a Homebrew / PATH-os (3.9+) Python fut, és a kód a bundle `app/` mappájából
    keresendő — itt nincs ott kód, ezért importhibát várunk, NEM a hamis Pythont."""
    burk = _bundle(tmp_path, None)
    ki = _fut(burk, "--version", cwd=tmp_path)           # a munkamappa ne tartalmazzon `redstring` csomagot
    assert "HAMIS-PY" not in ki.stdout and ki.returncode != 0 and "redstring" in ki.stderr, ki.stdout + ki.stderr


def test_burkolo_repobol_fut():
    ki = _fut(BURKOLO, "--version")
    assert ki.returncode == 0 and ki.stdout.startswith("redstring "), ki.stdout + ki.stderr


def test_burkolo_nincs_hasznalhato_python(tmp_path):
    """Üres PATH-szal (csak /bin a sh-hoz) nincs python3 → érthető hiba."""
    sh = tmp_path / "sh"
    sh.mkdir()
    for n in ("sh", "dirname", "readlink", "uname", "cd", "pwd"):
        if (p := shutil.which(n, path="/bin:/usr/bin")):
            (sh / n).symlink_to(p)
    burk = _bundle(tmp_path, None)
    ki = subprocess.run(["/bin/sh", str(burk)], capture_output=True, text=True, timeout=30, env={"PATH": str(sh)})
    if Path("/opt/homebrew/bin/python3").exists():
        pytest.skip("a Homebrew Python minden esetben megvan ezen a gépen")
    assert ki.returncode == 1 and "Python" in ki.stderr and "3.9" in ki.stderr, ki.stdout + ki.stderr


# --- parancs-telepites ---------------------------------------------------------------------------------------------

def _rs(*args: str, mappa: Path, **kw) -> subprocess.CompletedProcess:
    env = dict(os.environ, REDSTRING_MAPPA=str(mappa))
    return subprocess.run([str(BURKOLO), *args], capture_output=True, text=True, timeout=60, env=env, **kw)


def test_parancs_telepites_uj_cel(tmp_path):
    cel = tmp_path / "uj" / "bin"
    ki = _rs("parancs-telepites", "--cel", str(cel), mappa=tmp_path / "adat")
    assert ki.returncode == 0, ki.stdout + ki.stderr
    assert (cel / "redstring").is_symlink() and (cel / "redstring").resolve() == BURKOLO.resolve()
    assert "NINCS a PATH-on" in ki.stdout and str(cel) in ki.stdout
    assert not (tmp_path / "adat").exists(), "a telepítés nem hoz létre adatmappát"


def test_parancs_telepites_azonos_cel_idempotens_es_path_jelzes(tmp_path):
    cel = tmp_path / "bin"
    assert _rs("parancs-telepites", "--cel", str(cel), mappa=tmp_path / "a").returncode == 0
    env = dict(os.environ, PATH=f"{cel}{os.pathsep}{os.environ['PATH']}")
    ki = subprocess.run([str(BURKOLO), "parancs-telepites", "--cel", str(cel)], capture_output=True, text=True, timeout=60, env=env)
    assert ki.returncode == 0 and "már megvan" in ki.stdout and "rajta van a PATH-on" in ki.stdout, ki.stdout + ki.stderr


def test_parancs_telepites_idegen_cel_megall(tmp_path):
    cel = tmp_path / "bin"
    cel.mkdir()
    idegen = tmp_path / "idegen.sh"
    idegen.write_text("#!/bin/sh\necho idegen\n")
    for hozza in (lambda: (cel / "redstring").symlink_to(idegen), lambda: (cel / "redstring").write_text("fájl")):
        if (cel / "redstring").is_symlink() or (cel / "redstring").exists():
            (cel / "redstring").unlink()
        hozza()
        elotte = os.path.realpath(cel / "redstring"), (cel / "redstring").is_symlink()
        ki = _rs("parancs-telepites", "--cel", str(cel), mappa=tmp_path / "a")
        assert ki.returncode == 1 and "nem írom felül" in ki.stderr, ki.stdout + ki.stderr
        assert (os.path.realpath(cel / "redstring"), (cel / "redstring").is_symlink()) == elotte


# --- az AGENTS.md és a SKILL.md parancsmintái ----------------------------------------------------------------------

def _blokkok(ut: Path) -> list:
    return re.findall(r"^```bash\n(.*?)^```", ut.read_text(encoding="utf-8"), flags=re.S | re.M)


@pytest.mark.parametrize("nev", ["AGENTS.md", "skills/strings/SKILL.md"])
def test_doksi_parancsmintai_lefutnak(nev, tmp_path):
    ut = _doksi(nev)
    blokkok = _blokkok(ut)
    assert len(blokkok) >= 5, "a parancsminták kinyerése nem talált elég kódblokkot"
    shim = tmp_path / "shim"
    shim.mkdir()
    (shim / "redstring").symlink_to(BURKOLO)
    mappa = tmp_path / "adat"
    work = tmp_path / "munka"
    work.mkdir()
    env = dict(os.environ, REDSTRING_MAPPA=str(mappa), PATH=f"{shim}{os.pathsep}{os.environ['PATH']}")
    env.pop("REDSTRING_FORRAS", None)
    mag = subprocess.run([str(BURKOLO), "kartya", "Magkártya"], capture_output=True, text=True, timeout=60, env=env)
    assert mag.returncode == 0, mag.stderr
    for i, blokk in enumerate(blokkok):
        ki = subprocess.run(["/bin/bash", "-e", "-c", blokk], capture_output=True, text=True, timeout=120, env=env, cwd=work)
        assert ki.returncode == 0, f"{nev} #{i} blokk rc={ki.returncode}\n{blokk}\n{ki.stdout}{ki.stderr}"
    # a minta-kártyák a lemezen vannak
    tabla = (mappa / "tablak" / "fo.json").read_text(encoding="utf-8")
    assert "Sailing trip" in tabla and "First line is the card title" in tabla and "claude-code" in tabla
    assert "harbours" in tabla, "a csatol-minta a kártyára került"
    assert (mappa / "tablak" / "fo.md").is_file()
    assert (work / "board.canvas").is_file()


def test_skill_front_matter_es_azonos_torzs():
    skill = _doksi("skills/strings/SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"---\nname: strings\ndescription: \"(.+?)\"\n(?:allowed-tools: (.*)\n)?---\n\n", skill)
    assert m, "front-matter: name + description kell"
    assert "redstring" in m.group(1) and "ötlettábla" in m.group(1)
    # a skill engedélykérés nélkül CSAK a dokumentált olvasó és hozzáadó alparancsokat futtathatja, egyenként
    # (nem `redstring *`: az export tetszőleges útra írna, a szerver kulcs nélkül indulna) — meztelen Bash és Read sincs
    eszkozok = [e.strip() for e in re.split(r",(?![^()]*\))", m.group(2) or "")]
    assert "Bash" not in eszkozok and not (set(eszkozok) & {"Bash(*)", "Bash(**)", "Bash(:*)"})
    assert "Read" not in eszkozok and all(e.startswith("Bash(redstring ") and e.endswith(")") for e in eszkozok), eszkozok
    engedett = {e[len("Bash(redstring "):-1].split(" ")[0] for e in eszkozok}
    assert engedett == {"tablak", "mappa", "olvas", "jeloltek", "kutatasok", "mentesek",
                        "kartya", "madzag", "uj-tabla", "csatol", "felvesz"}, engedett
    assert not any("*" in e and e.split(" ")[-1] != "*)" for e in eszkozok), "a csillag csak az alparancs UTÁN állhat"
    assert not any(e == "Bash(redstring *)" for e in eszkozok)
    agents = _doksi("AGENTS.md").read_text(encoding="utf-8")
    assert skill[m.end():] == agents, "a SKILL.md törzse az AGENTS.md-vel azonos"
