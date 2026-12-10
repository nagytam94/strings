"""szerver — a Strings HTTP-szervere (csak `127.0.0.1`, stdlib `ThreadingHTTPServer`).

Az API logikája a `redstring.api`-ban él (szállítás-független); ez a modul a szállító: Host / Origin védelem, törzs-
korlátok (413 / 415), a kötelező fejlécek, a statikus fájlok, az életciklus. Statikus fájlok: a `web/` mappa
bejárásából épített ENGEDÉLYLISTA (kiterjesztés + közönséges fájl, symlink és rejtett fájl nincs) — a kért utat a
listával vetjük össze, nem fűzzük útvonalba. Életciklus: `--szulo-pid` (a szülő megszűnésekor leáll), `--idle`,
SIGTERM / SIGINT → rendes leállás. Csak stdlib, Python 3.9-kompatibilis.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import signal
import socket
import stat
import subprocess  # noqa: F401 — a tesztek a `szerver.subprocess.run`-t cserélik
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib import parse

from . import VERZIO, api, kutatas, tarolo
from .api import ApiHiba, Kornyezet

MAX_TORZS = 4_000_000
MAX_LEERESZTES = 21_000_000           # a 20 MB-os képtörzs + a túllépés is leereszthető (különben a kliens RST-t kap a 413 helyett)
MAX_STATIKUS = 50_000_000
MAX_WEB_FAJL = 5000
ALAP_PORT = 8896

TIPUSOK = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".json": "application/json; charset=utf-8",
    ".woff2": "font/woff2",
}
JSON_TIPUS = "application/json; charset=utf-8"
SUTI_NEV = "strings_kulcs"
_NONCE = re.compile(r"[0-9a-f]{16,64}")
VEDO_FEJLECEK = {"X-Frame-Options": "DENY"}      # kattintás-eltérítés ellen: a felület sehol sem ágyazható be (CSP: frame-ancestors)


def hmac_hex(kulcs: str, uzenet: str) -> str:
    """HMAC-SHA256(kulcs, üzenet) hexában. A kulcs a kulcsfájl szövege (UTF-8)."""
    return hmac.new(kulcs.encode("utf-8"), uzenet.encode("utf-8"), hashlib.sha256).hexdigest()


def suti_ertek(kulcs: str) -> str:
    """A hitelesítő süti értéke: a kulcsból származtatott (nem maga a kulcs), így egy idegen szerverhez jutó süti sem fed fel kulcsot."""
    return hmac_hex(kulcs, "strings-suti-v1")


def kulcs_kotelezo(csomag: Path | None = None) -> bool:
    """Igaz, ha ez a csomag a publikus app bundle-jében fut (`…/Resources/app/redstring`), és a mellette lévő `beallitas.json`
    `port_felhasznalonkent: true` — ott kulcs nélkül a szerver nem indulhat (a `redstring szerver` parancs ne
    nyithassa meg a táblákat a közös Mac többi fiókjának). Fejlesztői klónból / belső buildből: hamis (változatlan)."""
    csomag = Path(csomag) if csomag else Path(__file__).resolve().parent
    app = csomag.parent
    if app.name != "app" or app.parent.name != "Resources":
        return False
    try:
        beall = json.loads((app.parent / "beallitas.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(beall, dict) and beall.get("port_felhasznalonkent") is True


def kulcs_olvas(ut: str) -> str:
    """A kulcsfájl szövege. Csak saját tulajdonú, csoport/mások számára elérhetetlen (0600), közönséges fájl, legalább 32 karakterrel;
    különben OSError (a szerver nem indul el hitelesítés nélkül, ha hitelesítést kértek)."""
    fd = os.open(ut, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise OSError("a kulcsfájl nem saját tulajdonú, 0600-as közönséges fájl")
        szoveg = os.read(fd, 4096).decode("utf-8", "replace").strip()
    finally:
        os.close(fd)
    if len(szoveg) < 32:
        raise OSError("a kulcsfájl tartalma túl rövid")
    return szoveg
_alap_felfedo = api.alap_felfedo        # a valódi Finder-mutató (a tesztek hamisra cserélik a `felfedo` paraméterrel)


# ------------------------------------------------------------------------------------ statikus fájlok

def web_lista(web_mappa: Path) -> dict:
    """Az engedélylista: `/út` → (abszolút fájl, Content-Type). Csak a megengedett kiterjesztések, közönséges
    fájlok (symlink nem), rejtett fájl / mappa nem; a symlinkelt mappába nem lép be."""
    kimenet: dict = {}
    gyoker = os.path.abspath(web_mappa)
    for mappa, almappak, fajlok in os.walk(gyoker):
        almappak[:] = [d for d in almappak if not d.startswith(".") and not os.path.islink(os.path.join(mappa, d))]
        for nev in fajlok:
            tipus = TIPUSOK.get(os.path.splitext(nev)[1].lower())
            if nev.startswith(".") or tipus is None:
                continue
            ut = os.path.join(mappa, nev)
            try:
                if not stat.S_ISREG(os.lstat(ut).st_mode):
                    continue
            except OSError:
                continue
            kimenet["/" + os.path.relpath(ut, gyoker).replace(os.sep, "/")] = (ut, tipus)
            if len(kimenet) >= MAX_WEB_FAJL:
                return kimenet
    return kimenet


def fajl_olvas(ut: str) -> bytes:
    """Egy engedélylistás statikus fájl bájtjai (O_NOFOLLOW + fstat: symlinket, nem közönséges fájlt nem olvas)."""
    fd = os.open(ut, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_STATIKUS:
            raise OSError("nem közönséges vagy túl nagy fájl")
        darabok = []
        while True:
            darab = os.read(fd, 65536)
            if not darab:
                break
            darabok.append(darab)
        return b"".join(darabok)
    finally:
        os.close(fd)


# ------------------------------------------------------------------------------------------- kezelő

class Kezelo(BaseHTTPRequestHandler):
    """Egy kérés kezelése. A szerver-állapot a `self.server` mezőiben él (mappa, web_mappa, felfedo, link_leker)."""

    server_version = "RedString/" + VERZIO
    sys_version = ""
    protocol_version = "HTTP/1.0"
    timeout = 30

    # --- a stdlib alapnaplózása és hibaoldala helyett: kérésenként nem írunk; a hiba JSON
    def log_message(self, format, *args):  # noqa: A002
        return

    def send_error(self, code, message=None, explain=None):
        if code == 501:
            code = 405
        self.server.keresek_noveles()                       # a `_kezel`-ig el nem jutó (hibás / ismeretlen) kérés is számít
        szoveg = {400: "hibás kérés", 404: "nincs ilyen cím", 405: "nem támogatott metódus", 414: "túl hosszú cím",
                  431: "túl nagy fejléc"}.get(code, "hiba")
        self._kuld_json(code, {"hiba": szoveg}, {"Allow": "GET, PUT, POST"} if code == 405 else None)
        self.close_connection = True

    # --- válaszok
    def _kuld(self, kod: int, bajtok: bytes, tipus: str, extra: dict | None = None) -> None:
        fejlecek = {"cache-control": ("Cache-Control", "no-store"),
                    "x-content-type-options": ("X-Content-Type-Options", "nosniff"),
                    "referrer-policy": ("Referrer-Policy", "strict-origin-when-cross-origin"),
                    "content-security-policy": ("Content-Security-Policy", "frame-ancestors 'none'")}
        for kulcs, ertek in VEDO_FEJLECEK.items():
            fejlecek[kulcs.lower()] = (kulcs, ertek)
        for kulcs, ertek in (extra or {}).items():          # az `extra` felülírja az alapot (nincs kettős fejléc)
            if kulcs.lower() == "content-security-policy" and "frame-ancestors" not in ertek:
                ertek = ertek + "; frame-ancestors 'none'"   # a nyers (kép / fájl) válasz saját CSP-je is tiltja a beágyazást
            fejlecek[kulcs.lower()] = (kulcs, ertek)
        self.send_response(kod)
        self.send_header("Content-Type", tipus)
        self.send_header("Content-Length", str(len(bajtok)))
        for kulcs, ertek in fejlecek.values():
            self.send_header(kulcs, ertek)
        self.end_headers()
        if getattr(self, "command", "") != "HEAD":
            self.wfile.write(bajtok)
        self.server.naploz(getattr(self, "command", None) or "?", getattr(self, "path", None) or "?", kod)
        if self.server.kulcs is not None and kod == 200 and self._hitelesitett():
            self.server.hitelesitett_szamol(getattr(self, "path", None) or "")

    def _kuld_json(self, kod: int, objektum: object, extra: dict | None = None) -> None:
        self._kuld(kod, json.dumps(objektum, ensure_ascii=False).encode("utf-8"), JSON_TIPUS, extra)

    # --- belépési pontok (minden metódus ugyanide fut; a nem támogatottak 405-öt kapnak)
    def do_GET(self):
        self._kezel("GET")

    def do_PUT(self):
        self._kezel("PUT")

    def do_POST(self):
        self._kezel("POST")

    def do_HEAD(self):
        self._kezel("HEAD")

    def do_DELETE(self):
        self._kezel("DELETE")

    def do_PATCH(self):
        self._kezel("PATCH")

    def do_OPTIONS(self):
        self._kezel("OPTIONS")

    def _kezel(self, metodus: str) -> None:
        self.server.utolso_kerelem = time.monotonic()
        self.server.keresek_noveles()
        self._torzs_kesz = False
        try:
            try:
                self._fejlec_vedelem(metodus)
                self._utvonal(metodus)
            except ApiHiba as hiba:
                self._kuld_json(hiba.kod, dict({"hiba": hiba.uzenet}, **(hiba.tobblet or {})),
                                {"Allow": hiba.allow} if hiba.allow else None)
            self._leereszt()
        except (socket.timeout, TimeoutError, ConnectionError):
            self.close_connection = True                   # a kliens elment / elakadt: nincs kinek válaszolni
        except Exception as exc:  # noqa: BLE001 — a kezelő kivétele 500, a részlet a stderr-re megy
            sys.stderr.write(f"[redstring] kezelő-hiba: {type(exc).__name__}: {str(exc)[:300]}\n")
            sys.stderr.flush()
            try:
                self._kuld_json(500, {"hiba": "belső hiba"})
            except (OSError, ValueError):
                self.close_connection = True

    # --- védelem
    def _fejlec_vedelem(self, metodus: str) -> None:
        host = (self.headers.get("Host") or "").strip().lower()
        port = self.server.server_address[1]
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            raise ApiHiba(403, "érvénytelen Host fejléc")
        if self.server.kulcs is not None and not self._hitelesitett():
            if not (self.path.split("?", 1)[0] == "/api/egeszseg" and metodus == "GET"):
                raise ApiHiba(401, "hitelesítés kell (a Strings alkalmazásból nyisd meg)")
        fetch = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if self.headers.get("Sec-Fetch-Site") is not None and fetch not in ("same-origin", "none"):
            if metodus not in ("GET", "HEAD") or self._mellekhatasos_get():
                raise ApiHiba(403, "idegen eredetű kérés")
        if metodus not in ("GET", "HEAD"):                  # íráskor / mellékhatásnál: csak a saját felületről
            origin = self.headers.get("Origin")
            if origin is not None:
                resz = parse.urlsplit(origin.strip())
                if resz.scheme != "http" or resz.netloc.lower() != host:
                    raise ApiHiba(403, "idegen Origin")
            elif fetch != "same-origin":
                raise ApiHiba(403, "hiányzó Origin / Sec-Fetch-Site (csak a saját felületről)")

    def _mellekhatasos_get(self) -> bool:
        ut = self.path.split("?", 1)[0]
        return ut in ("/api/link", "/api/frissites") or bool(re.fullmatch(r"/api/tabla/[^/]+/kutatas", ut))

    def _hitelesitett(self) -> bool:
        varhato = suti_ertek(self.server.kulcs)
        for fejlec in self.headers.get_all("Cookie") or []:
            for resz in fejlec.split(";"):
                nev, _, ertek = resz.strip().partition("=")
                if nev == SUTI_NEV and hmac.compare_digest(ertek.encode("utf-8"), varhato.encode("utf-8")):
                    return True
        return False

    def _torzs_bajtok(self, metodus: str, api_ut: str = "") -> bytes | None:
        """A PUT / POST törzse bájtokban (None, ha nincs). 413 / 415 / 400 a szerződés szerint — a törzset csak
        ellenőrzés után olvassa; a határt és a megengedett `Content-Type`-ot az `api.torzs_szabaly` adja (a `csatolmany`
        POST: nyers kép, 20 MB; a többi: JSON, 4 MB); a további követelmények az `api.kezel` dolga."""
        if metodus not in ("PUT", "POST"):
            return None
        legnagyobb, fajta = api.torzs_szabaly(metodus, api_ut)
        if self.headers.get("Transfer-Encoding"):
            raise ApiHiba(400, "a Transfer-Encoding nem támogatott, Content-Length kell")
        try:
            hossz = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            raise ApiHiba(400, "érvénytelen Content-Length") from None
        if hossz < 0:
            raise ApiHiba(400, "érvénytelen Content-Length")
        if hossz > legnagyobb:
            raise ApiHiba(413, "túl nagy kérés-törzs")
        if hossz == 0:
            return None
        if not api.torzs_tipus_rendben(fajta, self.headers.get("Content-Type")):
            raise ApiHiba(415, "a Content-Type application/json kell legyen" if fajta == "json"
                          else "a Content-Type image/* vagy application/octet-stream kell legyen")
        torzs = self.rfile.read(hossz)
        self._torzs_kesz = True
        if len(torzs) != hossz:
            raise ApiHiba(400, "csonka kérés-törzs")
        return torzs

    def _leereszt(self) -> None:
        """Az el nem olvasott törzset eldobja (rövid időkorláttal), hogy a bezáráskor ne legyen RST, ami elnyelné a választ."""
        if self._torzs_kesz:
            return
        if self.headers.get("Transfer-Encoding"):         # ismeretlen hosszú (chunked) törzs: az EOF-ig / korlátig
            hatra = MAX_LEERESZTES
        else:
            try:
                hossz = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                return
            if hossz <= 0:
                return
            hatra = min(hossz, MAX_LEERESZTES)
        try:
            self.connection.settimeout(2)
            while hatra > 0:
                darab = self.rfile.read1(min(hatra, 65536))
                if not darab:
                    break
                hatra -= len(darab)
        except (OSError, ValueError):
            pass
        self.close_connection = True

    # --- útvonalválasztás
    def _utvonal(self, metodus: str) -> None:
        nyers = self.path
        if not nyers.startswith("/"):
            raise ApiHiba(400, "hibás kérés-cím")
        ut, _, lekerdezes = nyers.split("#", 1)[0].partition("?")
        if ut == "/api/egeszseg" and self.server.kulcs is not None and not self._hitelesitett():
            # kulcs nélkül (süti nélkül) a MINIMUM: az `app` azonosító, és ha friss nonce-t kapott, a kulcsból számolt bizonyíték.
            # Se uid, se verzió, se számláló, se kutatás-állapot — a másik fiók ne lássa, mikor dolgozik a tulajdonos az appban
            # (az api.kezel-t sem hívjuk: a kérésszámláló sem nő).
            adat = {"app": "red-string"}
            nonce = (parse.parse_qs(lekerdezes).get("nonce") or [""])[0]
            if _NONCE.fullmatch(nonce):             # az app így ismeri fel a saját szerverét: csak a kulcs birtokosa tud felelni
                adat["bizonyitek"] = hmac_hex(self.server.kulcs, nonce)
            self._kuld_json(200, adat)
            return
        if ut.startswith("/api/"):
            api_ut = ut[4:]
            torzs = self._torzs_bajtok(metodus, api_ut)
            kod, adat = api.kezel(self.server.korny, metodus, api_ut, lekerdezes, torzs,
                                  {k.lower(): v for k, v in self.headers.items()})
            if isinstance(adat, api.Nyers):
                self._kuld(kod, adat.bajtok, adat.tipus, adat.fejlecek)
            else:
                if ut == "/api/egeszseg" and self.server.kulcs is not None and isinstance(adat, dict):
                    nonce = (parse.parse_qs(lekerdezes).get("nonce") or [""])[0]
                    if _NONCE.fullmatch(nonce):     # (sütivel) a bizonyíték is jár
                        adat = dict(adat, bizonyitek=hmac_hex(self.server.kulcs, nonce))
                    adat = dict(adat, hitelesitett=self.server.hitelesitett_pillanat())
                self._kuld_json(kod, adat)
        else:
            self._statikus(metodus, ut)

    def _statikus(self, metodus: str, ut: str) -> None:
        kulcs = parse.unquote(ut)
        if kulcs == "/":
            kulcs = "/index.html"
        talalat = web_lista(self.server.web_mappa).get(kulcs)
        if talalat is None:
            raise ApiHiba(404, "nincs ilyen oldal")
        if metodus != "GET":
            raise ApiHiba(405, "nem támogatott metódus", allow="GET")
        try:
            bajtok = fajl_olvas(talalat[0])
        except OSError:
            raise ApiHiba(404, "nincs ilyen oldal") from None
        self._kuld(200, bajtok, talalat[1])


# --------------------------------------------------------------------------------------- szerver

class _Szerver(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 32

    def __init__(self, *args, **kwargs) -> None:
        self._keresek = 0                                   # az indulás óta kiszolgált kérések (szálbiztosan)
        self._keresek_zar = threading.Lock()
        self.kulcs = None                                   # a hitelesítő kulcs (None: nincs hitelesítés)
        self.naplo = None                                   # kérésnapló fájlja (None: nincs napló — ez az alap)
        self._naplo_zar = threading.Lock()
        self._hit = {"oldal": 0, "tabla": 0, "osszes": 0}   # a sütivel hitelesített 200-as válaszok (a felület betöltésének bizonyítéka)
        super().__init__(*args, **kwargs)

    def hitelesitett_szamol(self, nyers_ut: str) -> None:
        """Egy sütivel hitelesített, 200-as válasz: `oldal` (a kezdőoldal), `tabla` (/api/tabla…), `osszes`. Csak a hitelesített
        (egészség-)válaszban jelenik meg — a VM-próba ebből látja, hogy a webnézet a sütivel valóban betöltött."""
        ut = nyers_ut.split("?", 1)[0].split("#", 1)[0]
        with self._keresek_zar:
            self._hit["osszes"] += 1
            if ut in ("/", "/index.html"):
                self._hit["oldal"] += 1
            elif ut.startswith("/api/tabla"):
                self._hit["tabla"] += 1

    def hitelesitett_pillanat(self) -> dict:
        with self._keresek_zar:
            return dict(self._hit)

    def naploz(self, metodus: str, ut: str, kod: int) -> None:
        """Egy sor a kérésnaplóba: `METÓDUS /út ÁLLAPOTKÓD` (a lekérdezés nélkül). A napló hibája nem állítja meg a kiszolgálást."""
        if self.naplo is None:
            return
        tiszta = "".join(c if 32 < ord(c) < 127 else "?" for c in ut.split("?", 1)[0])[:200]
        try:
            with self._naplo_zar, open(self.naplo, "a", encoding="utf-8") as f:
                f.write(f"{metodus} {tiszta} {kod}\n")
        except OSError:
            pass

    def keresek_noveles(self) -> None:
        with self._keresek_zar:
            self._keresek += 1

    def keresek_szam(self) -> int:
        with self._keresek_zar:
            return self._keresek

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        sys.stderr.write(f"[redstring] kapcsolat-hiba: {type(exc).__name__}: {str(exc)[:200]}\n")


def epit(mappa, web_mappa: Path, port: int = ALAP_PORT, *, felfedo=None, link_leker=None, naplo=None,
         kutato=None, munkas_indit=None, kulcs: str | None = None) -> ThreadingHTTPServer:
    """A szerver (még nem fut): `127.0.0.1`-re köt (`port=0` → a rendszer választ). Induláskor `biztosit_alap`, és ha
    van várakozó kutatás-kérés, elindítja a munkást.

    `felfedo(ut)` és `link_leker(url, idokorlat) -> bytes` beadható (a tesztben hamis). `naplo`: kérésnapló fájlja
    (soronként `METÓDUS /út KÓD`) — méréshez; alapból nincs napló. `kutato(tema) -> dict` és `munkas_indit(mappa)`
    cserélhető (a `link_leker` mintájára): `munkas_indit` nélkül, de `kutato`-val a munkás háttérszálban fut a hamis
    kutatóval; mindkettő nélkül a valódi, leválasztott `redstring kutat-munkas` folyamat indul."""
    szerver = _Szerver(("127.0.0.1", port), Kezelo)       # a port ITT foglalódik le
    try:
        if callable(mappa):                                 # a mappa feloldása (a mutató léptetése) csak a sikeres lefoglalás UTÁN
            mappa = mappa()
        mappa = tarolo.adatmappa_ellenoriz(Path(mappa))     # a közös ellenőrzés a `--mappa` és minden más forrásra is; innentől a FELOLDOTT út él
        szerver.naplo = Path(os.path.abspath(naplo)) if naplo else None
        szerver.kulcs = kulcs or None                       # None: nincs hitelesítés (belső / tesztek); különben süti kell
        szerver.korny = Kornyezet(Path(mappa), felfedo, link_leker, szerver.keresek_szam,
                                  kutato=kutato, munkas_indit=munkas_indit)
        szerver.web_mappa = Path(os.path.abspath(web_mappa))
        szerver.utolso_kerelem = time.monotonic()
        tarolo.biztosit_alap(szerver.korny.mappa)
        try:                                                # a szabályos táblák hiányzó tükre pótlódik; a foglalt nevűek régi tükre törlődik
            for uz in tarolo.tukrok_potol(szerver.korny.mappa):
                sys.stderr.write(f"[redstring] tükör: {uz}\n")
        except (OSError, tarolo.TablaHiba) as exc:
            sys.stderr.write(f"[redstring] tükör-pótlás kihagyva: {type(exc).__name__}: {str(exc)[:160]}\n")
        if szerver.korny.valodi_elerheto:     # a képesség-ellenőrzés indulástól háttérszálon fut (az /egeszseg nem vár rá)
            kutatas.elerheto_hatterben()
        if kutatas.van_var(szerver.korny.mappa) and not kutatas.ki_van(szerver.korny.mappa):   # kikapcsolva: szünetel
            try:
                szerver.korny.munkas_indit(szerver.korny.mappa)
            except (OSError, subprocess.SubprocessError) as exc:
                sys.stderr.write(f"[redstring] a kutatás-munkás nem indult el: {type(exc).__name__}: {str(exc)[:200]}\n")
    except BaseException:
        szerver.server_close()
        raise
    return szerver


def _el_e(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def main(argv: list | None = None) -> int:
    """A szerver előtérben: `--port`, `--mappa`, `--web`, `--szulo-pid N`, `--idle MP`. Kilépőkód: 0 rendben · 1 hiba."""
    ap = argparse.ArgumentParser(prog="redstring-szerver", description="A Strings HTTP-szervere (127.0.0.1).")
    ap.add_argument("--port", type=int, default=ALAP_PORT, help=f"port (alap: {ALAP_PORT}; 0 = a rendszer választ)")
    ap.add_argument("--mappa", default=None, help="adatmappa (alap: REDSTRING_MAPPA vagy ~/RedString)")
    ap.add_argument("--web", default=None, help="a felület mappája (alap: a repó web/ mappája)")
    ap.add_argument("--szulo-pid", type=int, default=None, metavar="N",
                    help="ha az N folyamat megszűnik, a szerver leáll")
    ap.add_argument("--idle", type=float, default=None, metavar="MP", help="ennyi másodperc kérés nélkül leáll")
    ap.add_argument("--naplo", default=os.environ.get("REDSTRING_NAPLO") or None, metavar="FÁJL",
                    help="kérésnapló (soronként: METÓDUS /út KÓD) — méréshez; alap: REDSTRING_NAPLO, különben nincs")
    ap.add_argument("--kulcs-fajl", default=None, metavar="FÁJL",
                    help="hitelesítés: a kulcs fájlja (0600); megadva minden kérés (az /api/egeszseg kivételével) csak a "
                         "kulcsból származó sütivel megy át, és az egészség-válasz a nonce-ra HMAC-bizonyítékot ad")
    ap.add_argument("--version", action="version", version=f"redstring {VERZIO}")
    args = ap.parse_args(argv)
    if not 0 <= args.port <= 65535:
        ap.error("a port 0…65535 közötti szám kell legyen")
    if args.szulo_pid is not None and args.szulo_pid <= 0:
        ap.error("a --szulo-pid pozitív szám kell legyen")
    if args.idle is not None and args.idle <= 0:
        ap.error("az --idle pozitív szám kell legyen")
    if args.mappa:
        mappa = Path(args.mappa)
    else:
        def mappa():
            """Az adatmappa feloldása — az `epit` a port lefoglalása UTÁN hívja: foglalt portnál a mutató nem lép."""
            if not os.environ.get("REDSTRING_MAPPA"):
                tarolo.mutato_leptet()      # az app indulása: a panelben kért („következő”) mappa érvényesítése, ha elérhető
            return tarolo.alap_mappa()
    kulcs = None
    if not args.kulcs_fajl and kulcs_kotelezo():
        sys.stderr.write("[redstring] a szerver nem indult el: ebben a (kiadott) csomagban kulcs nélkül nem indítható "
                         "— az app indítja a saját kulcsával; a parancssori `redstring szerver` itt nem használható\n")
        return 1
    if args.kulcs_fajl:
        try:
            kulcs = kulcs_olvas(args.kulcs_fajl)
        except OSError as exc:
            sys.stderr.write(f"[redstring] a szerver nem indult el: a kulcsfájl nem használható: {exc}\n")
            return 1
    web = Path(args.web) if args.web else Path(__file__).resolve().parent.parent / "web"
    try:
        szerver = epit(mappa, web, args.port, naplo=args.naplo, kulcs=kulcs)
    except (OSError, tarolo.TablaHiba, tarolo.MappaHiba) as exc:
        sys.stderr.write(f"[redstring] a szerver nem indult el: {exc}\n")
        return 1

    leall = threading.Event()

    def leallit(*_jelzes) -> None:
        if leall.is_set():
            return
        leall.set()
        threading.Thread(target=szerver.shutdown, daemon=True).start()     # a jelzéskezelőből közvetlenül holtpont lenne

    if args.szulo_pid is not None:
        def szulo_figyelo() -> None:
            while not leall.is_set():
                if not _el_e(args.szulo_pid):
                    leallit()
                    return
                leall.wait(1.0)
        threading.Thread(target=szulo_figyelo, daemon=True).start()
    if args.idle is not None:
        def idle_figyelo() -> None:
            while not leall.wait(min(1.0, max(0.05, args.idle / 4))):
                if time.monotonic() - szerver.utolso_kerelem >= args.idle:
                    leallit()
                    return
        threading.Thread(target=idle_figyelo, daemon=True).start()

    regi = {}
    for jelzes in (signal.SIGTERM, signal.SIGINT):
        try:
            regi[jelzes] = signal.signal(jelzes, leallit)
        except ValueError:          # nem a fő szálból hívták (teszt): jelzéskezelő nélkül fut
            pass
    try:
        sys.stdout.write(f"Strings: http://127.0.0.1:{szerver.server_address[1]}/\n")
        sys.stdout.flush()
        szerver.serve_forever(poll_interval=0.2)
    finally:
        leall.set()
        szerver.server_close()
        for jelzes, kezelo in regi.items():
            signal.signal(jelzes, kezelo)
    return 0


if __name__ == "__main__":
    sys.exit(main())
