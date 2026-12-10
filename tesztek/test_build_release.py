"""scripts/build-release.sh próbája: hamis python-build-standalone csomaggal (file://) és hamis epit.sh-val."""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

GYOKER = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="codesign / ditto: csak macOS")

CIMKE, VERZIO_PY = "20990101", "3.12.99"

HAMIS_EPIT = r'''#!/bin/bash
set -e
KI=""; ONALLO=0; UNI=0; PY=(); PORTUID=0
while [ $# -gt 0 ]; do
  case "$1" in
    --ki) KI="$2"; shift 2 ;;
    --onallo) ONALLO=1; shift ;;
    --universal) UNI=1; shift ;;
    --port-felhasznalonkent) PORTUID=1; shift ;;
    --python) PY+=("$2"); shift 2 ;;
    *) exit 64 ;;
  esac
done
[ "$PORTUID" = 1 ] || { echo "hamis epit: --port-felhasznalonkent hiányzik" >&2; exit 64; }
[ "$ONALLO" = 1 ] && [ "$UNI" = 1 ] && [ "${#PY[@]}" = 2 ] || { echo "hamis epit: rossz kapcsolók" >&2; exit 64; }
for p in "${PY[@]}"; do [ -x "$p/bin/python3" ] || { echo "hamis epit: nincs python: $p" >&2; exit 64; }; done
[ ! -e "${PY[0]}/lib/python3.12/test" ] || { echo "hamis epit: a fölösleg nincs törölve" >&2; exit 65; }
A="$KI/Strings.app/Contents"
mkdir -p "$A/MacOS" "$A/Resources/app/bin"
printf 'rendben\n' > "$A/Resources/app/bin/x"
[ -n "${HAMIS_NINCS_LICENC:-}" ] || { printf 'MIT\n' > "$A/Resources/LICENSE"; printf 'jegyzek\n' > "$A/Resources/THIRD-PARTY-NOTICES.txt"; printf '#!/bin/sh\n' > "$A/Resources/uninstall.sh"; chmod 755 "$A/Resources/uninstall.sh"; }
[ -n "${HAMIS_NINCS_BOOTSTRAP:-}" ] || { cp "$(dirname "$0")/../bootstrap.sh" "$A/Resources/bootstrap.sh"; chmod 755 "$A/Resources/bootstrap.sh"; }
xattr -w com.apple.provenance x "$A/Resources/app/bin/x"      # a ditto ebből ._* bejegyzést csinálna, ha nem kapna --noextattr-t
[ -z "${HAMIS_SZIVARGAS:-}" ] || printf '%s\n' "$HAMIS_SZIVARGAS" > "$A/Resources/app/bin/szivarog"
# valódi (universal) Mach-O: a kiadás-gát a `vtool -show-build` minos-át olvassa; a hamis építő a plist- és a bináris-minimumot külön állítja
printf 'int main(void){return 0;}\n' > "$KI/m.c"
/usr/bin/clang -arch arm64 -arch x86_64 -mmacosx-version-min="${HAMIS_MINOS:-13.0}" -o "$A/MacOS/Strings" "$KI/m.c" 2>/dev/null || { echo "hamis epit: clang" >&2; exit 66; }
rm -f "$KI/m.c"
cat > "$A/Info.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict><key>CFBundleExecutable</key><string>Strings</string>
<key>CFBundleIdentifier</key><string>app.stringsboard.Strings</string>
<key>LSMinimumSystemVersion</key><string>${HAMIS_PLIST_MIN:-13.0}</string></dict></plist>
PL
'''


def csomag(cel, arch):
    forras = cel.parent / ("src-" + arch)
    (forras / "python" / "bin").mkdir(parents=True)
    py = forras / "python" / "bin" / "python3"
    py.write_text("#!/bin/sh\necho py\n")
    py.chmod(0o755)
    (forras / "python" / "lib" / "python3.12" / "test").mkdir(parents=True)
    (forras / "python" / "lib" / "python3.12" / "test" / "x.py").write_text("x")
    (forras / "python" / "lib" / "python3.12" / "__pycache__").mkdir()
    with tarfile.open(cel, "w:gz") as t:
        t.add(forras / "python", arcname="python")


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


