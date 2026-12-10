"""bootstrap.sh próbája: hamis (de valódi bundle-szerkezetű, ad-hoc aláírt) Strings.app, --helyi mappa és helyi HTTP-kiszolgáló.
Ideiglenes HOME / cél / szabad port — a valódi gépet nem érinti (STRINGS_PORT: soha nem a valódi 89xx port)."""
import hashlib
import http.server
import json
import os
import plistlib
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

GYOKER = Path(__file__).resolve().parents[1]
AZONOSITO = "app.stringsboard.Strings"
VERZIO = "9.9.9"
ZIPNEV = "Strings-%s-macos.zip" % VERZIO

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="ditto / codesign: csak macOS")

# Az `.app/Contents/MacOS/` alatti program tényleges indítása (egy módosított, ad-hoc aláírt bundle) a gazdán „sérült” ablakot dob:
# az ilyen teszt alapból kimarad; az ágat a hamis `ps` / `lsof` tesztek fedik. Kizárólag kifejezett kéréssel fut (a VM-próbában).
GAZDA_INDITAS = pytest.mark.skipif(
    os.environ.get("STRINGS_GAZDA_INDITAS") != "1",
    reason="valódi .app alatti bináris indítása: csak STRINGS_GAZDA_INDITAS=1 mellett (a gazdán „sérült” ablakot dobna)")


def szabad_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def bundle_keszit(hova, azon=AZONOSITO, jel="uj"):
    app = hova / "Strings.app"
    c = app / "Contents"
    (c / "MacOS").mkdir(parents=True)
    (c / "Resources" / "app" / "bin").mkdir(parents=True)
    (c / "MacOS" / "Strings").write_text("#!/bin/sh\nexit 0\n")
    (c / "MacOS" / "Strings").chmod(0o755)
    (c / "Resources" / "jel.txt").write_text(jel)
    r = c / "Resources" / "app" / "bin" / "redstring"
    r.write_text('#!/bin/sh\nif [ "$1" = parancs-telepites ]; then mkdir -p "$HOME/.local/bin"; '
                 'ln -sf "$0" "$HOME/.local/bin/redstring"; echo link; fi\n')
    r.chmod(0o755)
    with open(c / "Info.plist", "wb") as fh:
        plistlib.dump({"CFBundleIdentifier": azon, "CFBundleExecutable": "Strings",
                       "CFBundleShortVersionString": VERZIO}, fh)
    subprocess.run(["codesign", "--force", "--deep", "-s", "-", str(app)], check=True, capture_output=True)
    return app


def kiadas_keszit(mappa, jel="uj", hibas_hash=False):
    mappa.mkdir(parents=True, exist_ok=True)
    src = mappa.parent / ("src-" + mappa.name)
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir()
    app = bundle_keszit(src, jel=jel)
    zip_ = mappa / ZIPNEV
    zip_.unlink(missing_ok=True)
    subprocess.run(["ditto", "-c", "-k", "--keepParent", str(app), str(zip_)], check=True)
    h = hashlib.sha256(zip_.read_bytes()).hexdigest()
    if hibas_hash:
        h = "0" * 64
    shutil.copy(GYOKER / "bootstrap.sh", mappa / "bootstrap.sh")
    (mappa / "SHA256SUMS").write_text("%s  %s\n%s  bootstrap.sh\n" % (
        h, ZIPNEV, hashlib.sha256((mappa / "bootstrap.sh").read_bytes()).hexdigest()))
    return mappa


@pytest.fixture
def k(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    cel = tmp_path / "cel"
    cel.mkdir()
    env = dict(os.environ, HOME=str(home), TMPDIR=str(tmp_path), STRINGS_PORT=str(szabad_port()))
    for n in ("STRINGS_ALAP_URL", "REDSTRING_MAPPA"):
        env.pop(n, None)
    return tmp_path, home, cel, env


def futtat(env, *args, szkript=None, **extra):
    return subprocess.run(["bash", str(szkript or GYOKER / "bootstrap.sh"), *args], capture_output=True, text=True,
                          env=dict(env, **extra), timeout=120, stdin=subprocess.DEVNULL)


def azonosito(app):
    with open(app / "Contents" / "Info.plist", "rb") as fh:
        return plistlib.load(fh)["CFBundleIdentifier"]


def van_karanten(app):
    p = subprocess.run(["xattr", "-rl", str(app)], capture_output=True, text=True)
    return "com.apple.quarantine" in p.stdout


def ideiglenes_maradt(tmp_path):
    return [p.name for p in tmp_path.iterdir() if p.name.startswith("strings-bootstrap.")]


def test_helyi_telepites_sikeres(k):
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki")
    p = futtat(env, "--helyi", str(ki), "--cel", str(cel), "--nem-indit")
    assert p.returncode == 0, p.stdout + p.stderr
    app = cel / "Strings.app"
    assert azonosito(app) == AZONOSITO
    assert (app / "Contents" / "Resources" / "jel.txt").read_text() == "uj"
    assert subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)]).returncode == 0
    assert not van_karanten(app)
    assert p.stdout.strip().splitlines()[-1] == "✅ Strings %s telepítve: %s" % (VERZIO, app.resolve())
    assert not (home / "RedString").exists() and not (home / ".local").exists(), "az adatmappához / parancshoz nem nyúl"
    assert ideiglenes_maradt(tmp) == [], "az ideiglenes mappa letakarítva"
    assert [p.name for p in cel.iterdir()] == ["Strings.app"], "nem marad átmeneti fájl a célmappában"


