#!/usr/bin/env python3
"""Strings — az app-próba hamis szervere (csak stdlib, Python 3.9+).

Ugyanazokat a kapcsolókat fogadja, mint a valódi szerver:
  --port <n>         a figyelt port (127.0.0.1)
  --szulo-pid <pid>  ha a szülő megszűnik, ≤ 2 mp-en belül kilép (árva-védelem)
  --idle <mp>        (csak a próbához) ennyi mp kérés nélkül után kilép

Végpontok: GET /api/egeszseg · GET / (oldal, window.redstring.azonnalMent-tel) ·
POST /mentve és POST /betoltve (jelzőfájlt írnak a REDSTRING_MAPPA mappába).
SIGTERM / SIGINT: rendes leállás — a kilépés OKÁT a kimenetre írja (a próba ebből látja, hogy
az app állította-e le, vagy a szülő-figyelés).
PROBA_IDEGEN=1 (csak a próbához): az egészség-végpont NEM red-string appot jelez — „idegen” szerver a porton.
PROBA_UID_ELTOLAS=N (csak a próbához): az egészség-válasz uid-ja a valódi + N (másik felhasználó szervere).
PROBA_MAKACS=1 (környezeti változó, csak a próbához): a POST /mentve soha nem válaszol, és a SIGTERM-et
figyelmen kívül hagyja — így mérhető az app időkorlátos kilépési útja (5 mp mentés-időkorlát + 2 mp + SIGKILL).
PROBA_MENTES (csak a próbához): mit ad vissza az oldal azonnalMent-je kilépéskor —
  ok (alap): azonnal POST /mentve, majd true · lassu: 2,5 mp múlva POST /mentve, majd true ·
  false: nem ment (nincs POST), false-t ad.
POST /jelentes?nev=<név> (a törzs a jelentés): a hamis oldal itt jelenti a híd-hívások eredményét — a törzs a
REDSTRING_MAPPA/jelentes-<név>.json fájlba kerül (a próba ebből mér). GET /alkeret?nev=<név>: alkeret-oldal,
amely a hidat próbálja (az app az alkeret üzenetét elutasítja).
PROBA_MINDKIJELOL (csak a próbához): a hamis oldal window.redstring.mindKijelol-ja — igaz (jelent és true-t ad) · hamis ·
hiba (kivételt dob) · nincs (alap: nincs ilyen függvény).
SIGTERM-kor a szerver `sigterm.jelzo` jelzőfájlt is ír (a próba ebből tudja, hogy a mentés jele ELŐTTE megvolt-e).
"""
import argparse
import json
import os
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

OLDAL = """<!doctype html>
<meta charset="utf-8">
<title>Strings — próbaoldal</title>
<body style="background:#E0DBD2;font:15px -apple-system,sans-serif">próbaoldal</body>
<script>
window.redstring = {
  azonnalMent: async () => {
    const mod = '__MENTES__';
    if (mod === 'false') { return false; }
    if (mod === 'lassu') { await new Promise((r) => setTimeout(r, 2500)); }
    await fetch('/mentve', {method: 'POST'});
    return true;
  }
};
window.redstring.ejtes = (o) => { jelent('ejtes', o); };
// a ⌘A menü-akció próbája (PROBA_MINDKIJELOL): igaz | hamis | hiba | nincs (nincs ilyen függvény)
const mk = '__MINDKIJELOL__';
if (mk === 'igaz') { window.redstring.mindKijelol = () => { jelent('mindkijelol', {hivva: true}); return true; }; }
if (mk === 'hamis') { window.redstring.mindKijelol = () => false; }
if (mk === 'hiba') { window.redstring.mindKijelol = () => { throw new Error('próba-hiba'); }; }
const jelent = (nev, adat) => fetch('/jelentes?nev=' + nev, {method: 'POST', body: JSON.stringify(adat)}).catch(() => {});
fetch('/betoltve', {method: 'POST'});
(async () => {
  const hid = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.redstring;
  if (!hid) { await jelent('valasz', {hiba: 'nincs híd'}); return; }
  const hiv = async (uzenet) => {
    try { return {ok: await hid.postMessage(uzenet)}; } catch (e) { return {hiba: String((e && e.message) || e)}; }
  };
  await jelent('valasz', await hiv({tett: 'fajlValaszt', tobb: true, mappa: true}));
  await jelent('egy', await hiv({tett: 'fajlValaszt', tobb: false, mappa: false}));
  await jelent('ismeretlen', await hiv({tett: 'nincsIlyenTett'}));
  await jelent('rossz', await hiv('csak szöveg'));
  await jelent('utana', await hiv({tett: 'fajlValaszt', tobb: true, mappa: false}));
  for (const [nev, host] of [['alkeret_azonos', '127.0.0.1'], ['alkeret_masik', 'localhost']]) {
    const k = document.createElement('iframe');
    k.src = 'http://' + host + ':' + location.port + '/alkeret?nev=' + nev;
    document.body.appendChild(k);
  }
})();
</script>
"""

ALKERET = """<!doctype html>
<meta charset="utf-8">
<script>
(async () => {
  const nev = new URLSearchParams(location.search).get('nev');
  const jelent = (adat) => fetch('http://127.0.0.1:__PORT__/jelentes?nev=' + nev,
    {method: 'POST', mode: 'no-cors', body: JSON.stringify(adat)});
  const hid = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.redstring;
  if (!hid) { await jelent({hiba: 'nincs híd az alkeretben'}); return; }
  try { await jelent({ok: await hid.postMessage({tett: 'fajlValaszt', tobb: true, mappa: true})}); }
  catch (e) { await jelent({hiba: String((e && e.message) || e)}); }
})();
</script>
"""

