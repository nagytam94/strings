"""install.sh / uninstall.sh próbája: ideiglenes HOME, hamis app/epit.sh — a valódi gépet nem érinti."""
import os
import plistlib
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

GYOKER = Path(__file__).resolve().parents[1]
AZONOSITO = "app.stringsboard.Strings"
# a valódi építéshez az app/ mappa kell: a kiadott fában a GYOKER maga, a belső repóban két szinttel följebb
EPIT_GYOKER = next((g for g in (GYOKER, GYOKER.parents[1]) if (g / "app" / "epit.sh").exists()), None)

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="az install.sh csak macOS-re való")

# `.app/Contents/MacOS/` alatti program tényleges indítása a gazdán „sérült” ablakot dobhat: alapból kimarad (kifejezett kéréssel fut).
GAZDA_INDITAS = pytest.mark.skipif(
    os.environ.get("STRINGS_GAZDA_INDITAS") != "1",
    reason="valódi .app alatti bináris indítása: csak STRINGS_GAZDA_INDITAS=1 mellett (a gazdán „sérült” ablakot dobna)")

HAMIS_EPIT = r'''#!/bin/bash
# hamis epit.sh: csak a kapcsolókat és a bundle vázát utánozza
set -e
KI=""; ONALLO=0; PORTUID=0
[ -z "${HAMIS_EPIT_NAPLO:-}" ] || { printf '%s\n' "$*" >> "$HAMIS_EPIT_NAPLO"; printf 'python3=%s\n' "$(command -v python3)" >> "$HAMIS_EPIT_NAPLO"; }
while [ $# -gt 0 ]; do
  case "$1" in
    --ki) KI="$2"; shift 2 ;;
    --onallo) ONALLO=1; shift ;;
    --port-felhasznalonkent) PORTUID=1; shift ;;
    *) shift ;;
  esac
done
[ "$ONALLO" = 1 ] || { echo "hamis epit: --onallo hiányzik" >&2; exit 64; }
[ -n "$KI" ]
[ -z "${HAMIS_EPIT_HIBA:-}" ] || { echo "hamis epit: szándékos hiba" >&2; exit 70; }
A="$KI/Strings.app/Contents"
mkdir -p "$A/MacOS" "$A/Resources/app/bin"
printf '#!/bin/sh\necho hamis\n' > "$A/Resources/app/bin/redstring"; chmod 755 "$A/Resources/app/bin/redstring"
printf '#!/bin/sh\nexit 0\n' > "$A/MacOS/Strings"; chmod 755 "$A/MacOS/Strings"
cat > "$A/Info.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict><key>CFBundleIdentifier</key><string>${HAMIS_AZONOSITO:-app.stringsboard.Strings}</string>
<key>CFBundleShortVersionString</key><string>${HAMIS_VERZIO:-1}</string></dict></plist>
PL
[ -n "${HAMIS_NEM_ALAIRT:-}" ] || codesign --force --deep -s - "$KI/Strings.app" >/dev/null 2>&1      # mint a valódi építő: ad-hoc aláírt bundle
'''


@pytest.fixture
def kornyezet(tmp_path):
    repo = tmp_path / "klon"
    (repo / "app").mkdir(parents=True)
    shutil.copy(GYOKER / "install.sh", repo / "install.sh")
    shutil.copy(GYOKER / "uninstall.sh", repo / "uninstall.sh")
    (repo / "app" / "epit.sh").write_text(HAMIS_EPIT)
    (repo / "app" / "epit.sh").chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    env = dict(os.environ, HOME=str(home), TMPDIR=str(tmp_path))
    env.pop("REDSTRING_MAPPA", None)
    for k in ("HAMIS_EPIT_HIBA", "HAMIS_AZONOSITO", "HAMIS_VERZIO"):
        env.pop(k, None)
    return repo, home, env


def futtat(repo, env, *args, szkript="install.sh", **extra):
    return subprocess.run([str(repo / szkript), *args], capture_output=True, text=True,
                          env=dict(env, **extra), timeout=60)