def test_karantenes_csomag_tiszta_lesz(k):
    """Biztonsági háló: ha a bootstrapet böngészővel töltötték, és a zip kicsomagolása karantént hagyna, a telepített tiszta."""
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki")
    p = futtat(env, "--helyi", str(ki), "--cel", str(cel), "--nem-indit")
    assert p.returncode == 0, p.stderr
    app = cel / "Strings.app"
    subprocess.run(["xattr", "-w", "com.apple.quarantine", "0081;00000000;Safari;", str(app)], check=True)
    assert van_karanten(app)                         # pozitív kontroll: a mérés tényleg látja a karantént
    p = futtat(env, "--helyi", str(ki), "--cel", str(cel), "--nem-indit")
    assert p.returncode == 0, p.stderr
    assert not van_karanten(app)


def test_hash_elteres_nincs_telepites(k):
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki", hibas_hash=True)  # pozitív kontroll a hash-ágra: a rossz hash PIROS
    p = futtat(env, "--helyi", str(ki), "--cel", str(cel), "--nem-indit")
    assert p.returncode == 70, p.stdout + p.stderr
    assert "nem egyezik" in p.stderr and "✅" not in p.stdout
    assert list(cel.iterdir()) == []
    assert ideiglenes_maradt(tmp) == []


def test_hash_elteres_nem_rontja_a_meglevot(k):
    tmp, home, cel, env = k
    ok = kiadas_keszit(tmp / "ok", jel="regi")
    assert futtat(env, "--helyi", str(ok), "--cel", str(cel), "--nem-indit").returncode == 0
    rossz = kiadas_keszit(tmp / "rossz", jel="uj", hibas_hash=True)
    p = futtat(env, "--helyi", str(rossz), "--cel", str(cel), "--nem-indit")
    assert p.returncode == 70
    assert (cel / "Strings.app" / "Contents" / "Resources" / "jel.txt").read_text() == "regi"


def test_idegen_bundle_a_celon_megall(k):
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki")
    idegen = bundle_keszit(cel / "x", azon="com.masik.valami", jel="sajat")
    shutil.move(str(idegen), str(cel / "Strings.app"))
    p = futtat(env, "--helyi", str(ki), "--cel", str(cel), "--nem-indit")
    assert p.returncode == 1 and "másik app" in p.stderr, p.stdout + p.stderr
    assert (cel / "Strings.app" / "Contents" / "Resources" / "jel.txt").read_text() == "sajat"
    assert "✅" not in p.stdout


class HamisEgeszseg:
    """Hamis szerver a felhasználónkénti porton: /api/egeszseg a mostani, kulcs nélküli minimális válasszal (csak `app`)."""
    def __init__(self, port, app="red-string"):
        torzs = json.dumps({"app": app}).encode()

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(torzs)

            def log_message(self, *a):
                pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
        self.t = threading.Thread(target=self.srv.serve_forever, daemon=True)

    def __enter__(self):
        self.t.start()
        return self

    def __exit__(self, *a):
        self.srv.shutdown()
        self.srv.server_close()


def _futo_alvo(tmp, cel, env):
    """Telepített régi példány + a bundle `Contents/MacOS/Strings` helyén egy apró, helyben fordított, ad-hoc aláírt `sleep`-program
    (az Apple-binárisok másolata arm64e-n azonnal leáll; érvénytelen aláírású bináris nem indul). Visszaadja a futtatható fájl útját."""
    if not os.path.exists("/usr/bin/clang"):
        pytest.skip("nincs /usr/bin/clang")
    ok = kiadas_keszit(tmp / "regi", jel="regi")
    assert futtat(env, "--helyi", str(ok), "--cel", str(cel), "--nem-indit").returncode == 0
    exe = cel / "Strings.app" / "Contents" / "MacOS" / "Strings"
    exe.parent.mkdir(parents=True, exist_ok=True)
    (tmp / "alvo.c").write_text("#include <unistd.h>\nint main(void){sleep(60);return 0;}\n")
    if exe.exists() or exe.is_symlink():
        exe.unlink()                              # új inode: a meglévő fájlba fordítás érvénytelen aláírást adna (a rendszer SIGKILL-lel öli)
    assert subprocess.run(["/usr/bin/clang", "-o", str(exe), str(tmp / "alvo.c")], capture_output=True).returncode == 0
    assert subprocess.run(["/usr/bin/codesign", "-s", "-", "--force", str(exe)], capture_output=True).returncode == 0   # ad-hoc (újra)aláírás
    assert subprocess.run(["/usr/bin/codesign", "--verify", str(exe)], capture_output=True).returncode == 0   # csak érvényes aláírású bináris indul
    return exe


