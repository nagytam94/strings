"""frissites — a Strings frissítés-keresése és -letöltése (a Beállítások Névjegy sora, a `redstring frissites` parancs).

Mit tud: a GitHub-kiadás `SHA256SUMS` fájljából kiolvassa a legfrissebb verziót (pontosan egy `Strings-<verzió>-macos.zip`
sor, ugyanaz a minta, mint a `bootstrap.sh`-ban), összeveti a mostanival, és kérésre letölti + ellenőrzi a zipet. A CSERÉT nem
ez a modul végzi: azt a bundle-ben lévő `bootstrap.sh --helyi` (a Swift-híd indítja, `--var-kilepesre`-vel), így a meglévő
idegen-bundle-, aláírás- és visszaállítás-gátak érvényesek.

Hálózat: csak a `SHA256SUMS` és a zip; https (vagy a helyi próbaszerver: `http://127.0.0.1…` / `http://localhost…`) — minden más
http-cím és minden nem https-re átirányítás tiltott. Az alap-URL felülírása: `STRINGS_ALAP_URL` (mint a bootstrapben).
Belső (nem publikus) buildben a modul nem keres, nem tölt és nem ír semmit (`elerheto: false`).

Állapot: `~/Library/Application Support/Strings/frissites.json` (atomikus írás: tmp + átnevezés): `auto` (alap: igaz), az utolsó
keresés ideje és eredménye. A letöltés ide kerül: `…/Strings/frissites/<verzió>/` (SHA256SUMS + zip, más semmi).
A frissítő naplója: `…/Strings/frissites/naplo.txt`. A Swift-híd futásonként egy fejlécet ír (`=== <idő> frissítés: <régi> -> <új> ===`),
utána a bootstrap kimenete következik; a következő induláskor ebből lesz az `utolso_eredmeny` (siker: a záró `✅` sor, hiba: a
`[HIBA]` sor), amit a felület egyszer mutat, és nyugtázható. Csak stdlib, Python 3.9-kompatibilis.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import socket
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib import parse

from . import VERZIO

ALAP_URL_ALAP = "https://github.com/nagytam94/strings/releases/latest/download"
JEGYZET_URL = "https://github.com/nagytam94/strings/releases/latest"
PARANCS = f"curl --proto '=https' --tlsv1.2 -fsSL {ALAP_URL_ALAP}/bootstrap.sh | bash"
KERES_IDOKORLAT = 15.0                  # mp: egy hálózati művelet (kapcsolat / olvasás) legfeljebb ennyit vár
LETOLT_ORAKORLAT = 900.0                # mp: a zip letöltésének teljes ideje
NAPONTA = 24 * 3600                     # az automatikus keresés legfeljebb ennyi időnként
MAX_SUMS = 65_536                       # a SHA256SUMS legnagyobb elfogadott mérete (bájt)
MAX_ZIP = 400_000_000                   # a zip legnagyobb elfogadott mérete (bájt)
MAX_NAPLO = 65_536                      # a naplóból ennyi bájtot olvasunk (a vége)
FRISS_NAPLO_MP = 20                     # ennél frissebb, még lezáratlan napló: a csere még folyhat — nem mutatjuk
_ZIP_MINTA = re.compile(r"Strings-[0-9][0-9A-Za-z.+_-]*-macos\.zip")
_VERZIO_MINTA = re.compile(r"[0-9]+(\.[0-9]+){0,3}")
_TELEPITHETO_MINTA = re.compile(r"[0-9]+(\.[0-9]+){1,3}")      # a Swift-híd és a mappa-név ugyanezt kéri
_SHA_MINTA = re.compile(r"[0-9a-fA-F]{64}")
_FEJLEC_MINTA = re.compile(r"=== (\S+) frissítés: (\S+) -> (\S+) ===")


class FrissitesHiba(Exception):
    """Kezelt hiba: `.kod` (az API-nak: 409 nem most / 502 a hálózat vagy a tartalom) és magyar `.uzenet`."""

    def __init__(self, uzenet: str, kod: int = 502) -> None:
        super().__init__(uzenet)
        self.uzenet = uzenet
        self.kod = kod


# ----------------------------------------------------------------------------------------------- verzió

def verzio_szamok(szoveg) -> tuple:
    """`"0.4.10"` → (0, 4, 10, 0): legfeljebb négy számtag, numerikusan. Nem értelmezhető → FrissitesHiba."""
    if not isinstance(szoveg, str) or not _VERZIO_MINTA.fullmatch(szoveg):
        raise FrissitesHiba(f"nem értelmezhető verzió: {str(szoveg)[:40]!r}")
    tagok = [int(t) for t in szoveg.split(".")]
    return tuple(tagok + [0] * (4 - len(tagok)))


def osszevet(a: str, b: str) -> int:
    """-1: `a` régebbi, 0: azonos, 1: újabb (numerikusan: 0.4.10 > 0.4.9). Nem értelmezhető verzió → FrissitesHiba."""
    x, y = verzio_szamok(a), verzio_szamok(b)
    return (x > y) - (x < y)


# ------------------------------------------------------------------------------------------ cím, hálózat

def helyi_url(url: str) -> bool:
    """Igaz, ha a cím a saját gépre mutat (http csak ide engedett: a helyi próbaszerver)."""
    try:
        resz = parse.urlsplit(url)
        return resz.scheme == "http" and resz.hostname in ("127.0.0.1", "localhost")
    except ValueError:
        return False


def url_engedett(url: str) -> bool:
    try:
        return parse.urlsplit(url).scheme == "https" or helyi_url(url)
    except ValueError:
        return False


def alap_url() -> str:
    """A kiadás alap-URL-je: `STRINGS_ALAP_URL` vagy a GitHub. https vagy helyi http, különben FrissitesHiba."""
    url = (os.environ.get("STRINGS_ALAP_URL") or ALAP_URL_ALAP).strip().rstrip("/")
    if not url_engedett(url):
        raise FrissitesHiba("a STRINGS_ALAP_URL csak https, vagy helyi (127.0.0.1 / localhost) http cím lehet", 409)
    return url


class _Atiranyito(urllib.request.HTTPRedirectHandler):
    """Csak engedélyezett (https / helyi) címre követ átirányítást: https-ről http-re nem."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not url_engedett(newurl):
            raise urllib.error.URLError("nem engedett átirányítás")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _megnyit(url: str, idokorlat: float):
    if not url_engedett(url):
        raise FrissitesHiba("nem engedélyezett cím (csak https vagy helyi http)", 409)
    kezelok = [_Atiranyito()]
    if helyi_url(url):
        kezelok.insert(0, urllib.request.ProxyHandler({}))       # a helyi próbaszerver soha nem megy proxyn át
    kerelem = urllib.request.Request(url, headers={"User-Agent": "Strings-frissites"})
    try:
        return urllib.request.build_opener(*kezelok).open(kerelem, timeout=idokorlat)
    except urllib.error.HTTPError as exc:
        raise FrissitesHiba(f"a kiadás nem érhető el (HTTP {exc.code})") from None
    except (socket.timeout, TimeoutError):
        raise FrissitesHiba("a kiadás-szerver nem válaszolt időben") from None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        if isinstance(getattr(exc, "reason", None), (socket.timeout, TimeoutError)):
            raise FrissitesHiba("a kiadás-szerver nem válaszolt időben") from None
        raise FrissitesHiba("a kiadás-szerver nem érhető el (nincs internet, vagy tiltott átirányítás)") from None