def azonosito(app):
    with open(app / "Contents" / "Info.plist", "rb") as fh:
        return plistlib.load(fh)["CFBundleIdentifier"]


def idegen_bundle(app, azon="com.masik.valami"):
    (app / "Contents" / "MacOS").mkdir(parents=True)
    (app / "Contents" / "Info.plist").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict><key>CFBundleIdentifier</key>'
        '<string>%s</string></dict></plist>' % azon)
    (app / "Contents" / "jel.txt").write_text("sajat")


def test_telepit_a_felhasznalo_applications_mappaba(kornyezet):
    repo, home, env = kornyezet
    p = futtat(repo, env)
    assert p.returncode == 0, p.stdout + p.stderr
    app = home / "Applications" / "Strings.app"
    assert azonosito(app) == AZONOSITO
    assert not (home / "RedString").exists(), "az adatmappához nem nyúlhat"
    assert not (home / ".local" / "bin" / "redstring").exists(), "parancs csak --parancs-ra"
    assert "RedString" in p.stdout and "nem törlöm" in p.stdout


def test_az_epites_mindig_universal(kornyezet, tmp_path):
    """az install.sh --universal-lal építsen (Intel Macen is induljon az app)."""
    repo, home, env = kornyezet
    naplo = tmp_path / "epit-hivasok.txt"
    p = futtat(repo, env, HAMIS_EPIT_NAPLO=str(naplo))
    assert p.returncode == 0, p.stderr
    assert "--universal" in naplo.read_text().split()
    assert "--port-felhasznalonkent" in naplo.read_text().split(), "felhasználónkénti port a publikus buildben"


@pytest.mark.skipif(os.environ.get("RS_VALODI_EPITES") != "1" or EPIT_GYOKER is None,
                    reason="valódi építés (swiftc, ~1 perc): RS_VALODI_EPITES=1 és app/epit.sh kell")
def test_valodi_epites_universal_binaris(tmp_path):
    ki = tmp_path / "ki"
    p = subprocess.run([str(EPIT_GYOKER / "app" / "epit.sh"), "--onallo", "--universal", "--ki", str(ki)],
                       capture_output=True, text=True, timeout=600)
    assert p.returncode == 0, p.stdout + p.stderr
    archs = subprocess.run(["lipo", "-archs", str(ki / "Strings.app" / "Contents" / "MacOS" / "Strings")],
                           capture_output=True, text=True).stdout.split()
    assert sorted(archs) == ["arm64", "x86_64"]


def test_szaraz_nem_ir_semmit(kornyezet):
    repo, home, env = kornyezet
    p = futtat(repo, env, "--szaraz", "--parancs", "--rendszer")
    assert p.returncode == 0, p.stderr
    assert "/Applications/Strings.app" in p.stdout and "(száraz)" in p.stdout
    assert list(home.iterdir()) == []


def test_ugyanilyen_azonositoju_regi_app_frissul(kornyezet):
    repo, home, env = kornyezet
    assert futtat(repo, env, HAMIS_VERZIO="1").returncode == 0
    p = futtat(repo, env, HAMIS_VERZIO="2")
    assert p.returncode == 0, p.stderr
    with open(home / "Applications" / "Strings.app" / "Contents" / "Info.plist", "rb") as fh:
        assert plistlib.load(fh)["CFBundleShortVersionString"] == "2"


def test_idegen_bundle_nem_iródik_felül(kornyezet):
    repo, home, env = kornyezet
    app = home / "Applications" / "Strings.app"
    idegen_bundle(app)
    p = futtat(repo, env)
    assert p.returncode == 1
    assert "nem írom felül" in p.stderr and "com.masik.valami" in p.stderr
    assert (app / "Contents" / "jel.txt").read_text() == "sajat"
    assert azonosito(app) == "com.masik.valami"