def _ps_comm_var(var):
    for _ in range(50):                           # megvárjuk, hogy a folyamatlistában látszik
        if var in subprocess.run(["ps", "-axo", "comm="], capture_output=True, text=True).stdout.splitlines():
            return True
        time.sleep(0.1)
    return False


@GAZDA_INDITAS
def test_futo_peldany_megall(k):
    """A cél-app saját futtatható fájlja fut (abszolút úton indítva): a telepítő megáll, a régi marad."""
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki", jel="uj")
    exe = _futo_alvo(tmp, cel, env)
    proc = subprocess.Popen([str(exe)])
    try:
        _ps_comm_var(str(exe))
        p = futtat(env, "--helyi", str(ki), "--cel", str(cel), "--nem-indit")
        assert p.returncode == 1 and "fut" in p.stderr, p.stdout + p.stderr
        assert (cel / "Strings.app" / "Contents" / "Resources" / "jel.txt").read_text() == "regi"
    finally:
        proc.kill()
        proc.wait()
    p = futtat(env, "--helyi", str(ki), "--cel", str(cel), "--nem-indit")      # pozitív kontroll: a futó folyamat nélkül frissít
    assert p.returncode == 0, p.stdout + p.stderr


@GAZDA_INDITAS
def test_relativan_inditott_futo_peldany_is_megall(k):
    """A `ps` a relatívan indított (`./Strings`) folyamatot `./Strings`-ként mutatja — a döntés a végrehajtható fájlon múlik, nem az argv-n."""
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki", jel="uj")
    exe = _futo_alvo(tmp, cel, env)
    proc = subprocess.Popen(["./Strings"], cwd=str(exe.parent))
    try:
        assert _ps_comm_var("./Strings"), "a próba előfeltétele: a ps relatív nevet mutat"
        p = futtat(env, "--helyi", str(ki), "--cel", str(cel), "--nem-indit")
        assert p.returncode == 1 and "fut" in p.stderr and "✅" not in p.stdout, p.stdout + p.stderr
        assert (cel / "Strings.app" / "Contents" / "Resources" / "jel.txt").read_text() == "regi"
    finally:
        proc.kill()
        proc.wait()
    p = futtat(env, "--helyi", str(ki), "--cel", str(cel), "--nem-indit")      # pozitív kontroll: futó folyamat nélkül frissít
    assert p.returncode == 0, p.stdout + p.stderr


def _hamis_eszkoz(tmp, nev, torzs):
    d = tmp / "hamis-bin"
    d.mkdir(exist_ok=True)
    (d / nev).write_text("#!/bin/sh\n" + torzs + "\n")
    (d / nev).chmod(0o755)
    return d


@pytest.mark.parametrize("nev,torzs", (
    ("ps", "exit 1"),                                          # hibás ps
    ("ps", "exit 0"),                                          # üres kimenet: mindig van folyamat, tehát hibás
    ("lsof", "exit 2"),                                        # hibás lsof
    ("lsof", "echo lsof: baj >&2; exit 127"),
), ids=("ps-hiba", "ps-ures", "lsof-hiba", "lsof-127"))
def test_hibas_eszkoz_fail_closed_nem_cserel(k, nev, torzs):
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki", jel="uj")
    ok = kiadas_keszit(tmp / "regi", jel="regi")
    assert futtat(env, "--helyi", str(ok), "--cel", str(cel), "--nem-indit").returncode == 0
    d = _hamis_eszkoz(tmp, nev, torzs)
    p = futtat(dict(env, PATH=str(d) + os.pathsep + env["PATH"]), "--helyi", str(ki), "--cel", str(cel), "--nem-indit")
    assert p.returncode == 1 and "nem tudom megállapítani" in p.stderr.lower() and "✅" not in p.stdout, p.stdout + p.stderr
    assert (cel / "Strings.app" / "Contents" / "Resources" / "jel.txt").read_text() == "regi"     # a régi érintetlen
    p = futtat(env, "--helyi", str(ki), "--cel", str(cel), "--nem-indit")      # pozitív kontroll: ép eszközökkel frissít
    assert p.returncode == 0, p.stdout + p.stderr


def test_masik_fiok_folyamata_a_folyamatlistabol(k):
    """Hamis `ps`: más fiók (uid 0) abszolút úton indított cél-példánya megállít; a relatív `Strings` neve nem azonosítható → megáll
    (fail-closed); a SAJÁT fiók relatív neve az lsof dönt (nincs ilyen fájlt használó folyamat → telepít); másik út nem akadály."""
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki", jel="uj")
    ok = kiadas_keszit(tmp / "regi", jel="regi")
    assert futtat(env, "--helyi", str(ok), "--cel", str(cel), "--nem-indit").returncode == 0
    exe = (cel / "Strings.app" / "Contents" / "MacOS" / "Strings").resolve()
    en = os.getuid()

    def fut_ps(sor):
        d = _hamis_eszkoz(tmp, "ps", "echo '%s'" % sor)
        return futtat(dict(env, PATH=str(d) + os.pathsep + env["PATH"]), "--helyi", str(ki), "--cel", str(cel), "--nem-indit")

    p = fut_ps("4242 0 %s" % exe)                                     # más fiók, abszolút út
    assert p.returncode == 1 and "fut" in p.stderr and "nem tudom" not in p.stderr.lower(), p.stdout + p.stderr
    p = fut_ps("4242 0 ./Strings")                                    # más fiók, relatív: nem azonosítható
    assert p.returncode == 1 and "másik fiók" in p.stderr, p.stdout + p.stderr
    assert (cel / "Strings.app" / "Contents" / "Resources" / "jel.txt").read_text() == "regi"
    masik = bundle_keszit(tmp / "masik-telepites", jel="masik")                   # LÉTEZŐ, másik fájl: nem akadály (dev+inode eltér)
    p = fut_ps("4242 0 %s" % (masik / "Contents" / "MacOS" / "Strings"))
    assert p.returncode == 0, p.stdout + p.stderr
    assert futtat(env, "--helyi", str(ok), "--cel", str(cel), "--nem-indit").returncode == 0     # vissza a régire
    p = fut_ps("4242 %d ./Strings" % en)                              # saját fiók relatív neve: az lsof dönt, nem használja ezt a fájlt
    assert p.returncode == 0, p.stdout + p.stderr


