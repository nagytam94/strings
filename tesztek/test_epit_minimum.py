"""app/epit.sh: a minimum macOS EGY forrásból (MIN_MACOS) megy a fordítási célba és az Info.plist-be, és a bundle-ben ott a bootstrap.sh.
A valódi epit.sh fut, de a swiftc-t (SWIFTC környezeti változó) egy hamis fordító helyettesíti, amely a kapott `-target`-tel fordít le egy
üres C-programot — így gyors, és a mérés a valódi plist-előállítást és a valódi `vtool -show-build` minos-t veti össze."""
import os
import plistlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

GYOKER = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="vtool / lipo / codesign: csak macOS")

HAMIS_SWIFTC = r'''#!/bin/bash
# hamis swiftc: a `-target <arch>-apple-macosX` és a `-o <ki>` kapcsolót használja, az üres C-programot ezzel fordítja
T=""; KI=""
while [ $# -gt 0 ]; do
  case "$1" in -target) T="$2"; shift 2 ;; -o) KI="$2"; shift 2 ;; *) shift ;; esac
done
[ -n "$T" ] && [ -n "$KI" ] || exit 64
D="$(mktemp -d)"; printf 'int main(void){return 0;}\n' > "$D/m.c"
/usr/bin/clang -target "$T" -o "$KI" "$D/m.c"; rc=$?; rm -rf "$D"; exit $rc
'''


def app_mappa():
    """A repó `app/` mappája: a publikus fában a gyökér alatt, a belső repóban a kiadas/publikus/ fölött (két szinttel feljebb)."""
    for gyoker in (GYOKER, GYOKER.parent.parent):
        if (gyoker / "app" / "epit.sh").is_file():
            return gyoker / "app"
    pytest.skip("nincs app/epit.sh")


def bootstrap_forras():
    return GYOKER / "bootstrap.sh"


def minos(bin_, arch):
    ki = subprocess.run(["vtool", "-arch", arch, "-show-build", str(bin_)], capture_output=True, text=True, check=True).stdout
    return re.search(r"^\s*minos\s+(\S+)", ki, re.M).group(1)


@pytest.fixture(scope="module")
def epit(tmp_path_factory):
    """Egyszer lefuttatott valódi epit.sh --universal --onallo a hamis fordítóval; visszaadja a kész Strings.app útját."""
    tmp = tmp_path_factory.mktemp("epit")
    app = app_mappa()
    repo = tmp / "repo"
    repo.mkdir()
    shutil.copytree(app, repo / "app", ignore=shutil.ignore_patterns("proba*", "__pycache__"))
    for x in ("redstring", "web", "bin"):
        (repo / x).mkdir()
        (repo / x / "x.txt").write_text("x")
    (repo / "VERSION").write_text("9.8.7.6\n")
    (repo / "LICENSE").write_text("MIT\n")
    (repo / "uninstall.sh").write_text("#!/bin/sh\n")
    (repo / "bootstrap.sh").write_text(bootstrap_forras().read_text())
    (repo / "skills" / "strings").mkdir(parents=True)
    (repo / "skills" / "strings" / "SKILL.md").write_text("x\n")
    hamis = tmp / "hamis-swiftc"
    hamis.write_text(HAMIS_SWIFTC)
    hamis.chmod(0o755)
    env = dict(os.environ, SWIFTC=str(hamis))
    p = subprocess.run([str(repo / "app" / "epit.sh"), "--onallo", "--universal", "--ki", str(tmp / "ki")], capture_output=True, text=True,
                       env=env, timeout=240, cwd=str(tmp))
    assert p.returncode == 0, p.stdout + p.stderr
    return tmp / "ki" / "Strings.app", repo


def test_a_plist_minimuma_egyezik_mindket_arch_minos_aval(epit):
    app, _ = epit
    with open(app / "Contents" / "Info.plist", "rb") as fh:
        plist_min = plistlib.load(fh)["LSMinimumSystemVersion"]
    binaris = app / "Contents" / "MacOS" / "Strings"
    assert minos(binaris, "arm64") == plist_min == minos(binaris, "x86_64")
    assert plist_min == "13.0"
    assert "@MIN_MACOS@" not in (app / "Contents" / "Info.plist").read_text()


def test_a_bundle_ben_ott_a_bootstrap_sh(epit):
    app, repo = epit
    b = app / "Contents" / "Resources" / "bootstrap.sh"
    assert b.is_file() and os.access(b, os.X_OK) and b.read_text() == (repo / "bootstrap.sh").read_text()


def test_egy_forras_a_celhoz_es_a_plisthez():
    """Statikus őr: a minimum egyetlen `MIN_MACOS=` sorból jön; sem az epit.sh-ban, sem a plist-mintában nincs másik, beégetett szám."""
    app = app_mappa()
    epit_sh = (app / "epit.sh").read_text()
    minta = (app / "Info.plist.minta").read_text()
    assert len(re.findall(r'^MIN_MACOS="[0-9.]+"', epit_sh, re.M)) == 1
    assert '-target "$1-apple-macos$MIN_MACOS"' in epit_sh
    assert not re.search(r"apple-macos[0-9]", epit_sh), "beégetett fordítási cél"
    assert "@MIN_MACOS@" in minta
    assert not re.search(r"<key>LSMinimumSystemVersion</key>\s*<string>[0-9]", minta), "beégetett plist-minimum"
    assert "-e \"s/@MIN_MACOS@/$MIN_MACOS/g\"" in epit_sh


def test_a_regi_allapot_elterese_kimutathato(tmp_path):
    """Pozitív kontroll: a 0.4.3.8-as sablon (13.3 beégetve) mellett a plist ≠ a bináris minos-a — ezt a mérés látja."""
    app = app_mappa()
    regi_minta = (app / "Info.plist.minta").read_text().replace("@MIN_MACOS@", "13.3")
    assert "13.3" in regi_minta
    plist = plistlib.loads(regi_minta.replace("@VERZIO@", "1").replace("@AZONOSITO@", "x").encode())
    forras = tmp_path / "m.c"
    forras.write_text("int main(void){return 0;}\n")
    bin_ = tmp_path / "b"
    subprocess.run(["/usr/bin/clang", "-target", "arm64-apple-macos13.0", "-o", str(bin_), str(forras)], check=True, capture_output=True)
    assert minos(bin_, "arm64") == "13.0" != plist["LSMinimumSystemVersion"]