@pytest.fixture
def kornyezet(tmp_path):
    repo = tmp_path / "klon"
    (repo / "scripts").mkdir(parents=True)
    (repo / "app").mkdir()
    shutil.copy(GYOKER / "scripts" / "build-release.sh", repo / "scripts" / "build-release.sh")
    shutil.copy(GYOKER / "scripts" / "szivargas_ellenor.py", repo / "scripts" / "szivargas_ellenor.py")
    shutil.copy(GYOKER / "bootstrap.sh", repo / "bootstrap.sh")
    (repo / "VERSION").write_text("9.8.7.6\n")
    epit = repo / "app" / "epit.sh"
    epit.write_text(HAMIS_EPIT)
    epit.chmod(0o755)
    for k in (["init", "-q"], ["config", "user.email", "t@example.org"], ["config", "user.name", "t"],
              ["config", "commit.gpgsign", "false"], ["add", "-A"], ["commit", "-q", "-m", "x"]):
        subprocess.run(["git", "-C", str(repo), *k], check=True, capture_output=True)
    forras = tmp_path / "kiadas" / CIMKE
    forras.mkdir(parents=True)
    arm = forras / ("cpython-%s+%s-aarch64-apple-darwin-install_only_stripped.tar.gz" % (VERZIO_PY, CIMKE))
    x86 = forras / ("cpython-%s+%s-x86_64-apple-darwin-install_only_stripped.tar.gz" % (VERZIO_PY, CIMKE))
    csomag(arm, "arm64")
    csomag(x86, "x86_64")
    env = dict(os.environ, RS_BUILD_TESZT="1", RS_PBS_CIMKE=CIMKE, RS_PBS_VERZIO=VERZIO_PY,
               RS_PBS_SHA_ARM64=sha(arm), RS_PBS_SHA_X86_64=sha(x86),
               RS_PBS_URL_ALAP="file://" + str(tmp_path / "kiadas"))
    return repo, env, arm, x86


def build(repo, env, *args):
    return subprocess.run([str(repo / "scripts" / "build-release.sh"), *args], capture_output=True, text=True,
                          env=env, timeout=120)


def test_teljes_ut_zip_a_verzio_nevevel(kornyezet):
    repo, env, arm, x86 = kornyezet
    p = build(repo, env)
    assert p.returncode == 0, p.stdout + p.stderr
    zip_ut = repo / "dist" / "Strings-9.8.7.6-macos.zip"
    assert zip_ut.is_file() and zip_ut.stat().st_size > 0
    with zipfile.ZipFile(zip_ut) as z:
        nevek = z.namelist()
    assert any(n.startswith("Strings.app/Contents/Info.plist") for n in nevek)
    assert (repo / "dist" / "cache" / arm.name).is_file(), "a letöltés a dist/cache-be megy"
    assert not (repo / "dist" / "munka").exists(), "az ideiglenes munkamappa takarítva"


def test_sha256sums_es_bootstrap_a_zip_mellett(kornyezet):
    repo, env, *_ = kornyezet
    p = build(repo, env)
    assert p.returncode == 0, p.stdout + p.stderr
    dist = repo / "dist"
    assert (dist / "bootstrap.sh").read_bytes() == (GYOKER / "bootstrap.sh").read_bytes()
    assert os.access(dist / "bootstrap.sh", os.X_OK)
    sorok = [s.split() for s in (dist / "SHA256SUMS").read_text().splitlines()]
    assert sorok == [[sha(dist / "Strings-9.8.7.6-macos.zip"), "Strings-9.8.7.6-macos.zip"],
                     [sha(dist / "bootstrap.sh"), "bootstrap.sh"]]


def test_hianyzo_bootstrap_megallitja(kornyezet):
    repo, env, *_ = kornyezet
    git(repo, "rm", "-q", "bootstrap.sh")
    git(repo, "commit", "-q", "-m", "nincs bootstrap")
    p = build(repo, env)
    assert p.returncode == 1 and "nincs bootstrap.sh" in p.stderr
    assert not (repo / "dist").exists() or not list((repo / "dist").glob("*.zip"))


def test_cache_ujrahasznalat(kornyezet):
    repo, env, arm, x86 = kornyezet
    assert build(repo, env).returncode == 0
    p = build(repo, env)
    assert p.returncode == 0 and "letöltés:" not in p.stdout