def test_egeszseg_valasz_onmagaban_nem_akadaly(k):
    """A porton válaszoló (akár másik fiók) `{"app": "red-string"}` példány NEM akadály: HTTP alapján nem döntünk, nincs uid a válaszban."""
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki")
    with HamisEgeszseg(int(env["STRINGS_PORT"])):
        p = futtat(env, "--helyi", str(ki), "--cel", str(cel), "--nem-indit")
    assert p.returncode == 0, p.stdout + p.stderr


def test_ujrafuttatas_frissit(k):
    tmp, home, cel, env = k
    assert futtat(env, "--helyi", str(kiadas_keszit(tmp / "a", jel="regi")), "--cel", str(cel), "--nem-indit").returncode == 0
    p = futtat(env, "--helyi", str(kiadas_keszit(tmp / "b", jel="uj")), "--cel", str(cel), "--nem-indit")
    assert p.returncode == 0, p.stdout + p.stderr
    assert (cel / "Strings.app" / "Contents" / "Resources" / "jel.txt").read_text() == "uj"
    assert [x.name for x in cel.iterdir()] == ["Strings.app"]
    p = futtat(env, "--helyi", str(tmp / "b"), "--cel", str(cel), "--nem-indit")   # ugyanaz még egyszer: nem rontja el
    assert p.returncode == 0 and "✅" in p.stdout


def test_felulirás_nelkul_a_valodi_cimet_hasznalja(k):
    """Nincs helyőrző-ág: STRINGS_ALAP_URL nélkül a valódi GitHub-címre megy (itt egy hamis `curl` rögzíti a kérést)."""
    tmp, home, cel, env = k
    bin_ = tmp / "hamisbin"
    bin_.mkdir()
    naplo = tmp / "curl.log"
    (bin_ / "curl").write_text('#!/bin/sh\necho "$*" >> "' + str(naplo) + '"\nexit 22\n')
    (bin_ / "curl").chmod(0o755)
    p = futtat(dict(env, PATH=str(bin_) + os.pathsep + env["PATH"]), "--cel", str(cel), "--nem-indit")
    assert p.returncode == 75, p.stdout + p.stderr                    # a letöltés hibája, nem használati hiba
    assert "https://github.com/nagytam94/strings/releases/latest/download/SHA256SUMS" in naplo.read_text()
    assert "--proto =https --tlsv1.2" in naplo.read_text()           # https-címre csak https + TLS 1.2
    assert list(cel.iterdir()) == []


def test_megszakadt_futas_maradekat_takaritja(k):
    tmp, home, cel, env = k
    (cel / ".Strings.uj.99999991" / "Contents").mkdir(parents=True)     # halott pid-ek (nem futó folyamatok)
    shutil.move(str(bundle_keszit(tmp / "r", jel="regi")), str(cel / ".Strings.regi.99999992"))
    elo = subprocess.Popen(["sleep", "30"])                         # élő pid: a párhuzamos futás munkamappája marad
    try:
        (cel / (".Strings.uj.%d" % elo.pid)).mkdir()
        (cel / ".Strings.uj.nem-pid").mkdir()                       # nem a saját minta: nem nyúlunk hozzá
        (cel / "mas-app").mkdir()
        p = futtat(env, "--helyi", str(kiadas_keszit(tmp / "ki")), "--cel", str(cel), "--nem-indit")
        assert p.returncode == 0, p.stdout + p.stderr
    finally:
        elo.kill()
        elo.wait()
    # a halott `regi` (nem volt Strings.app) a helyére került, majd az új telepítés felülírta; az `uj` maradék törölve
    assert sorted(x.name for x in cel.iterdir()) == sorted(["Strings.app", ".Strings.uj.%d" % elo.pid, ".Strings.uj.nem-pid", "mas-app"])