@GAZDA_INDITAS
def test_futo_peldany_mellett_megall(kornyezet, tmp_path):
    repo, home, env = kornyezet
    assert futtat(repo, env).returncode == 0
    app = home / "Applications" / "Strings.app"
    exe = app / "Contents" / "MacOS" / "Strings"
    exe.unlink()
    exe.symlink_to("/bin/sleep")  # a másolt rendszerbinárist a macOS leöli; a symlink az exec-úton Strings néven fut
    proc = subprocess.Popen([str(exe), "30"])
    try:
        # a ps a processz-tábla beírására kis ideig várhat
        for _ in range(50):
            ps = subprocess.run(["ps", "-axo", "comm="], capture_output=True, text=True).stdout
            if str(exe) in ps.splitlines():
                break
            time.sleep(0.1)
        else:
            pytest.skip("a másolt bináris nem indult el (aláírás?)")
        p = futtat(repo, env)
        assert p.returncode == 1
        assert "fut" in p.stderr
        assert exe.is_symlink(), "a futó app nem cserélődhetett"
        u = futtat(repo, env, szkript="uninstall.sh")
        assert u.returncode == 1 and exe.exists()
    finally:
        os.kill(proc.pid, signal.SIGTERM)
        proc.wait(timeout=10)
    # leállás után már frissülhet
    assert futtat(repo, env).returncode == 0


def test_parancs_link(kornyezet):
    repo, home, env = kornyezet
    p = futtat(repo, env, "--parancs")
    assert p.returncode == 0, p.stderr
    link = home / ".local" / "bin" / "redstring"
    assert link.is_symlink()
    cel = Path(os.readlink(link))
    assert cel == home / "Applications" / "Strings.app" / "Contents" / "Resources" / "app" / "bin" / "redstring"
    assert cel.exists()
    # újrafuttatva marad
    assert futtat(repo, env, "--parancs").returncode == 0 and link.is_symlink()


def test_idegen_parancs_nem_iródik_felül(kornyezet):
    repo, home, env = kornyezet
    link = home / ".local" / "bin" / "redstring"
    link.parent.mkdir(parents=True)
    link.write_text("#!/bin/sh\necho enyem\n")
    p = futtat(repo, env, "--parancs")
    assert p.returncode == 1 and "nem írom felül" in p.stderr
    assert link.read_text().endswith("enyem\n")
    assert not (home / "Applications").exists(), "hiba esetén az app sem települ"


def test_epitesi_hiba_nem_hagy_felkesz_appot(kornyezet):
    repo, home, env = kornyezet
    assert futtat(repo, env).returncode == 0
    app = home / "Applications" / "Strings.app"
    p = futtat(repo, env, HAMIS_EPIT_HIBA="1")
    assert p.returncode == 1 and "építés hibára futott" in p.stderr
    assert azonosito(app) == AZONOSITO, "a régi app érintetlen marad"


def test_uninstall_az_appot_es_linket_viszi_az_adatot_nem(kornyezet):
    repo, home, env = kornyezet
    assert futtat(repo, env, "--parancs").returncode == 0
    adat = home / "RedString"
    adat.mkdir()
    (adat / "tabla.json").write_text("{}")
    p = futtat(repo, env, "--szaraz", szkript="uninstall.sh")
    assert p.returncode == 0 and (home / "Applications" / "Strings.app").exists()
    p = futtat(repo, env, szkript="uninstall.sh")
    assert p.returncode == 0, p.stderr
    assert not (home / "Applications" / "Strings.app").exists()
    assert not (home / ".local" / "bin" / "redstring").is_symlink()
    assert (adat / "tabla.json").read_text() == "{}"
    assert str(adat) in p.stdout