def test_sha_elteres_megall_es_eldobja_a_fajlt(kornyezet):
    repo, env, arm, x86 = kornyezet
    env = dict(env, RS_PBS_SHA_X86_64="0" * 64)
    p = build(repo, env)
    assert p.returncode == 1 and "sha256-eltérés" in p.stderr
    assert not list((repo / "dist").glob("*.zip"))
    assert not (repo / "dist" / "cache" / x86.name).exists()


def test_rogzitetlen_bemenet_hiba(kornyezet):
    repo, env, *_ = kornyezet
    # a másolat rögzítéseit kiürítjük; teszt-mód nélkül a szkript saját (most üres) rögzítései élnek
    szkript = repo / "scripts" / "build-release.sh"
    szoveg = szkript.read_text()
    for nev in ("PBS_CIMKE", "PBS_VERZIO", "SHA_ARM64", "SHA_X86_64"):
        szoveg, db = re.subn(r'^%s="[^"]*"' % nev, '%s=""' % nev, szoveg, count=1, flags=re.M)
        assert db == 1, nev
    szkript.write_text(szoveg)
    p = build(repo, dict(env, RS_BUILD_TESZT="0"))
    assert p.returncode == 1 and "nincs rögzítve" in p.stderr


def test_a_rogzitett_bemenetek_kitoltve():
    szoveg = (GYOKER / "scripts" / "build-release.sh").read_text()
    for nev in ("PBS_CIMKE", "PBS_VERZIO"):
        assert re.search(r'^%s="[^"]+"' % nev, szoveg, re.M), nev
    for nev in ("SHA_ARM64", "SHA_X86_64"):
        assert re.search(r'^%s="[0-9a-f]{64}"' % nev, szoveg, re.M), nev


def test_epit_hiba_nem_hagy_zip_et(kornyezet):
    repo, env, *_ = kornyezet
    (repo / "app" / "epit.sh").write_text("#!/bin/bash\necho 'hamis epit: szándékos' >&2\nexit 70\n")
    git(repo, "commit", "-q", "-am", "hibás építő")      # a fa tiszta marad: az építés hibája a tárgy
    p = build(repo, env)
    assert p.returncode == 1 and "epit.sh hibára futott" in p.stderr
    assert not list((repo / "dist").glob("*.zip"))


def test_szaraz_nem_epit(kornyezet):
    repo, env, *_ = kornyezet
    p = build(repo, env, "--szaraz")
    assert p.returncode == 0 and "(száraz)" in p.stdout and "%2B" in p.stdout
    assert not (repo / "dist").exists()


# ------------------------------------------- tiszta fa + szivárgás-ellenőrzés a zip előtt

def git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, text=True).stdout


def test_koveteten_fajl_megallitja_az_epitest(kornyezet):
    repo, env, *_ = kornyezet
    (repo / "app" / "kovetetlen.txt").write_text("nincs commitolva\n")
    p = build(repo, env)
    assert p.returncode == 1 and "nem tiszta" in p.stderr and "kovetetlen.txt" in p.stderr
    assert not (repo / "dist").exists() or not list((repo / "dist").glob("*.zip"))


def test_modositott_fajl_megallitja_az_epitest(kornyezet):
    repo, env, *_ = kornyezet
    (repo / "VERSION").write_text("1.1.1.1\n")
    p = build(repo, env)
    assert p.returncode == 1 and "nem tiszta" in p.stderr