def test_http_kiszolgalobol_es_parancs(k):
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki")
    port = szabad_port()
    proc = subprocess.Popen([sys.executable, "-I", "-m", "http.server", str(port), "--bind", "127.0.0.1", "-d", str(ki)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        url = "http://127.0.0.1:%d" % port
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                import time
                time.sleep(0.1)
        # a valódi egysoros forma: a szkript a szabványos bemeneten érkezik
        sh = subprocess.run("curl -fsSL %s/bootstrap.sh | bash -s -- --parancs --nem-indit --cel %s" % (url, cel),
                            shell=True, capture_output=True, text=True, env=dict(env, STRINGS_ALAP_URL=url), timeout=120)
        assert sh.returncode == 0, sh.stdout + sh.stderr
        assert sh.stdout.strip().splitlines()[-1].startswith("✅ Strings %s telepítve" % VERZIO)
        assert (home / ".local" / "bin" / "redstring").is_symlink()
        assert not van_karanten(cel / "Strings.app")
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_hash_elteres_http_is_piros(k):
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki", hibas_hash=True)
    port = szabad_port()
    proc = subprocess.Popen([sys.executable, "-I", "-m", "http.server", str(port), "--bind", "127.0.0.1", "-d", str(ki)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        import time
        time.sleep(1)
        p = futtat(env, "--nem-indit", "--cel", str(cel), szkript=ki / "bootstrap.sh",
                   STRINGS_ALAP_URL="http://127.0.0.1:%d" % port)
        assert p.returncode == 70 and list(cel.iterdir()) == []
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_hianyzo_csomag_letoltesi_hiba(k):
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki")
    (ki / ZIPNEV).unlink()
    p = futtat(env, "--helyi", str(ki), "--cel", str(cel), "--nem-indit")
    assert p.returncode == 75 and "✅" not in p.stdout and list(cel.iterdir()) == []


def test_help_pipe_bol_is_mukodik(k):
    """`curl … | bash -s -- --help` — nincs szkript-fájl, a súgó a szkriptbe égetve van."""
    tmp, home, cel, env = k
    p = subprocess.run(["bash", "-s", "--", "--help"], input=(GYOKER / "bootstrap.sh").read_text(), capture_output=True, text=True,
                       env=env, timeout=30)
    assert p.returncode == 0 and "--cel <mappa>" in p.stdout and "sed:" not in p.stderr, p.stdout + p.stderr


def test_telepites_helye_feljegyezve(k):
    tmp, home, cel, env = k
    p = futtat(env, "--helyi", str(kiadas_keszit(tmp / "ki")), "--cel", str(cel), "--nem-indit")
    assert p.returncode == 0, p.stdout + p.stderr
    adat = json.loads((home / "Library" / "Application Support" / "Strings" / "telepites.json").read_text())
    assert adat == {"app": str((cel / "Strings.app").resolve())}


def test_a_vegso_ellenorzes_bukasakor_a_regi_visszakerul(k):
    """A régi példányt csak a végső ellenőrzés után töröljük; ha az elbukik, a régi visszakerül."""
    tmp, home, cel, env = k
    assert futtat(env, "--helyi", str(kiadas_keszit(tmp / "ki1", jel="regi")), "--cel", str(cel), "--nem-indit").returncode == 0
    bin_ = tmp / "bin"
    bin_.mkdir()
    szamlalo = tmp / "szamlalo"
    # hamis codesign: az első hívás (a kicsomagolt csomag ellenőrzése) átmegy, a további (a helyén végzett végső ellenőrzés) elbukik
    (bin_ / "codesign").write_text('#!/bin/bash\necho x >> "%s"\n[ "$(wc -l < "%s")" -le 1 ]\n' % (szamlalo, szamlalo))
    (bin_ / "codesign").chmod(0o755)
    p = futtat(dict(env, PATH=str(bin_) + os.pathsep + env["PATH"]), "--helyi", str(kiadas_keszit(tmp / "ki2", jel="uj")),
               "--cel", str(cel), "--nem-indit")
    assert p.returncode == 70 and "a régi visszakerült" in p.stderr, p.stdout + p.stderr
    assert (cel / "Strings.app" / "Contents" / "Resources" / "jel.txt").read_text() == "regi"
    assert sorted(x.name for x in cel.iterdir()) == ["Strings.app"], "nem maradhat átmeneti példány"


def test_maradek_takarito_idegen_pid_es_idegen_azonosito(k):
    """Más fiók folyamatának pid-jéhez (pid 1: root) tartozó maradékhoz nem nyúl; nem Strings-azonosítójú „régit” nem rak vissza."""
    tmp, home, cel, env = k
    (cel / ".Strings.uj.1").mkdir()                                   # pid 1 él és nem a miénk
    shutil.move(str(bundle_keszit(tmp / "r", azon="com.pelda.Masik")), str(cel / ".Strings.regi.99999993"))   # halott pid, idegen azonosító
    p = futtat(env, "--helyi", str(kiadas_keszit(tmp / "ki")), "--cel", str(cel), "--nem-indit")
    assert p.returncode == 0, p.stdout + p.stderr
    nevek = sorted(x.name for x in cel.iterdir())
    assert ".Strings.uj.1" in nevek and ".Strings.regi.99999993" in nevek and "Strings.app" in nevek
    assert azonosito(cel / "Strings.app") == AZONOSITO
 # ---------------------------------------------------------------------------------- (hamis ps / lsof)
# Semmilyen .app alatti programot nem indítanak: a `ps` / `lsof` hamis szkript, a bundle-ök csak fájlok.

def _telepitett(k, jel="regi"):
    tmp, home, cel, env = k
    ok = kiadas_keszit(tmp / ("elozo-" + jel), jel=jel)
    assert futtat(env, "--helyi", str(ok), "--cel", str(cel), "--nem-indit").returncode == 0
    return cel / "Strings.app" / "Contents" / "MacOS" / "Strings"


def _hamis_ps(tmp, sorok):
    """Hamis `ps -axo …` (a többi hívás — pl. `ps -p <pid>` — a valódi `/bin/ps`-re megy)."""
    return _hamis_eszkoz(tmp, "ps", 'if [ "$1" = -axo ]; then cat <<\'PS_VEGE\'\n%s\nPS_VEGE\nelse exec /bin/ps "$@"; fi' % sorok)


def _env_hamissal(env, d):
    return dict(env, PATH=str(d) + os.pathsep + env["PATH"])


def _frissit(k, ki, env):
    tmp, home, cel, _ = k
    return futtat(env, "--helyi", str(ki), "--cel", str(cel), "--nem-indit")


def _jel(cel):
    return (cel / "Strings.app" / "Contents" / "Resources" / "jel.txt").read_text()


def test_lsof_rc1_diagnosztikaval_fail_closed(k):
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki", jel="uj")
    _telepitett(k)
    d = _hamis_eszkoz(tmp, "lsof", "echo 'lsof: WARNING: can not stat() file system /x' >&2; exit 1")
    p = _frissit(k, ki, _env_hamissal(env, d))
    assert p.returncode == 1 and "nem tudom megállapítani" in p.stderr.lower() and "diagnosztik" in p.stderr, p.stdout + p.stderr
    assert _jel(cel) == "regi" and "✅" not in p.stdout
    d = _hamis_eszkoz(tmp, "lsof", "exit 1")                                   # pozitív kontroll: rc=1 + üres stderr = nincs találat
    p = _frissit(k, ki, _env_hamissal(env, d))
    assert p.returncode == 0 and _jel(cel) == "uj", p.stdout + p.stderr


def test_lsof_rc2_es_tobb_fail_closed(k):
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki", jel="uj")
    _telepitett(k)
    for torzs in ("exit 2", "echo hiba >&2; exit 2", "exit 127"):
        p = _frissit(k, ki, _env_hamissal(env, _hamis_eszkoz(tmp, "lsof", torzs)))
        assert p.returncode == 1 and "nem tudom megállapítani" in p.stderr.lower() and _jel(cel) == "regi", torzs + p.stdout + p.stderr


def test_szimlinken_at_ugyanaz_a_fajl_felismerheto(k):
    """A `ps` útja SZÖVEGESEN más (szimlinkes mappán át), de ugyanaz a fájl (dev + inode): a futó példány felismerendő."""
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki", jel="uj")
    exe = _telepitett(k)
    (tmp / "alias").symlink_to(cel, target_is_directory=True)
    ps_ut = tmp / "alias" / "Strings.app" / "Contents" / "MacOS" / "Strings"
    assert os.path.samefile(ps_ut, exe) and str(ps_ut) != str(exe)
    d = _hamis_ps(tmp, "4242 0 %s" % ps_ut)
    p = _frissit(k, ki, _env_hamissal(env, d))
    assert p.returncode == 1 and "fut" in p.stderr and "nem tudom" not in p.stderr.lower(), p.stdout + p.stderr
    assert _jel(cel) == "regi" and "✅" not in p.stdout


def test_kis_nagybetu_kulonbseg_is_ugyanaz_a_fajl(k):
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki", jel="uj")
    exe = _telepitett(k)
    kisbetus = Path(str(exe).lower().replace("/strings.app/contents/macos/strings", "/STRINGS.APP/Contents/macos/strings"))
    if not os.path.exists(kisbetus) or not os.path.samefile(kisbetus, exe):
        pytest.skip("a kötet kis-nagybetű-érzékeny: a más írásmódú út más fájl")
    d = _hamis_ps(tmp, "4242 0 %s" % kisbetus)
    p = _frissit(k, ki, _env_hamissal(env, d))
    assert p.returncode == 1 and "fut" in p.stderr and _jel(cel) == "regi", p.stdout + p.stderr


def test_nem_vizsgalhato_ut_fail_closed_masik_letezo_fajl_nem_akadaly(k):
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki", jel="uj")
    _telepitett(k)
    nincs = tmp / "nincs-ilyen" / "Strings.app" / "Contents" / "MacOS" / "Strings"
    p = _frissit(k, ki, _env_hamissal(env, _hamis_ps(tmp, "4242 0 %s" % nincs)))
    assert p.returncode == 1 and "nem tudom megállapítani" in p.stderr.lower() and "stat" in p.stderr, p.stdout + p.stderr
    assert _jel(cel) == "regi"
    masik = bundle_keszit(tmp / "masik", jel="masik")
    p = _frissit(k, ki, _env_hamissal(env, _hamis_ps(tmp, "4242 0 %s" % (masik / "Contents" / "MacOS" / "Strings"))))
    assert p.returncode == 0 and _jel(cel) == "uj", p.stdout + p.stderr          # pozitív kontroll: másik, létező fájl nem akadály


def test_a_csere_elott_ujra_ellenoriz(k):
    """A kicsomagolás / másolás ALATT elindult példány: az első ellenőrzés még tiszta, a második (közvetlenül a csere előtt) már nem."""
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki", jel="uj")
    exe = _telepitett(k)
    szamlalo = tmp / "ps-szamlalo"
    torzs = ('if [ "$1" = -axo ]; then\n'
             '  n=$(cat "%s" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "%s"\n'
             '  echo "1 0 /sbin/launchd"\n'
             '  [ "$n" -lt 2 ] || echo "4242 0 %s"\n'
             'else exec /bin/ps "$@"; fi' % (szamlalo, szamlalo, exe))
    d = _hamis_eszkoz(tmp, "ps", torzs)
    p = _frissit(k, ki, _env_hamissal(env, d))
    assert szamlalo.read_text().strip() == "2", "a második futás-ellenőrzés nem történt meg"
    assert p.returncode == 1 and "fut" in p.stderr and "✅" not in p.stdout, p.stdout + p.stderr
    assert _jel(cel) == "regi"                                                    # a régi érintetlen
    assert not [x.name for x in cel.iterdir() if x.name.startswith(".Strings.")]   # az ideiglenes másolat sem marad
    assert not ideiglenes_maradt(tmp)
    szamlalo.unlink()
    p = _frissit(k, ki, env)                                                      # pozitív kontroll: valódi eszközökkel frissít
    assert p.returncode == 0 and _jel(cel) == "uj", p.stdout + p.stderr


def test_a_regi_maradek_nem_torlodik_ha_a_futas_miatt_megall(k):
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki", jel="uj")
    exe = _telepitett(k)
    halott = 4000000                                                              # nem létező pid: a maradék gazdátlan
    maradek = cel / (".Strings.regi.%d" % halott)
    shutil.copytree(cel / "Strings.app", maradek, symlinks=True)
    uj_maradek = cel / (".Strings.uj.%d" % halott)
    uj_maradek.mkdir()
    p = _frissit(k, ki, _env_hamissal(env, _hamis_ps(tmp, "4242 0 %s" % exe)))
    assert p.returncode == 1 and "fut" in p.stderr, p.stdout + p.stderr
    assert maradek.is_dir() and uj_maradek.is_dir(), "a megállás előtt takarított"
    assert _jel(cel) == "regi"
    p = _frissit(k, ki, env)                                                      # pozitív kontroll: futás nélkül a maradék takarítódik
    assert p.returncode == 0, p.stdout + p.stderr
    assert not maradek.exists() and not uj_maradek.exists()
 # ------------------------------------------------------------------------------------------------ (a gazda-gát)

def test_a_gat_megtagadja_az_app_alatti_inditast(tmp_path):
    """Az autouse gát (conftest) az `.app/Contents/MacOS/` alatti program indítását megtagadja — a fájl nem is létezik, tehát ha a
    gát hiányozna, `FileNotFoundError` jönne (nem `GazdaIndulasTiltva`): ez a mérő piros/zöld ága. Semmi nem indul."""
    if os.environ.get("STRINGS_GAZDA_INDITAS") == "1":
        pytest.skip("a gát ki van kapcsolva (STRINGS_GAZDA_INDITAS=1)")
    nincs = tmp_path / "x" / "Strings.app" / "Contents" / "MacOS" / "Strings"
    with pytest.raises(Exception) as e:
        subprocess.Popen([str(nincs)])
    assert type(e.value).__name__ == "GazdaIndulasTiltva", repr(e.value)
    with pytest.raises(Exception) as e:
        subprocess.run([str(nincs), "-x"], capture_output=True)
    assert type(e.value).__name__ == "GazdaIndulasTiltva"
    with pytest.raises(Exception) as e:                                           # relatív program + .app alatti munkakönyvtár
        subprocess.Popen(["./Strings"], cwd=str(nincs.parent))
    assert type(e.value).__name__ == "GazdaIndulasTiltva"
    # pozitív kontroll: a közönséges indítás és az `.app` útra csak OLVASÓ program (lipo / ls) átmegy a gáton
    assert subprocess.run(["/bin/echo", "ok"], capture_output=True, text=True).stdout == "ok\n"
    with pytest.raises(FileNotFoundError):                                        # a gát átengedte, a (nem létező) cél miatt FileNotFound
        subprocess.Popen(["/nincs/ilyen/program", str(nincs)])


def test_a_gat_gep_oldali_tesztje_hamis_inditoval():
    """A gát logikája hamis `Popen`-nel: engedélyezetten átmegy (a hamis indító hívódik — GÁT NÉLKÜL ez történne), tiltva nem."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("publikus_conftest", Path(__file__).with_name("conftest.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    hivasok = []
    gat = mod.gat_csomagol(lambda self, args, *a, **kw: hivasok.append(args))
    ut = ["/x/Strings.app/Contents/MacOS/Strings"]
    old = os.environ.pop(mod.ENGEDELY_ENV, None)
    try:
        with pytest.raises(mod.GazdaIndulasTiltva):
            gat(object(), ut)
        assert hivasok == []                                                      # a gát mögött nem indult semmi
        os.environ[mod.ENGEDELY_ENV] = "1"
        gat(object(), ut)
        assert hivasok == [ut]                                                    # kifejezett kéréssel (és gát nélkül) indulna
    finally:
        os.environ.pop(mod.ENGEDELY_ENV, None)
        if old is not None:
            os.environ[mod.ENGEDELY_ENV] = old


# --- --var-kilepesre <pid>: az app saját frissítése — a futó-példány kapu ELŐTT megvárja a hívó kilépését -----------------------------

def _alvo_folyamat(mp):
    """Egy `sleep` gyerekfolyamat (nem `.app` alatti program: a gazda-indítás gát nem fogja). A hívó zárja (`kill` PID szerint)."""
    return subprocess.Popen(["sleep", str(mp)])


def test_var_kilepesre_eleo_pid_idokorlatnal_hiba_semmi_nem_valtozik(k):
    tmp, home, cel, env = k
    ok = kiadas_keszit(tmp / "ok", jel="regi")
    assert futtat(env, "--helyi", str(ok), "--cel", str(cel), "--nem-indit").returncode == 0
    uj = kiadas_keszit(tmp / "uj", jel="uj")
    alvo = _alvo_folyamat(60)
    try:
        t0 = time.monotonic()
        p = futtat(env, "--helyi", str(uj), "--cel", str(cel), "--nem-indit", "--var-kilepesre", str(alvo.pid), STRINGS_VAR_MP="2")
        telt = time.monotonic() - t0
        assert p.returncode == 1 and "sem lépett ki" in p.stderr, p.stdout + p.stderr
        assert "✅" not in p.stdout
        assert telt >= 1.8, "tényleg várt a korlátig (%.1f s)" % telt
        assert (cel / "Strings.app" / "Contents" / "Resources" / "jel.txt").read_text() == "regi", "a régi példány érintetlen"
        assert [p.name for p in cel.iterdir()] == ["Strings.app"], "nem marad átmeneti fájl"
        assert ideiglenes_maradt(tmp) == []
    finally:
        alvo.kill()
        alvo.wait()


def test_var_kilepesre_a_kilepo_pid_utan_tovabbmegy(k):
    tmp, home, cel, env = k
    ok = kiadas_keszit(tmp / "ok", jel="regi")
    assert futtat(env, "--helyi", str(ok), "--cel", str(cel), "--nem-indit").returncode == 0
    uj = kiadas_keszit(tmp / "uj", jel="uj")
    alvo = _alvo_folyamat(2)                     # 2 mp múlva magától kilép
    threading.Thread(target=alvo.wait, daemon=True).start()     # learatja (zombi pid-re a `kill -0` még igent mondana; az appot a launchd arat)
    try:
        p = futtat(env, "--helyi", str(uj), "--cel", str(cel), "--nem-indit", "--var-kilepesre", str(alvo.pid), STRINGS_VAR_MP="30")
        assert p.returncode == 0, p.stdout + p.stderr
        assert "Várakozás" in p.stdout, "pozitív kontroll: tényleg élt, amikor a bootstrap elindult"
        assert (cel / "Strings.app" / "Contents" / "Resources" / "jel.txt").read_text() == "uj"
    finally:
        alvo.kill()
        alvo.wait()


def test_var_kilepesre_mar_kilepett_pid_nem_var(k):
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki")
    alvo = _alvo_folyamat(0)
    alvo.wait()                                  # lezárt, learatott folyamat: a pid nincs többé
    t0 = time.monotonic()
    p = futtat(env, "--helyi", str(ki), "--cel", str(cel), "--nem-indit", "--var-kilepesre", str(alvo.pid), STRINGS_VAR_MP="30")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "Várakozás" not in p.stdout and time.monotonic() - t0 < 25


@pytest.mark.parametrize("pid", ["", "abc", "0", "-5", "12x"])
def test_var_kilepesre_ervenytelen_pid_hasznalati_hiba(k, pid):
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki")
    p = futtat(env, "--helyi", str(ki), "--cel", str(cel), "--nem-indit", "--var-kilepesre", pid)
    assert p.returncode == 2 and "pid" in p.stderr, p.stdout + p.stderr
    assert list(cel.iterdir()) == []


def test_var_kilepesre_nincs_megadva_nem_var(k):
    """Kapcsoló nélkül a viselkedés változatlan: a (kihagyott) várakozás nem fut, a telepítés a régi úton megy."""
    tmp, home, cel, env = k
    ki = kiadas_keszit(tmp / "ki")
    p = futtat(env, "--helyi", str(ki), "--cel", str(cel), "--nem-indit")
    assert p.returncode == 0 and "Várakozás" not in p.stdout


def test_var_kilepesre_a_sugoban_es_a_fejlecben(k):
    tmp, home, cel, env = k
    p = futtat(env, "--help")
    assert p.returncode == 0 and "--var-kilepesre" in p.stdout
    assert "--var-kilepesre" in (GYOKER / "bootstrap.sh").read_text().split("set -euo pipefail")[0]