def test_uninstall_a_kulcsot_es_a_mappa_jelolot_is_leveszi_az_adatot_nem(kornyezet):
    """A hitelesítő kulcs és a választott adatmappa jelölője az app állapota — leveszi; az adatmappa érintetlen."""
    repo, home, env = kornyezet
    assert futtat(repo, env, "--parancs").returncode == 0
    allapot = home / "Library" / "Application Support" / "Strings"
    allapot.mkdir(parents=True, exist_ok=True)
    (allapot / "kulcs").write_text("ab" * 32)
    valasztott = home / "Sajat-adat"
    valasztott.mkdir()
    (valasztott / "tabla.json").write_text("{}")
    (allapot / "mappa.json").write_text('{"aktiv": "%s"}\n' % valasztott)
    p = futtat(repo, env, "--szaraz", szkript="uninstall.sh")
    assert p.returncode == 0 and (allapot / "kulcs").exists() and (allapot / "mappa.json").exists()     # száraz: semmi nem törlődik
    assert "kulcs" in p.stdout and "mappa.json" in p.stdout
    p = futtat(repo, env, szkript="uninstall.sh")
    assert p.returncode == 0, p.stderr
    assert not (allapot / "kulcs").exists() and not (allapot / "mappa.json").exists()
    assert (valasztott / "tabla.json").read_text() == "{}" and str(valasztott) in p.stdout            # az adat érintetlen
    # a kulcs-szimlinket nem követi: a link mutatta fájl megmarad, a link nem „közönséges fájl”
    (allapot).mkdir(exist_ok=True)
    cel = home / "idegen.txt"
    cel.write_text("x")
    (allapot / "kulcs").symlink_to(cel)
    assert futtat(repo, env, szkript="uninstall.sh").returncode == 0 and cel.read_text() == "x"


def test_uninstall_idegen_bundlet_nem_torol(kornyezet):
    repo, home, env = kornyezet
    app = home / "Applications" / "Strings.app"
    idegen_bundle(app)
    p = futtat(repo, env, szkript="uninstall.sh")
    assert p.returncode == 0 and "kihagyom" in p.stdout
    assert (app / "Contents" / "jel.txt").exists()


# ------------------------------------------- idegen célú redstring-link érintetlen marad

IDEGEN_CELOK = ["/opt/masik-eszkoz/bin/redstring", "/Users/valaki/.masik/red-string/bin/redstring",
                "/opt/x/Strings.app/Contents/Resources/app/bin/redstring"]


@pytest.mark.parametrize("cel", IDEGEN_CELOK)
def test_idegen_celu_link_nem_iródik_felul(kornyezet, cel):
    repo, home, env = kornyezet
    link = home / ".local" / "bin" / "redstring"
    link.parent.mkdir(parents=True)
    link.symlink_to(cel)
    for args in (("--parancs",), ("--parancs", "--szaraz")):
        p = futtat(repo, env, *args)
        assert p.returncode == 1 and "nem írom felül" in p.stderr, p.stdout + p.stderr
        assert os.readlink(link) == cel
    assert not (home / "Applications").exists(), "hiba esetén az app sem települ"


@pytest.mark.parametrize("cel", IDEGEN_CELOK)
def test_uninstall_idegen_celu_linket_nem_torol(kornyezet, cel):
    repo, home, env = kornyezet
    link = home / ".local" / "bin" / "redstring"
    link.parent.mkdir(parents=True)
    link.symlink_to(cel)
    p = futtat(repo, env, szkript="uninstall.sh")
    assert p.returncode == 0 and "kihagyom" in p.stdout
    assert link.is_symlink() and os.readlink(link) == cel


def test_sajat_link_frissul_es_torlodik(kornyezet):
    repo, home, env = kornyezet
    assert futtat(repo, env, "--parancs").returncode == 0
    assert futtat(repo, env, "--parancs").returncode == 0     # a saját linkre újra ráírhat
    assert futtat(repo, env, szkript="uninstall.sh").returncode == 0
    assert not (home / ".local" / "bin" / "redstring").is_symlink()


# ------------------------------------------- STRINGS_PYTHON felülírás („Homebrew nélkül” mérhető)

def _hamis_python(mappa, kod=0):
    mappa.mkdir(parents=True)
    p = mappa / "python3"
    p.write_text("#!/bin/sh\nexit %d\n" % kod)
    p.chmod(0o755)
    return p