def _bajtok(url: str, idokorlat: float, legnagyobb: int) -> bytes:
    with _megnyit(url, idokorlat) as v:
        try:
            adat = v.read(legnagyobb + 1)
        except (socket.timeout, TimeoutError):
            raise FrissitesHiba("a kiadás-szerver nem válaszolt időben") from None
        except OSError:
            raise FrissitesHiba("a letöltés megszakadt") from None
    if len(adat) > legnagyobb:
        raise FrissitesHiba("a letöltött fájl gyanúsan nagy, eldobtam")
    return adat


# ----------------------------------------------------------------------------------------- SHA256SUMS

def sums_elemez(szoveg: str) -> tuple:
    """A SHA256SUMS szövegéből (zipnév, verzió, sha256): pontosan egy `Strings-<verzió>-macos.zip` sor kell, a verzió numerikus
    (egy mappanév és egy parancs-argumentum lesz belőle), a sha 64 hexa. Különben FrissitesHiba."""
    talalt = []
    for sor in szoveg.splitlines():
        mezok = sor.split()
        if len(mezok) >= 2 and _ZIP_MINTA.fullmatch(mezok[1]):
            talalt.append((mezok[1], mezok[0]))
    if len(talalt) != 1:
        raise FrissitesHiba("a SHA256SUMS-ban nincs pontosan egy Strings-<verzió>-macos.zip sor")
    zipnev, sha = talalt[0]
    verzio = zipnev[len("Strings-"):-len("-macos.zip")]
    if not _TELEPITHETO_MINTA.fullmatch(verzio):
        raise FrissitesHiba(f"nem értelmezhető verzió a SHA256SUMS-ban: {verzio[:40]!r}")
    if not _SHA_MINTA.fullmatch(sha):
        raise FrissitesHiba("a SHA256SUMS-ban a zip ellenőrző összege hibás")
    return zipnev, verzio, sha.lower()