def test_gitignore_val_elrejtett_fajl_megallitja(kornyezet):
    repo, env, *_ = kornyezet
    (repo / ".gitignore").write_text("rejtett.py\n")
    (repo / "app").joinpath("x.txt").write_text("x\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "ignore")
    (repo / "app" / "rejtett.py").write_text("print(1)\n")      # ignorált, a bundle-be mégis bemásolódna
    p = build(repo, env)
    assert p.returncode == 1 and "elrejtett" in p.stderr


def test_nem_git_fa_megall(kornyezet):
    repo, env, *_ = kornyezet
    shutil.rmtree(repo / ".git")
    p = build(repo, env)
    assert p.returncode == 1 and "nem git-fa" in p.stderr


def test_dist_a_tiszta_ellenorzesbol_kimarad(kornyezet):
    repo, env, *_ = kornyezet
    assert build(repo, env).returncode == 0
    assert build(repo, env).returncode == 0     # a dist/ mappa a második építést nem teszi „piszkossá”


def test_szivargas_a_bundle_ben_megallitja_a_zip_et(kornyezet):
    repo, env, *_ = kornyezet
    for szivarog in ("/Us" + "ers/kiss/x", "levelezz: kiss@" + "cegem.hu", "k = 'ghp" + "_abcdef'"):
        p = build(repo, dict(env, HAMIS_SZIVARGAS=szivarog))
        assert p.returncode == 1 and "leletet talált" in p.stderr, p.stdout + p.stderr
        assert not list((repo / "dist").glob("*.zip")), "szivárgó bundle-ből nem készülhet zip"


def test_release_notes_keszul_es_atmegy_a_gaton(kornyezet):
    repo, env, *_ = kornyezet
    assert build(repo, env).returncode == 0
    jegyzet = (repo / "dist" / "RELEASE-NOTES.md").read_text(encoding="utf-8")
    assert jegyzet.startswith("# Strings 9.8.7.6\n") and "## Magyarul" in jegyzet and "## English" in jegyzet
    assert "curl --proto '=https' --tlsv1.2 -fsSL https://github.com/" in jegyzet and "Intel" in jegyzet
    assert "@@" not in jegyzet


def test_szivargas_a_release_notes_ban_megallitja_a_kiadast(kornyezet):
    repo, env, *_ = kornyezet
    for szivarog in ("/Us" + "ers/kiss/x", "k = 'ghp" + "_abcdef'"):
        p = build(repo, dict(env, RS_JEGYZET_PLUSZ=szivarog))
        assert p.returncode == 1 and "RELEASE-NOTES.md-ben" in p.stderr, p.stdout + p.stderr
        assert not (repo / "dist" / "RELEASE-NOTES.md").exists(), "szivárgó jegyzet nem maradhat a dist/-ben"
        assert not list((repo / "dist").glob("*.zip")), "a zip a jegyzet-gát előtt nem készülhet el"


def test_szivargas_nelkul_elkeszul_a_zip(kornyezet):
    repo, env, *_ = kornyezet
    p = build(repo, env)
    assert p.returncode == 0 and "szivárgás-ellenőrzés" in p.stdout


def test_zip_licencekkel_es_appledouble_nelkul(kornyezet):
    """A zip gyökerében LICENSE + THIRD-PARTY-NOTICES.txt, a bundle-ben is; 0 ._* / __MACOSX; sima unzip után ép a pecsét."""
    repo, env, *_ = kornyezet
    p = build(repo, env)
    assert p.returncode == 0, p.stdout + p.stderr
    zip_ut = repo / "dist" / "Strings-9.8.7.6-macos.zip"
    with zipfile.ZipFile(zip_ut) as z:
        nevek = z.namelist()
    assert "LICENSE" in nevek and "THIRD-PARTY-NOTICES.txt" in nevek and "uninstall.sh" in nevek
    assert "Strings.app/Contents/Resources/LICENSE" in nevek and "Strings.app/Contents/Resources/THIRD-PARTY-NOTICES.txt" in nevek
    assert not [n for n in nevek if "/._" in n or n.startswith("._") or "__MACOSX" in n], nevek
    kibont = repo.parent / "unzip-ki"
    subprocess.run(["unzip", "-q", str(zip_ut), "-d", str(kibont)], check=True)
    assert subprocess.run(["codesign", "--verify", "--deep", "--strict", str(kibont / "Strings.app")]).returncode == 0


def test_hianyzo_licenc_megallitja_a_zip_et(kornyezet):
    repo, env, *_ = kornyezet
    p = build(repo, dict(env, HAMIS_NINCS_LICENC="1"))
    assert p.returncode == 1 and "Contents/Resources/" in p.stderr, p.stdout + p.stderr
    assert not list((repo / "dist").glob("*.zip"))


def test_belso_gat_a_jegyzeten_ha_elerheto(kornyezet, tmp_path):
    """A belső gát elérhetősége esetén a jegyzeten is lefut (és megállít); elérhetetlenségét kiírja."""
    repo, env, *_ = kornyezet
    p = build(repo, env)
    assert p.returncode == 0 and "belső szivárgás-gát nem elérhető" in p.stdout, p.stdout
    gat = tmp_path / "gat.py"
    gat.write_text("import sys\nsys.exit(1)\n")
    p = build(repo, dict(env, RS_BELSO_GAT=str(gat)))
    assert p.returncode == 1 and "belső szivárgás-gát leletet talált" in p.stderr, p.stdout + p.stderr
    assert not (repo / "dist" / "RELEASE-NOTES.md").exists()


# ------------------------------------------- a bundle-ben a frissítő is: Contents/Resources/bootstrap.sh

def test_a_bundle_ban_ott_a_bootstrap_sh(kornyezet):
    repo, env, *_ = kornyezet
    p = build(repo, env)
    assert p.returncode == 0, p.stdout + p.stderr
    kibont = repo.parent / "unzip-bs"
    subprocess.run(["unzip", "-q", str(repo / "dist" / "Strings-9.8.7.6-macos.zip"), "-d", str(kibont)], check=True)
    b = kibont / "Strings.app" / "Contents" / "Resources" / "bootstrap.sh"
    assert b.is_file() and os.access(b, os.X_OK) and b.read_bytes() == (GYOKER / "bootstrap.sh").read_bytes()


def test_hianyzo_bundle_beli_bootstrap_megallitja_a_zip_et(kornyezet):
    repo, env, *_ = kornyezet
    p = build(repo, dict(env, HAMIS_NINCS_BOOTSTRAP="1"))
    assert p.returncode == 1 and "Contents/Resources/bootstrap.sh" in p.stderr, p.stdout + p.stderr
    assert not list((repo / "dist").glob("*.zip"))


# ------------------------------------------- minimum macOS: a plist és a bináris minos-a egyezzen (mindkét arch)

def test_minimum_egyezes_eseten_elkeszul(kornyezet):
    repo, env, *_ = kornyezet
    p = build(repo, dict(env, HAMIS_MINOS="13.0", HAMIS_PLIST_MIN="13.0"))
    assert p.returncode == 0 and "minimum macOS: 13.0" in p.stdout, p.stdout + p.stderr


def test_a_regi_allapot_plist_13_3_binaris_13_0_megall(kornyezet):
    """A 0.4.3.8 valódi hibája: a plist 13.3-at kért, a bináris 13.0-t. A kiadás-gát ezt elkapja."""
    repo, env, *_ = kornyezet
    p = build(repo, dict(env, HAMIS_MINOS="13.0", HAMIS_PLIST_MIN="13.3"))
    assert p.returncode == 1 and "minimum" in p.stderr and "13.3" in p.stderr and "13.0" in p.stderr, p.stdout + p.stderr
    assert not list((repo / "dist").glob("*.zip"))


def test_fordito_oldali_eltoles_is_megall(kornyezet):
    repo, env, *_ = kornyezet
    p = build(repo, dict(env, HAMIS_MINOS="14.0", HAMIS_PLIST_MIN="13.0"))
    assert p.returncode == 1 and "minimum" in p.stderr, p.stdout + p.stderr
    assert not list((repo / "dist").glob("*.zip"))


def test_a_minimum_ertek_normalizalt_osszevetese(kornyezet):
    """13 és 13.0 ugyanaz (a plist rövidebben is írhatja); 13.0 ≠ 13.0.1."""
    repo, env, *_ = kornyezet
    assert build(repo, dict(env, HAMIS_MINOS="13.0", HAMIS_PLIST_MIN="13")).returncode == 0
    p = build(repo, dict(env, HAMIS_MINOS="13.0", HAMIS_PLIST_MIN="13.0.1"))
    assert p.returncode == 1 and "minimum" in p.stderr


def test_a_gat_a_masik_architekturat_is_nezi(kornyezet, tmp_path):
    """Csak az egyik arch minos-a tér el: a gát akkor is megáll (nem elég az első szelet)."""
    repo, env, *_ = kornyezet
    hamis = tmp_path / "vtool-gyujto"
    hamis.mkdir()
    # a valódi vtool-t becsomagoló szkript: az x86_64 szelet minos-át 13.3-ra hamisítja
    (hamis / "vtool").write_text('''#!/bin/bash
/usr/bin/vtool "$@" | { if [ "$2" = x86_64 ]; then sed 's/minos 13.0/minos 13.3/'; else cat; fi; }
''')
    (hamis / "vtool").chmod(0o755)
    p = build(repo, dict(env, PATH=str(hamis) + os.pathsep + env["PATH"], HAMIS_MINOS="13.0", HAMIS_PLIST_MIN="13.0"))
    assert p.returncode == 1 and "x86_64" in p.stderr, p.stdout + p.stderr