def test_strings_python_felulirja_a_valasztast(kornyezet, tmp_path):
    repo, home, env = kornyezet
    py = _hamis_python(tmp_path / "sajatpy", 0)
    naplo = tmp_path / "naplo.txt"
    p = futtat(repo, env, HAMIS_EPIT_NAPLO=str(naplo), STRINGS_PYTHON=str(py))
    assert p.returncode == 0, p.stderr
    assert "Python: %s" % py in p.stdout
    assert "python3=%s" % py in naplo.read_text()


def test_strings_python_hibas_ut_megall(kornyezet, tmp_path):
    repo, home, env = kornyezet
    for py in (tmp_path / "nincs" / "python3", _hamis_python(tmp_path / "regi", 1)):
        p = futtat(repo, env, STRINGS_PYTHON=str(py))
        assert p.returncode == 1 and "STRINGS_PYTHON" in p.stderr
    assert not (home / "Applications").exists()


def test_a_vegso_ellenorzes_bukasakor_a_regi_app_megmarad(kornyezet):
    """A régi példány csak a végső ellenőrzés után törlődik; ha az elbukik (itt: nincs érvényes aláírás), a régi visszakerül."""
    repo, home, env = kornyezet
    assert futtat(repo, env, HAMIS_VERZIO="regi").returncode == 0
    app = home / "Applications" / "Strings.app"
    p = futtat(repo, env, HAMIS_VERZIO="uj", HAMIS_NEM_ALAIRT="1")
    assert p.returncode == 1 and "a régi visszakerült" in p.stderr, p.stdout + p.stderr
    with open(app / "Contents" / "Info.plist", "rb") as fh:
        assert plistlib.load(fh)["CFBundleShortVersionString"] == "regi"
    assert sorted(x.name for x in app.parent.iterdir()) == ["Strings.app"]


def test_telepites_helye_feljegyezve(kornyezet):
    repo, home, env = kornyezet
    assert futtat(repo, env).returncode == 0
    adat = (home / "Library" / "Application Support" / "Strings" / "telepites.json").read_text()
    assert adat.strip() == '{"app": "%s"}' % (home / "Applications" / "Strings.app")


# ------------------------------------------- az eltávolító: feljegyzett hely, --cel, saját skill, adat

def _skill(home, jelzo=True):
    mappa = home / ".claude" / "skills" / "strings"
    mappa.mkdir(parents=True)
    (mappa / "SKILL.md").write_text("skill")
    if jelzo:
        (mappa / ".strings-telepitette").write_text("strings 1\n")
    return mappa


def test_uninstall_feljegyzett_helyrol_es_a_sajat_skillt_is_leveszi(kornyezet, tmp_path):
    repo, home, env = kornyezet
    app = tmp_path / "egyedi" / "Strings.app"                 # sem ~/Applications, sem /Applications, és nem a --cel-t adjuk meg
    app.parent.mkdir()
    (home / "Library" / "Application Support" / "Strings").mkdir(parents=True)
    assert futtat(repo, env).returncode == 0
    shutil.move(str(home / "Applications" / "Strings.app"), str(app))
    (home / "Library" / "Application Support" / "Strings" / "telepites.json").write_text('{"app": "%s"}\n' % app)
    (home / ".local" / "bin").mkdir(parents=True)
    os.symlink(app / "Contents" / "Resources" / "app" / "bin" / "redstring", home / ".local" / "bin" / "redstring")
    skill = _skill(home)
    p = futtat(repo, env, szkript="uninstall.sh")
    assert p.returncode == 0, p.stdout + p.stderr
    assert not app.exists() and not skill.exists() and not (home / ".local" / "bin" / "redstring").is_symlink()
    assert not (home / "Library" / "Application Support" / "Strings" / "telepites.json").exists()