# ------------------------------------------------------------------------------------------ hely, build

def publikus_build() -> bool:
    """Igaz, ha ez a kiadott (publikus) app bundle-je — a szerver kulcs-kötelező felismerése (`port_felhasznalonkent`)."""
    from . import szerver                      # késve: a szerver az api-n át ezt a modult tölti
    return szerver.kulcs_kotelezo()


def app_mappa() -> Path:
    return Path(os.path.expanduser("~")) / "Library" / "Application Support" / "Strings"


def futo_bundle(fajl: Path | None = None) -> Path | None:
    """A futó `Strings.app` útja, ha ez a csomag egy bundle `Contents/Resources/app/redstring` mappájában fut; különben None."""
    csomag = Path(fajl).resolve().parent if fajl else Path(__file__).resolve().parent
    app = csomag.parent
    if app.name != "app" or app.parent.name != "Resources" or app.parent.parent.name != "Contents":
        return None
    return app.parent.parent.parent


def telepites_app(mappa: Path | None = None) -> Path | None:
    """A `telepites.json` (a bootstrap írja) `app` útja, ha olvasható és `…/Strings.app` alakú; különben None."""
    try:
        obj = json.loads(((mappa or app_mappa()) / "telepites.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ut = obj.get("app") if isinstance(obj, dict) else None
    if not isinstance(ut, str) or not ut.startswith("/") or "\x00" in ut or Path(ut).name != "Strings.app":
        return None
    return Path(ut)


def cel_app(mappa: Path | None = None, fajl: Path | None = None) -> Path | None:
    """Ahol a csere a Strings.app-ot cserélné: a FUTÓ bundle (a Swift-híd is annak a szülőjébe telepít); ha nem bundle-ből fut
    (parancssor, klón), a `telepites.json` feljegyzése. A bundle neve `Strings.app` kell legyen (a bootstrap ezt a nevet írja)."""
    bundle = futo_bundle(fajl)
    if bundle is not None:
        return bundle if bundle.name == "Strings.app" else None
    return telepites_app(mappa)


def hely_irhato(mappa: Path | None = None, fajl: Path | None = None) -> bool:
    """A telepítési hely szülőmappája írható-e (különben a felület csak az egysoros parancsot kínálja)."""
    app = cel_app(mappa, fajl)
    if app is None:
        return False
    szulo = app.parent
    return szulo.is_dir() and os.access(str(szulo), os.W_OK | os.X_OK)


def iso(ido: float | None) -> str | None:
    return None if ido is None else time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ido))


# ----------------------------------------------------------------------------------------------- a fő osztály