utolso_kereses = [time.monotonic()]
leallitas = threading.Event()
MAKACS = os.environ.get("PROBA_MAKACS") == "1"
MENTES = os.environ.get("PROBA_MENTES", "ok")
MINDKIJELOL = os.environ.get("PROBA_MINDKIJELOL", "nincs")
APP_NEV = "valami-mas" if os.environ.get("PROBA_IDEGEN") == "1" else "red-string"


def jelzo_ir(nev):
    """Jelzőfájl a REDSTRING_MAPPA mappába (a próba ebből látja, hogy a hívás megtörtént)."""
    mappa = os.environ.get("REDSTRING_MAPPA")
    if not mappa:
        return False
    os.makedirs(mappa, exist_ok=True)
    ut = os.path.join(mappa, nev)
    with open(ut, "w", encoding="utf-8") as f:
        f.write("%f\n" % time.time())
    return True


class Kezelo(BaseHTTPRequestHandler):
    server_version = "RedStringProba/1"

    def log_message(self, fmt, *args):  # csendben: a napló ne teljen meg próbakérésekkel
        pass

    def _valasz(self, kod, tartalom, tipus="application/json; charset=utf-8"):
        adat = tartalom if isinstance(tartalom, bytes) else tartalom.encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", tipus)
        self.send_header("Content-Length", str(len(adat)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(adat)

    def do_GET(self):
        utolso_kereses[0] = time.monotonic()
        ut = self.path.split("?", 1)[0]
        if ut == "/api/egeszseg":
            self._valasz(200, json.dumps({"app": APP_NEV, "verzio": "proba", "uid": os.getuid() + int(os.environ.get("PROBA_UID_ELTOLAS", "0"))}))
        elif ut == "/alkeret":
            self._valasz(200, ALKERET.replace("__PORT__", str(self.server.server_port)), "text/html; charset=utf-8")
        elif ut == "/":
            self._valasz(200, OLDAL.replace("__MENTES__", MENTES).replace("__MINDKIJELOL__", MINDKIJELOL), "text/html; charset=utf-8")
        else:
            self._valasz(404, json.dumps({"hiba": "nincs ilyen út"}, ensure_ascii=False))

    def do_POST(self):
        utolso_kereses[0] = time.monotonic()
        hossz = int(self.headers.get("Content-Length") or 0)
        torzs = self.rfile.read(hossz) if hossz else b""
        ut, _, lekerdezes = self.path.partition("?")
        if ut == "/jelentes":
            nev = dict(p.split("=", 1) for p in lekerdezes.split("&") if "=" in p).get("nev", "")
            mappa = os.environ.get("REDSTRING_MAPPA")
            if not mappa or not nev or not all(c.isalnum() or c == "_" for c in nev):
                self._valasz(400, json.dumps({"hiba": "nincs mappa vagy rossz név"}, ensure_ascii=False))
                return
            os.makedirs(mappa, exist_ok=True)
            with open(os.path.join(mappa, "jelentes-%s.json" % nev), "wb") as f:
                f.write(torzs)
            self._valasz(200, json.dumps({"ok": True}))
            return
        if ut == "/mentve" and MAKACS:
            time.sleep(60)  # soha nem válaszol (a kilépő app időkorlátját teszteli)
        if ut in ("/mentve", "/betoltve"):
            if jelzo_ir(ut[1:] + ".jelzo"):
                self._valasz(200, json.dumps({"ok": True}))
            else:
                self._valasz(500, json.dumps({"hiba": "nincs REDSTRING_MAPPA"}, ensure_ascii=False))
        else:
            self._valasz(404, json.dumps({"hiba": "nincs ilyen út"}, ensure_ascii=False))


def szulo_el(pid):
    """A szülő él-e. A getppid-változás is jel: a szülő megszűnésekor a gyereket a launchd örökli."""
    if os.getppid() != pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def felugyelet(szulo_pid, idle):
    while not leallitas.wait(0.2):
        if szulo_pid and not szulo_el(szulo_pid):
            sys.stderr.write("probaszerver: a szülő megszűnt, kilépek\n")
            leallitas.set()
        elif idle and time.monotonic() - utolso_kereses[0] > idle:
            sys.stderr.write("probaszerver: %s mp üresjárat, kilépek\n" % idle)
            leallitas.set()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Strings próbaszerver")
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--szulo-pid", type=int, default=0)
    ap.add_argument("--idle", type=float, default=0)
    args = ap.parse_args(argv)

    try:
        szerver = ThreadingHTTPServer(("127.0.0.1", args.port), Kezelo)
    except OSError as e:
        sys.stderr.write("probaszerver: a port nem köthető (%s): %s\n" % (args.port, e))
        return 75
    szerver.daemon_threads = True

    def term(*_):
        if MAKACS:
            sys.stderr.write("probaszerver: SIGTERM, de makacs vagyok: nem lépek ki\n")
            sys.stderr.flush()
            return
        sys.stderr.write("probaszerver: SIGTERM, leállok\n")
        sys.stderr.flush()
        jelzo_ir("sigterm.jelzo")
        leallitas.set()

    signal.signal(signal.SIGTERM, term)
    signal.signal(signal.SIGINT, lambda *_: leallitas.set())

    szal = threading.Thread(target=szerver.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
    szal.start()
    figyelo = threading.Thread(target=felugyelet, args=(args.szulo_pid, args.idle), daemon=True)
    figyelo.start()
    sys.stderr.write("probaszerver: figyel a 127.0.0.1:%d porton (pid %d)\n" % (args.port, os.getpid()))
    sys.stderr.flush()

    while not leallitas.wait(0.5):
        pass
    szerver.shutdown()
    szerver.server_close()
    sys.stderr.write("probaszerver: leállt\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