def test_uninstall_cel_kapcsolo_es_idegen_skill_marad(kornyezet, tmp_path):
    repo, home, env = kornyezet
    app = tmp_path / "masik" / "Strings.app"
    app.parent.mkdir()
    assert futtat(repo, env).returncode == 0
    shutil.move(str(home / "Applications" / "Strings.app"), str(app))
    skill = _skill(home, jelzo=False)                          # nem a Strings telepítette
    p = futtat(repo, env, "--cel", str(app.parent), szkript="uninstall.sh")
    assert p.returncode == 0, p.stdout + p.stderr
    assert not app.exists() and (skill / "SKILL.md").read_text() == "skill" and "kihagyom" in p.stdout


def test_uninstall_adat_csak_kapcsolora_es_csak_az_alap_mappa(kornyezet):
    repo, home, env = kornyezet
    adat = home / "RedString"
    (adat / "tablak").mkdir(parents=True)
    (adat / "tablak" / "fo.json").write_text("{}")
    assert futtat(repo, env, szkript="uninstall.sh").returncode == 0
    assert (adat / "tablak" / "fo.json").exists(), "kapcsoló nélkül az adat érintetlen"
    p = futtat(repo, env, "--adat-torol", "--szaraz", szkript="uninstall.sh")
    assert p.returncode == 0 and (adat / "tablak" / "fo.json").exists()
    p = futtat(repo, env, "--adat-torol", "--igen", szkript="uninstall.sh")
    assert p.returncode == 0 and not adat.exists(), p.stdout + p.stderr
    egyedi = home / "masik-adat"
    (egyedi / "tablak").mkdir(parents=True)
    p = futtat(repo, dict(env, REDSTRING_MAPPA=str(egyedi)), "--adat-torol", "--igen", szkript="uninstall.sh")
    assert egyedi.exists() and "nem az alap mappában" in p.stdout


def test_uninstall_a_bundlebol_futtatva_is_vegigmegy(kornyezet):
    """A bootstrap-pel telepítőnek nincs klónja: az eltávolító a bundle-ben van, és saját magát is törölve is végigfut."""
    repo, home, env = kornyezet
    assert futtat(repo, env).returncode == 0
    app = home / "Applications" / "Strings.app"
    belso = app / "Contents" / "Resources" / "uninstall.sh"
    shutil.copy(repo / "uninstall.sh", belso)
    p = subprocess.run(["bash", str(belso)], capture_output=True, text=True, env=env, timeout=60)
    assert p.returncode == 0 and not app.exists() and "törölve" in p.stdout and "az adatod érintetlen" in p.stdout, p.stdout + p.stderr


def test_uninstall_a_frissites_maradekat_is_leveszi(kornyezet):
    """A frissítő letöltött csomagja (frissites/) és állapota (frissites.json) az app állapota — leveszi; szimlinket nem követ."""
    repo, home, env = kornyezet
    assert futtat(repo, env, "--parancs").returncode == 0
    allapot = home / "Library" / "Application Support" / "Strings"
    (allapot / "frissites" / "9.9.9.9").mkdir(parents=True, exist_ok=True)
    (allapot / "frissites" / "9.9.9.9" / "Strings-9.9.9.9-macos.zip").write_bytes(b"x" * 10)
    (allapot / "frissites" / "naplo.txt").write_text("=== napló ===\n")
    (allapot / "frissites.json").write_text('{"auto": true}\n')
    p = futtat(repo, env, "--szaraz", szkript="uninstall.sh")
    assert p.returncode == 0 and (allapot / "frissites").is_dir() and (allapot / "frissites.json").exists()
    p = futtat(repo, env, szkript="uninstall.sh")
    assert p.returncode == 0, p.stderr
    assert not (allapot / "frissites").exists() and not (allapot / "frissites.json").exists()
    # szimlinkelt frissites/ mappa: a link célja érintetlen marad
    cel = home / "idegen-mappa"
    cel.mkdir()
    (cel / "x.txt").write_text("x")
    allapot.mkdir(parents=True, exist_ok=True)
    (allapot / "frissites").symlink_to(cel)
    assert futtat(repo, env, szkript="uninstall.sh").returncode == 0 and (cel / "x.txt").read_text() == "x"