class Frissito:
    """Egy folyamat frissítés-állapota. A teszt beadhatja: `publikus` (bool vagy hívható), `verzio`, `ora` (idő), `mappa` (az
    app-állapot mappája; alap: a HOME alatti `Library/Application Support/Strings`, hívásonként feloldva), `idokorlat`."""

    def __init__(self, *, publikus=None, verzio: str | None = None, ora=None, mappa=None, idokorlat: float = KERES_IDOKORLAT,
                 fajl: Path | None = None) -> None:
        self._publikus = publikus
        self.verzio = verzio or VERZIO
        self._ora = ora or time.time
        self._mappa = Path(mappa) if mappa else None
        self.idokorlat = idokorlat
        self._fajl = fajl
        self._zar = threading.Lock()              # az állapotfájl írása
        self._futas = threading.Lock()            # egyszerre egy keresés / letöltés
        self.szal: threading.Thread | None = None  # a háttér-keresés szála (a teszt ezt várja meg)
        self._keres_folyik = False
        self._utolso_probalkozas: float | None = None   # a háttér-keresés utolsó próbálkozása (memóriában; az állapotfájl nem biztos, hogy írható)
        self._takaritva = False

    # --- helyek
    def mappa(self) -> Path:
        return self._mappa or app_mappa()

    def allapot_fajl(self) -> Path:
        return self.mappa() / "frissites.json"

    def letoltes_mappa(self) -> Path:
        return self.mappa() / "frissites"

    def naplo_fajl(self) -> Path:
        return self.letoltes_mappa() / "naplo.txt"

    def elerheto(self) -> bool:
        p = self._publikus
        if p is None:
            p = publikus_build
        return bool(p() if callable(p) else p)

    # --- állapotfájl
    def _olvas(self) -> dict:
        try:
            obj = json.loads(self.allapot_fajl().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            obj = {}
        if not isinstance(obj, dict):
            obj = {}
        ki = {"auto": obj.get("auto") if isinstance(obj.get("auto"), bool) else True,
              "utolso_kereses": None, "legfrissebb": None, "hiba": None, "nyugtazott": None}
        if isinstance(obj.get("utolso_kereses"), (int, float)) and not isinstance(obj.get("utolso_kereses"), bool):
            ki["utolso_kereses"] = float(obj["utolso_kereses"])
        for kulcs in ("legfrissebb", "hiba", "nyugtazott"):
            if isinstance(obj.get(kulcs), str):
                ki[kulcs] = obj[kulcs][:300]
        return ki

    def _ir(self, **valtozas) -> dict:
        with self._zar:
            allapot = self._olvas()
            allapot.update(valtozas)
            mappa = self.mappa()
            mappa.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=str(mappa), prefix=".frissites.json.")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(allapot, f, ensure_ascii=False)
                os.replace(tmp, self.allapot_fajl())
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
            return allapot

    # --- a frissítő naplója
    def _naplo_eredmeny(self, nyugtazott: str | None) -> dict | None:
        """Az utolsó frissítő-futás eredménye a naplóból (None: nincs napló / nincs fejléc / már nyugtázott / még folyik)."""
        try:
            with open(self.naplo_fajl(), "rb") as f:
                f.seek(0, os.SEEK_END)
                meret = f.tell()
                f.seek(max(0, meret - MAX_NAPLO))
                szoveg = f.read().decode("utf-8", "replace")
            ujabb = os.path.getmtime(self.naplo_fajl())
        except OSError:
            return None
        fejlec_utolso = None
        sorok = szoveg.splitlines()
        for i, sor in enumerate(sorok):
            if _FEJLEC_MINTA.fullmatch(sor.strip()):
                fejlec_utolso = i
        if fejlec_utolso is None:
            return None
        ido, regi, uj = _FEJLEC_MINTA.fullmatch(sorok[fejlec_utolso].strip()).groups()
        if nyugtazott == ido:
            return None
        blokk = sorok[fejlec_utolso + 1:]
        siker = [s for s in blokk if s.startswith("✅")]
        hibak = [s for s in blokk if s.startswith("[HIBA]")]
        if self.verzio == uj and hibak:           # az új verzió fut: a csere megtörtént, csak az újraindítás (open) bukott
            return {"ok": True, "szoveg": f"{regi} → {uj} (az újraindítás kézzel kellett)", "ido": ido, "azon": ido}
        if siker and not hibak:
            return {"ok": True, "szoveg": f"{regi} → {uj}", "ido": ido, "azon": ido}
        if hibak:
            return {"ok": False, "szoveg": hibak[-1][:300], "ido": ido, "azon": ido}
        if self.verzio == uj:                     # nincs záró sor, de az új verzió fut: a csere megtörtént
            return {"ok": True, "szoveg": f"{regi} → {uj}", "ido": ido, "azon": ido}
        if self._ora() - ujabb < FRISS_NAPLO_MP:  # a csere még folyhat (az új példány a ✅ sor előtt indul)
            return None
        return {"ok": False, "szoveg": "a frissítés nem fejeződött be (nincs záró sor a naplóban); a régi verzió maradt",
                "ido": ido, "azon": ido}

    def nyugta(self) -> None:
        eredmeny = self._naplo_eredmeny(None)
        if eredmeny is not None:
            self._ir(nyugtazott=eredmeny["azon"])

    # --- a felületnek
    def allapot(self, hatter: bool = False, kutatas_fut: bool = False) -> dict:
        """A `GET /api/frissites` válasza. `hatter=True` (csak a GET): ha az auto be van kapcsolva, és az utolsó keresés
        több mint 24 órája volt, a keresés háttérszálon indul. Belső buildben semmi nem fut, semmi nem íródik."""
        ures = {"elerheto": False, "verzio": self.verzio, "legfrissebb": None, "uj": False, "utolso_kereses": None,
                "auto": False, "hely_irhato": False, "parancs": "", "jegyzet_url": "", "utolso_eredmeny": None,
                "hiba": None, "keres_folyamatban": False, "kutatas_fut": False}
        if not self.elerheto():
            return ures
        if hatter:
            self._takarit_futo()                     # a futó verzióval azonos / régebbi letöltések törlése (egyszer folyamatonként)
        a = self._olvas()
        uj = False
        if a["legfrissebb"]:
            try:
                uj = osszevet(a["legfrissebb"], self.verzio) > 0
            except FrissitesHiba:
                uj = False
        if hatter and a["auto"] and self._keres_esedekes(a["utolso_kereses"]):
            self._hatter_keres()
        return {"elerheto": True, "verzio": self.verzio, "legfrissebb": a["legfrissebb"], "uj": uj,
                "utolso_kereses": iso(a["utolso_kereses"]), "auto": a["auto"],
                "hely_irhato": hely_irhato(self.mappa(), self._fajl), "parancs": PARANCS, "jegyzet_url": JEGYZET_URL,
                "utolso_eredmeny": self._naplo_eredmeny(a["nyugtazott"]), "hiba": a["hiba"],
                "keres_folyamatban": self._keres_folyik, "kutatas_fut": bool(kutatas_fut)}

    def _keres_esedekes(self, fajlbol) -> bool:
        """Esedékes-e a háttér-keresés: az utolsó PRÓBÁLKOZÁS (a folyamat memóriájában is jegyezve, így nem írható állapotfájlnál
        sem próbál újra 24 órán belül) és az állapotfájl ideje közül a frissebb számít."""
        most = self._ora()
        utolso = [t for t in (fajlbol, self._utolso_probalkozas) if t is not None]
        if not utolso:
            return True
        t = max(utolso)
        return most - t > NAPONTA or t > most + 3600

    def _takarit_futo(self) -> None:
        if self._takaritva:
            return
        self._takaritva = True
        try:
            self._takarit(self.letoltes_mappa(), self.verzio, futo=True)
        except (OSError, FrissitesHiba):
            pass

    def auto_allit(self, be: bool) -> None:
        self._ir(auto=bool(be))

    # --- keresés
    def legfrissebb(self) -> tuple:
        """(zipnév, verzió, sha256, alap-URL, a SHA256SUMS nyers bájtjai) — egy hálózati lekérés. Hiba: FrissitesHiba."""
        alap = alap_url()
        szoveg = _bajtok(alap + "/SHA256SUMS", self.idokorlat, MAX_SUMS)
        try:
            zipnev, verzio, sha = sums_elemez(szoveg.decode("utf-8"))
        except UnicodeDecodeError:
            raise FrissitesHiba("a SHA256SUMS nem szöveg") from None
        return zipnev, verzio, sha, alap, szoveg

    def keres(self) -> dict:
        """Most keres, és eltárolja az eredményt (siker: `legfrissebb`, hiba: `hiba` szöveg — az idő mindkét esetben).
        Egyszerre egy fut; ha már fut egy, FrissitesHiba(409)."""
        if not self.elerheto():
            raise FrissitesHiba("a belső példány a telepit.sh-val frissül", 409)
        if not self._futas.acquire(blocking=False):
            raise FrissitesHiba("már fut egy keresés vagy letöltés", 409)
        self._keres_folyik = True
        self._utolso_probalkozas = self._ora()
        try:
            try:
                _, verzio, _, _, _ = self.legfrissebb()
                verzio_szamok(self.verzio)                    # a mostani is értelmezhető kell legyen
                self._ir(utolso_kereses=self._ora(), legfrissebb=verzio, hiba=None)
            except FrissitesHiba as exc:
                self._ir(utolso_kereses=self._ora(), hiba=exc.uzenet)
            except OSError:
                raise FrissitesHiba("az állapotfájl nem írható", 500) from None
        finally:
            self._keres_folyik = False
            self._futas.release()
        return self.allapot()

    def _hatter_keres(self) -> None:
        if self.szal is not None and self.szal.is_alive():
            return
        if self._futas.locked():
            return

        def futtat() -> None:
            try:
                self.keres()
            except (FrissitesHiba, OSError):
                pass
            finally:
                self._keres_folyik = False
        self.szal = threading.Thread(target=futtat, name="frissites-keres", daemon=True)
        self._keres_folyik = True                              # a GET már így látja; a keres() maga is beállítja
        self.szal.start()

    def var(self, mp: float = 10.0) -> None:
        """A háttér-keresés szálának bevárása (a tesztnek)."""
        if self.szal is not None:
            self.szal.join(mp)

    # --- letöltés
    def letolt(self, kutatas_fut: bool = False) -> dict:
        """Letölti a legfrissebb zipet és a SHA256SUMS-t egy ideiglenes mappába, ellenőrzi a sha256-ot, és csak egyezésnél
        nevezi át `…/frissites/<verzió>/`-ra (SHA256SUMS + zip, más semmi). Eltérésnél / hibánál semmi nem marad, a többi
        verzió-mappa érintetlen. Siker után a régebbi verziók mappái törlődnek. → `{"kesz": True, "verzio": …}`."""
        if not self.elerheto():
            raise FrissitesHiba("a belső példány a telepit.sh-val frissül", 409)
        if kutatas_fut:
            raise FrissitesHiba("fut egy Kutasd ki — várd meg, vagy állítsd le", 409)
        if not self._futas.acquire(blocking=False):
            raise FrissitesHiba("már fut egy keresés vagy letöltés", 409)
        try:
            return self._letolt()
        finally:
            self._futas.release()

    def _letolt(self) -> dict:
        zipnev, verzio, sha, alap, szoveg = self.legfrissebb()                    # ugyanaz a fájl kerül a mappába, amit elemeztünk
        if osszevet(verzio, self.verzio) <= 0:
            raise FrissitesHiba(f"nincs újabb verzió (a legfrissebb: {verzio})", 409)
        kocka = hashlib.sha256()
        gyoker = self.letoltes_mappa()
        try:
            gyoker.mkdir(parents=True, exist_ok=True)
            tmp = Path(tempfile.mkdtemp(dir=str(gyoker), prefix=".letoltes-"))
        except OSError:
            raise FrissitesHiba("a letöltési mappa nem hozható létre", 500) from None
        try:
            hatar = time.monotonic() + LETOLT_ORAKORLAT
            with _megnyit(alap + "/" + zipnev, self.idokorlat) as v, open(tmp / zipnev, "wb") as f:
                meret = 0
                while True:
                    try:
                        darab = v.read(1 << 20)
                    except (socket.timeout, TimeoutError):
                        raise FrissitesHiba("a kiadás-szerver nem válaszolt időben") from None
                    except OSError:
                        raise FrissitesHiba("a letöltés megszakadt") from None
                    if not darab:
                        break
                    meret += len(darab)
                    if meret > MAX_ZIP or time.monotonic() > hatar:
                        raise FrissitesHiba("a letöltés túl nagy vagy túl lassú, eldobtam")
                    kocka.update(darab)
                    f.write(darab)
            if kocka.hexdigest() != sha:
                raise FrissitesHiba("a letöltött csomag ellenőrző összege nem egyezik, ezért eldobtam; semmi nem változott")
            (tmp / "SHA256SUMS").write_bytes(szoveg)
            cel = gyoker / verzio
            regi = None
            if cel.exists():                                    # korábbi, azonos verziójú letöltés: csak az ellenőrzött csere után törlődik
                regi = gyoker / f".regi-{os.getpid()}-{verzio}"
                shutil.rmtree(regi, ignore_errors=True)
                os.rename(cel, regi)
            os.rename(tmp, cel)
            tmp = None
            if regi is not None:
                shutil.rmtree(regi, ignore_errors=True)
        except OSError:
            raise FrissitesHiba("a letöltés mentése nem sikerült", 500) from None
        finally:
            if tmp is not None:
                shutil.rmtree(tmp, ignore_errors=True)
        self._takarit(gyoker, verzio)
        return {"kesz": True, "verzio": verzio}

    @staticmethod
    def _takarit(gyoker: Path, megtart: str, futo: bool = False) -> None:
        """A régebbi verziók mappái és a félbemaradt ideiglenes mappák törlése (a `naplo.txt` és az újabb/azonos marad).
        `futo=True`: a `megtart` a FUTÓ verzió — ez és a régebbiek is törlődnek (már nincs mire frissíteni belőlük)."""
        try:
            tartalom = list(gyoker.iterdir())
        except OSError:
            return
        for p in tartalom:
            try:
                if not p.is_dir() or p.is_symlink():
                    continue
                if _TELEPITHETO_MINTA.fullmatch(p.name):
                    if (p.name != megtart or futo) and osszevet(p.name, megtart) < (1 if futo else 0):
                        shutil.rmtree(p, ignore_errors=True)
                elif p.name.startswith((".letoltes-", ".regi-")) and time.time() - p.stat().st_mtime > 3600:
                    shutil.rmtree(p, ignore_errors=True)
            except (OSError, FrissitesHiba):
                continue
