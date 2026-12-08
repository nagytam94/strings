"""tarolo — a Strings táblák tárolása és ellenőrzése (`redstring/1`, 2026-11-17).

Egy tábla = egy JSON-fájl: `<adatmappa>/tablak/<név>.json`. Az írás zárolt (flock a `tablak` mappa fájlleírón),
atomi (mkstemp + os.replace), optimista egyidejűség-kezeléssel (`elozo` = a fájl változata; eltérésnél `Utkozes`).
Felülírás előtt a lecserélt állapot előzménybe kerül (`<adatmappa>/mentesek/<név>/`), sikeres írás után a
`<név>.md` Markdown-tükör is frissül. Csak stdlib, Python 3.9-kompatibilis.
"""
from __future__ import annotations

import calendar
import errno
import fcntl
import hashlib
import json
import math
import os
import re
import stat
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib import parse as _urlparse

from . import linkek as _linkek

FORMATUM = "redstring/1"
ALAP_TABLA = "fo"

NEV_MINTA = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
ID_MINTA = re.compile(r"[A-Za-z0-9_-]{1,64}")
JELOLES_ID_MINTA = re.compile(r"[a-z0-9][a-z0-9-]{0,23}")
MENTES_ID_MINTA = re.compile(r"(\d{8}T\d{6}Z)-([0-9a-f]{16})")

MAX_BAJT = 4_000_000
MAX_KARTYA = 2000
MAX_PONT = 300
MAX_LINK = 50
MAX_TU = 2000
MAX_MADZAG = 5000
MAX_JELOLES = 20
MAX_KERET = 60
MAX_KOORD = 10_000_000
LINK_TIPUSOK = ("youtube", "drive-fajl", "drive-mappa", "google-doc", "mappa", "web", "fajl", "kep", "pinterest",
                "pinterest-tabla")
TU_MERETEK = ("fo", "jelzo")
KEP_AZON_MINTA = re.compile(r"[0-9a-f]{16}\.(?:png|jpg|gif|webp)")
KEP_URL_ELOTAG = "csatolmany/"
PIN_AZON_MINTA = re.compile(r"[0-9]{1,32}")
MADZAG_FAJTAK = ("madzag", "ag")
MADZAG_JELLEGEK = ("felteves", "ellentmond")        # csak `fajta: "madzag"` mellett; hiánya = sima kapcsolat
# A tű és a szabad madzag színe (zárt készlet: kulcs → magyar név). Tűn a `piros` az alap (a normalizáló elhagyja),
# madzagon a `piros` TÁROLT érték (felülírja a tűtől örökölt automatikus színt).
SZINEK = {"piros": "piros", "narancs": "narancs", "sarga": "sárga", "zold": "zöld", "turkiz": "türkiz",
          "kek": "kék", "lila": "lila", "szurke": "szürke"}
KERET_ID_MINTA = re.compile(r"c-[a-z0-9]{10}")
PIN_TABLA_AZON_MINTA = re.compile(r"(?!\.+/)[A-Za-z0-9_.-]{1,60}/(?!\.+$)[A-Za-z0-9_.%-]{1,120}")
KERET_SZEL = (120, 6000)
KERET_MAG = (80, 6000)

MENTES_KOZ_MP = 300          # a legfrissebb mentésnél régebbi → új mentés (b)
MENTES_NAPOK = 7             # ennél régebbi mentésekből naponta csak a legfrissebb marad
MENTES_MAX = 400             # ennyinél több mentés nem marad

# Foglalt táblanevek: a `tablak/<név>.md` Markdown-tükör neve NEM lehet memória- / ügynök-utasításfájl, amit egy program
# magától betölt (kis-nagybetűtől függetlenül: a Mac alapkötete kis-nagybetű-érzéketlen, a `claude.md` ott a `CLAUDE.md`).
# claude → CLAUDE.md (Claude Code beágyazott memória) · agents / agent → AGENTS.md (Codex és más ügynökök) · gemini → GEMINI.md
# (Gemini CLI) · qwen → QWEN.md (Qwen Code) · warp → WARP.md (Warp) · skill → SKILL.md (ügynök-skill) · readme → README.md
# (kötet- / mappaleíró, a szerkesztők és a tárhelyek betöltik). A létrehozás hangos hiba; a már létező ilyen nevű táblának nincs tükre.
FOGLALT_NEVEK = frozenset({"claude", "agents", "agent", "gemini", "qwen", "warp", "skill", "readme"})
TUKOR_JELZO = "<!-- Strings tükör — automatikusan íródik, ne szerkeszd"          # a saját tükör azonosító jele (a 2. sor eleje)

KOVETKEZO_ALAP = "alap"      # a mutató `kovetkezo` értéke: vissza a ~/RedString alapmappához

ALAP_JELOLESEK = [{"id": "kutatas", "nev": "Kutatást igényel"}]


class TablaHiba(ValueError):
    """Érvénytelen tábla vagy név (a kliens hibája → 400)."""


class Utkozes(Exception):
    """A tábla közben megváltozott: az `elozo` nem az aktuális változat (→ 409)."""

    def __init__(self, aktualis: str | None) -> None:
        super().__init__(f"a tábla közben megváltozott (aktuális változat: {aktualis})")
        self.aktualis = aktualis


# --------------------------------------------------------------------------------------------- alapok

def mutato_ut() -> Path:
    """A választott adatmappa mutató-fájlja (a Beállítások mappa-cseréje írja): `~/Library/Application Support/Strings/mappa.json`."""
    return Path.home() / "Library" / "Application Support" / "Strings" / "mappa.json"


def bin_parancs() -> str:
    """A `redstring` parancs TELJES útja ehhez a telepítéshez (a bundle-ben: `…/Strings.app/Contents/Resources/app/bin/redstring`),
    hogy a hibaüzenetben szereplő parancs akkor is másolható, ha a `PATH`-ban nincs. Ha a fájl nincs meg: `redstring`."""
    ut = Path(__file__).resolve().parent.parent / "bin" / "redstring"
    if not ut.is_file():
        return "redstring"
    szoveg = str(ut)
    return f'"{szoveg}"' if " " in szoveg else szoveg


def _mutato_adat() -> dict:
    """A mutató tartalma: `{"aktiv": út?, "kovetkezo": út | "alap"?}`. HIÁNYZÓ fájl → üres (nincs választás); SÉRÜLT / olvashatatlan /
    értelmezhetetlen fájl → `MutatoHiba` (hangos: nincs csendes visszaesés az alapmappára, ahol a felhasználó üres táblát látna). A régi
    `{"mappa": út}` alakot `aktiv`-ként olvassuk."""
    ut = mutato_ut()
    try:
        bajtok = _biztos_olvas(ut)
        if bajtok is None:
            return {}
        if len(bajtok) > 4000:
            raise ValueError("túl nagy")
        obj = json.loads(bajtok.decode("utf-8"))
        if not isinstance(obj, dict):
            raise ValueError("nem objektum")
        kimenet = {}
        for mezo, kulcsok in (("aktiv", ("aktiv", "mappa")), ("kovetkezo", ("kovetkezo",))):
            kulcs = next((k for k in kulcsok if k in obj), None)
            if kulcs is None:
                continue
            ertek = obj[kulcs]
            if mezo == "kovetkezo" and ertek == KOVETKEZO_ALAP:
                kimenet[mezo] = ertek
            elif isinstance(ertek, str) and ertek and "\x00" not in ertek and os.path.isabs(ertek):
                # `..`-t tartalmazó utat NEM normalizálunk szövegesen (szimlink után mást jelentene): az ellenőrző oldja fel
                kimenet[mezo] = ertek if ".." in Path(ertek).parts else os.path.normpath(ertek)
            else:
                raise ValueError(f"érvénytelen „{kulcs}” érték")
    except (OSError, ValueError, UnicodeDecodeError, TablaHiba, RecursionError) as exc:
        raise MutatoHiba(ut, str(exc)) from None
    return kimenet


def _mutato_ir(adat: dict) -> None:
    ut = mutato_ut()
    if not adat:
        try:
            ut.unlink()
        except FileNotFoundError:
            pass
        return
    mkdir_0700(ut.parent)
    _atomi_ir(ut, (json.dumps(adat, ensure_ascii=False) + "\n").encode("utf-8"))


def alapmappa_ut() -> Path:
    """Az alapmappa útja: `~/RedString` (maga lehet szimlink; ellenőrzése: `adatmappa_ellenoriz`)."""
    return Path.home() / "RedString"


def mutato_olvas() -> str | None:
    """Az AKTÍV (az app indításakor érvényesített) választott mappa útja, vagy None (= az alap `~/RedString`)."""
    return _mutato_adat().get("aktiv")


def mutato_kovetkezo() -> str | None:
    """A panelben kért, de még nem érvényesített mappa útja; `KOVETKEZO_ALAP` = vissza az alapmappához; None = nincs kérés."""
    return _mutato_adat().get("kovetkezo")


def mutato_ir(mappa: Path) -> None:
    """A panel választása: CSAK a `kovetkezo` íródik (atomi); az `aktiv` — és így a CLI célja — nem változik az app újraindításáig."""
    feloldott = adatmappa_ellenoriz(Path(mappa))      # a közös szabály; a mutatóba a FELOLDOTT (ellenőrzött) út kerül, nem a nyers szöveg
    adat = _mutato_adat()
    adat["kovetkezo"] = str(feloldott)
    _mutato_ir(adat)


def mutato_alapra() -> None:
    """„Vissza az alapmappához” a panelből: kétlépcsős, mint a csere (a `kovetkezo` az alap). Adat nem törlődik."""
    adatmappa_ellenoriz(alapmappa_ut())               # az alapra váltás is a teljes ellenőrzést futtatja
    adat = _mutato_adat()
    if "aktiv" not in adat:
        adat.pop("kovetkezo", None)
    else:
        adat["kovetkezo"] = KOVETKEZO_ALAP
    _mutato_ir(adat)


def mutato_visszaallit() -> None:
    """Az `aktiv` és a `kovetkezo` törlése (a mutató fájlja törlődik; adatmappához nem nyúl). A CLI `mappa-alap` használja."""
    adatmappa_ellenoriz(alapmappa_ut())               # a visszaváltás az alapra a TELJES ellenőrzést futtatja (a hibás alapra nem váltunk)
    _mutato_ir({})


def mutato_leptet() -> str | None:
    """Az app indulásakor: a `kovetkezo` → `aktiv`, DE csak ha a mappa létezik és írható (különben marad következő, az aktív nem
    változik). Az `alap` kérés az aktívat törli. A most érvényesített mappa útja (None: nem lépett)."""
    adat = _mutato_adat()
    kov = adat.get("kovetkezo")
    if kov is None:
        return None
    if kov == KOVETKEZO_ALAP:
        adatmappa_ellenoriz(alapmappa_ut())           # az alapra lépés is ugyanazt a teljes ellenőrzést kapja
        _mutato_ir({})
        return str(alapmappa_ut())
    if os.path.isdir(kov) and os.access(kov, os.W_OK | os.X_OK):
        feloldott = str(adatmappa_ellenoriz(Path(kov)))   # rejtett komponensű / szimlinkes (akár beágyazott, akár lógó) mappát nem aktiválunk (hangos hiba)
        _mutato_ir({"aktiv": feloldott})
        return feloldott
    return None


class MappaHiba(Exception):
    """Az `aktiv` választott adatmappa nem érhető el (kihúzott meghajtó, törölt mappa): nincs csendes visszaesés az alapra."""

    def __init__(self, ut: str) -> None:
        self.ut = ut
        super().__init__(
            f"a választott adatmappa nem érhető el: {ut}. Csatlakoztasd újra (pl. a külső meghajtót), vagy állítsd vissza az "
            f"alapmappát (`{bin_parancs()} mappa-alap`: csak a választást törli, adatot nem), majd a Beállításokban válassz másikat.")


class MutatoHiba(MappaHiba):
    """A mappa-mutató (`mappa.json`) sérült vagy nem olvasható: hangos hiba, nem esünk vissza csendben az alapmappára."""

    def __init__(self, ut: object, ok: str = "") -> None:
        Exception.__init__(
            self,
            f"a mappa-mutató ({ut}) sérült vagy nem olvasható{f' ({ok})' if ok else ''}, ezért nem tudom, melyik az adatmappád. "
            f"A táblák nem sérültek. Állítsd vissza az alapmappát (`{bin_parancs()} mappa-alap`: csak a választást törli, adatot nem), "
            f"majd a Beállításokban válaszd újra a mappát.")
        self.ut = str(ut)


SAJAT_ALKONYVTARAK = ("tablak", "mentesek", "csatolmanyok", "export", "kutatas")


class AlkonyvtarHiba(TablaHiba, MappaHiba):
    """Az adatmappa egy saját alkönyvtára (tablak, mentesek, csatolmanyok, export, kutatas) szimlink vagy nem mappa: a tároló
    nem követi (a választott gyökéren kívülre olvasna / írna), hangos hiba — nincs csendes továbblépés."""

    def __init__(self, ut: object, nev: str, ok: str) -> None:
        Exception.__init__(
            self,
            f"az adatmappa „{nev}” alkönyvtára {ok}: {ut}. Nem követem (a választott mappán kívülre mutatna). "
            f"Töröld vagy cseréld le valódi mappára, vagy állítsd vissza az alapmappát (`{bin_parancs()} mappa-alap`: csak a "
            f"választást törli, adatot nem).")
        self.ut = str(ut)


def _alkonyvtar_rendben(ut: Path, nev: str) -> bool:
    """Igaz, ha az `ut` létezik és valódi mappa; hamis, ha nincs. Szimlink / nem mappa: `AlkonyvtarHiba` (lstat, nem követ)."""
    try:
        mod = os.lstat(ut).st_mode
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise AlkonyvtarHiba(ut, nev, f"nem vizsgálható ({type(exc).__name__})") from None
    if stat.S_ISLNK(mod):
        raise AlkonyvtarHiba(ut, nev, "szimlink")
    if not stat.S_ISDIR(mod):
        raise AlkonyvtarHiba(ut, nev, "nem mappa")
    return True


def alfa_ellenoriz(mappa: Path, *reszek: str) -> Path:
    """Egy saját alkönyvtár MÉLYEBB útja (pl. `mentesek/<tábla>`): a láncban minden LÉTEZŐ szint valódi mappa legyen
    (lstat; szimlink / nem mappa → `AlkonyvtarHiba`). Írás / törlés ELŐTT hívandó. Visszaadja a teljes utat."""
    ut = alkonyvtarak_ellenoriz(Path(mappa))
    for i, resz in enumerate(reszek):
        ut = ut / resz
        _alkonyvtar_rendben(ut, "/".join(reszek[:i + 1]))
    return ut


def alfa_mely(mappa: Path, *reszek: str) -> Path:
    """FUTÁS KÖZBENI író művelet előtt (tábla-mentés, mentések, csatolmány, kutatás, export): az érintett ALFA — `reszek` szerinti
    (pl. `tablak`, `mentesek/<tábla>`, `csatolmanyok/<tábla>`, `kutatas/<tábla>`, `export`) — MÉLY ellenőrzése: a lánc minden
    létező szintje valódi mappa (lstat), és a teljes alfa bármely mélységében nincs szimlink (az indulás UTÁN betett
    `export/a/b/link` is hangos hibát ad, nem követjük). Visszaadja a teljes (feloldott gyökerű) utat."""
    ut = alfa_ellenoriz(mappa, *reszek)
    if os.path.lexists(ut):
        _alfa_bejar(ut, "/".join(reszek), md_szimlink_ok=(reszek == ("tablak",)))
    return ut


def _alfa_bejar(gyoker: Path, nev: str, md_szimlink_ok: bool = False) -> None:
    """A saját alkönyvtár fája, bármely mélységig: BÁRMELY szimlink (mappára, fájlra, lógó) → `AlkonyvtarHiba` — a Strings
    saját fájljai közönségesek, a szimlink idegen kéz nyoma, és a gyökéren kívülre olvasna / írna. A bejárás maga sem követ."""
    verem = [(gyoker, nev)]
    while verem:
        ut, jel = verem.pop()
        try:
            with os.scandir(ut) as it:
                bejegyzesek = list(it)
        except OSError as exc:
            raise AlkonyvtarHiba(ut, jel, f"nem járható be ({type(exc).__name__})") from None
        for e in bejegyzesek:
            if e.is_symlink():
                if md_szimlink_ok and ut == gyoker and e.name.endswith(".md") and not e.is_dir():
                    continue       # `tablak/<név>.md`: a tükör-író sosem követi (O_NOFOLLOW, nem-saját → nem ír felül); a JSON-mentés nem akad el rajta
                raise AlkonyvtarHiba(e.path, f"{jel}/{e.name}", "szimlink")
            if e.is_dir(follow_symlinks=False):
                verem.append((Path(e.path), f"{jel}/{e.name}"))


class RejtettMappaHiba(TablaHiba, MappaHiba):
    """Az adatmappa útja (megadott vagy feloldott) rejtett (`.`-tal kezdődő) komponenst tartalmaz: hangos hiba."""

    def __init__(self, ut: object, resz: str) -> None:
        Exception.__init__(
            self,
            f"az adatmappa útja rejtett mappát tartalmaz ({resz}): {ut}. Ilyet nem fogadok el adatmappának (a `.claude`, `.config` "
            f"stb. tartalmát más programok betölthetik). Válassz rejtett részt nem tartalmazó mappát, vagy állítsd vissza az "
            f"alapmappát (`{bin_parancs()} mappa-alap`: csak a választást törli, adatot nem).")
        self.ut = str(ut)
        self.resz = resz


def feloldott_ut(ut: str) -> str:
    """A mappa útjának EGYETLEN feloldása: `~` kifejtve, `os.path.realpath` (a szimlinkeket a `..` ELŐTT oldja fel, ahogy az OS is;
    az `os.path.abspath` a `..`-t szimlink-feloldás nélkül, szövegesen tüntetné el, és az ellenőrzés más utat látna, mint az írás)."""
    return os.path.realpath(os.path.expanduser(ut))


def rejtett_komponens(ut: str) -> str | None:
    """A megadott (`~` kifejtve, `.`/`..` NEM kiejtve) ÉS a szimlinkek után feloldott (realpath) út első `.`-tal kezdődő
    komponense, vagy None. Rejtett mappa (`~/.claude`, `.claude/rules`, `.skip/../x`, `alias/..`, ha az alias rejtett mappa gyermeke …)
    nem lehet adatmappa: a Claude Code stb. a tartalmát betölthetné."""
    kifejtett = os.path.expanduser(ut)
    if not os.path.isabs(kifejtett):
        kifejtett = os.path.join(os.getcwd(), kifejtett)
    for alak in (kifejtett, os.path.realpath(kifejtett)):
        for resz in Path(alak).parts:
            if resz.startswith(".") and resz not in (".", ".."):
                return resz
    return None


def adatmappa_ellenoriz(mappa: Path, melyen: bool = True) -> Path:
    """AZ egyetlen közös adatmappa-ellenőrző: MINDEN mappa-forrás (alapmappa, `REDSTRING_MAPPA`, mutató `aktiv`/`kovetkezo`,
    `--mappa`, Beállítások-csere, visszaváltás az alapra, kutató munkás, szerver) ugyanezt a szabályt futtatja.
      1. Rejtett útkomponens (`.claude`, `.config` …) sem a megadott, sem a feloldott (realpath) úton → `RejtettMappaHiba`.
      2. A saját alkönyvtárak (`SAJAT_ALKONYVTARAK`) egyike sem szimlink / nem mappa → `AlkonyvtarHiba` (lstat, nem követ;
         a lógó szimlink is hiba). `melyen=True` (alap): a teljes fájukban, bármely mélységben, bármely szimlink.
         `melyen=False` (a minden-írás-előtti gyors ág): csak a közvetlen alkönyvtárak.
    A hiányzó alkönyvtárat nem kifogásolja (a tároló 0700-zal létrehozza). Az adatmappa MAGA lehet szimlink (a tulajdonos
    döntése), de a feloldott útja sem rejtett.
    VISSZAADJA a FELOLDOTT (realpath) mappát: az ellenőrzés és MINDEN további írás ezen az egy úton megy (a hívó ezt használja,
    ne az eredeti szöveget — különben az ellenőrzés és az írás más útra oldódhat, pl. `alias/..`)."""
    resz = rejtett_komponens(str(mappa))
    if resz:
        raise RejtettMappaHiba(mappa, resz)
    feloldott = Path(feloldott_ut(str(mappa)))
    resz = rejtett_komponens(str(feloldott))
    if resz:
        raise RejtettMappaHiba(mappa, resz)
    for nev in SAJAT_ALKONYVTARAK:
        ut = feloldott / nev
        if _alkonyvtar_rendben(ut, nev) and melyen:
            _alfa_bejar(ut, nev)
    return feloldott


def alkonyvtarak_ellenoriz(mappa: Path, melyen: bool = False) -> Path:
    """Az `adatmappa_ellenoriz` gyors (alapból sekély) alakja — minden írás / olvasás előtt (a rejtett-komponens szabály is fut).
    Visszaadja a feloldott mappát."""
    return adatmappa_ellenoriz(mappa, melyen)


def adatmappa_hiba(mappa: Path) -> str | None:
    """None, ha a `mappa` MÁR LÉTEZŐ, érvényes Strings-adatmappa; különben a miért (szöveg). Ismérv: van valódi `tablak/`
    könyvtára (nem szimlink), benne legalább egy szabályos nevű, közönséges `<név>.json`, amely érvényes táblaként beolvasható.
    Nem ír és nem hoz létre semmit. Az író CLI-alparancsok kifejezett `--mappa`-ja csak ilyet fogad el."""
    mappa = Path(mappa)
    tablak = mappa / "tablak"
    try:
        mod = os.lstat(tablak).st_mode
    except OSError:
        return "nincs benne `tablak/` mappa"
    if not stat.S_ISDIR(mod):
        return "a `tablak` nem valódi mappa"
    try:
        nevek = sorted(n[:-5] for n in os.listdir(tablak) if n.endswith(".json") and nev_rendben(n[:-5]))
    except OSError:
        return "a `tablak/` nem olvasható"
    for nev in nevek:
        try:
            olvas(mappa, nev)
            return None
        except (FileNotFoundError, TablaHiba, OSError, ValueError):
            continue
    return "a `tablak/` nem tartalmaz érvényes táblát"


def alap_mappa() -> Path:
    """Az adatmappa: `REDSTRING_MAPPA` környezeti változó, különben a Beállításokban választott AKTÍV mappa (mutató), különben
    `~/RedString`. A választott mappa hiánya `MappaHiba` (hangos): sosem esik vissza csendben az alapra. MINDHÁROM forrás
    ugyanazt a közös ellenőrzést kapja (`adatmappa_ellenoriz`: rejtett útkomponens, szimlinkes saját alfa)."""
    env = os.environ.get("REDSTRING_MAPPA")
    if env:
        return adatmappa_ellenoriz(Path(os.path.expanduser(env)))
    aktiv = mutato_olvas()
    if aktiv:
        if not os.path.isdir(aktiv):
            raise MappaHiba(aktiv)
        return adatmappa_ellenoriz(Path(aktiv))
    return adatmappa_ellenoriz(alapmappa_ut())


def kifejezett_mappa(nyers: str) -> Path:
    """A kifejezett `--mappa` (globális / alparancs-szintű) útja: ugyanaz a közös ellenőrzés, mint az alap_mappa forrásainál."""
    return adatmappa_ellenoriz(Path(os.path.expanduser(nyers)))


def nev_rendben(nev: object) -> bool:
    """Igaz, ha `nev` érvényes tábla-név (`[a-z0-9][a-z0-9-]{0,39}`)."""
    return isinstance(nev, str) and bool(NEV_MINTA.fullmatch(nev))


def nev_foglalt(nev: object) -> bool:
    """Igaz, ha a név (kis-nagybetűtől függetlenül) foglalt: a `<név>.md` tükör memória- / utasításfájl neve lenne."""
    return isinstance(nev, str) and nev.casefold() in FOGLALT_NEVEK


def _foglalt_uzenet(nev: str) -> str:
    return (f"a(z) „{nev}” táblanév foglalt: a hozzá tartozó `{nev}.md` tükör memória- / utasításfájl neve lenne "
            f"(foglalt: {', '.join(sorted(FOGLALT_NEVEK))}). Válassz másik nevet.")


def ures_tabla(cim: str = "Fő tábla") -> dict:
    """Üres, érvényes tábla."""
    return {"formatum": FORMATUM, "cim": cim, "nezet": {"kx": 0, "ky": 0, "nagyitas": 1},
            "jelolesek": [dict(j) for j in ALAP_JELOLESEK], "kartyak": [], "tuk": [], "madzagok": []}


def verzio(bajtok: bytes) -> str:
    """A fájl bájtjainak SHA-256-ja, az első 16 hexa karakter."""
    return hashlib.sha256(bajtok).hexdigest()[:16]


def sorosit(tabla: dict) -> bytes:
    """A lemezre írt alak (UTF-8, 1 szóköz behúzás, záró újsor)."""
    return (json.dumps(tabla, ensure_ascii=False, indent=1, allow_nan=False) + "\n").encode("utf-8")


# --------------------------------------------------------------------------------------- ellenőrzés

def _szam(ertek: object, hol: str, also: float, felso: float, tizedes: int = 2) -> float | int:
    if isinstance(ertek, bool) or not isinstance(ertek, (int, float)):
        raise TablaHiba(f"{hol}: szám kell")
    if isinstance(ertek, float) and not math.isfinite(ertek):
        raise TablaHiba(f"{hol}: véges szám kell")
    if not also <= ertek <= felso:
        raise TablaHiba(f"{hol}: {also}…{felso} között kell legyen")
    if isinstance(ertek, int):
        return ertek
    kerek = round(ertek, tizedes)
    return int(kerek) if kerek.is_integer() else kerek


def _szoveg(ertek: object, hol: str, maximum: int, minimum: int = 0) -> str:
    if not isinstance(ertek, str):
        raise TablaHiba(f"{hol}: szöveg kell")
    if len(ertek) > maximum:
        raise TablaHiba(f"{hol}: túl hosszú ({len(ertek)} > {maximum})")
    if len(ertek) < minimum:
        raise TablaHiba(f"{hol}: legalább {minimum} karakter kell")
    try:
        ertek.encode("utf-8")        # magányos surrogate: a lemezre írásnál hibát adna
    except UnicodeEncodeError as exc:
        raise TablaHiba(f"{hol}: érvénytelen Unicode-karakter") from exc
    return ertek


def _logikai(ertek: object, hol: str) -> bool:
    if not isinstance(ertek, bool):
        raise TablaHiba(f"{hol}: igaz/hamis kell")
    return ertek


def _objektum(ertek: object, hol: str) -> dict:
    if not isinstance(ertek, dict):
        raise TablaHiba(f"{hol}: objektum kell")
    return ertek


def _lista(ertek: object, hol: str, maximum: int) -> list:
    if not isinstance(ertek, list):
        raise TablaHiba(f"{hol}: lista kell")
    if len(ertek) > maximum:
        raise TablaHiba(f"{hol}: túl sok elem ({len(ertek)} > {maximum})")
    return ertek


def _kell(szotar: dict, kulcs: str, hol: str) -> object:
    if kulcs not in szotar:
        raise TablaHiba(f"{hol}.{kulcs}: hiányzik")
    return szotar[kulcs]


def _uj_azonosito(ertek: object, hol: str, idk: set) -> str:
    if not isinstance(ertek, str) or not ID_MINTA.fullmatch(ertek):
        raise TablaHiba(f"{hol}: érvénytelen azonosító")
    if ertek in idk:
        raise TablaHiba(f"{hol}: ismétlődő azonosító {ertek!r}")
    idk.add(ertek)
    return ertek


def _jelolesek(ertek: object, hol: str, jel_idk: set) -> list:
    nyers = _lista(ertek, hol, MAX_JELOLES)
    kimenet: list = []
    for i, j in enumerate(nyers):
        if not isinstance(j, str) or j not in jel_idk:
            raise TablaHiba(f"{hol}[{i}]: nem definiált jelölés")
        if j in kimenet:
            raise TablaHiba(f"{hol}[{i}]: ismétlődő jelölés {j!r}")
        kimenet.append(j)
    return kimenet


def _vegpont(ertek: object, hol: str, pontok_kartyankent: dict, tu_idk: set) -> dict:
    """Egy madzag-végpont: pontosan az egyik alak (kártya · kártya+pont · tű), létező elemre mutat."""
    vp = _objektum(ertek, hol)
    kulcsok = set(vp.keys())
    if kulcsok == {"tu"}:
        if not isinstance(vp["tu"], str) or vp["tu"] not in tu_idk:
            raise TablaHiba(f"{hol}.tu: nem létező tű")
        return {"tu": vp["tu"]}
    if kulcsok == {"kartya"} or kulcsok == {"kartya", "pont"}:
        if not isinstance(vp["kartya"], str) or vp["kartya"] not in pontok_kartyankent:
            raise TablaHiba(f"{hol}.kartya: nem létező kártya")
        if "pont" in vp:
            if not isinstance(vp["pont"], str) or vp["pont"] not in pontok_kartyankent[vp["kartya"]]:
                raise TablaHiba(f"{hol}.pont: nem létező pont, vagy nem ennek a kártyának a pontja")
            return {"kartya": vp["kartya"], "pont": vp["pont"]}
        return {"kartya": vp["kartya"]}
    raise TablaHiba(f"{hol}: a végpont pontosan egy alakú lehet: {{kartya}} · {{kartya, pont}} · {{tu}}")


def ervenyesit(obj: object) -> dict:
    """Ellenőrzött, normalizált MÁSOLAT (a bemenetet nem módosítja). Hibánál `TablaHiba`, a hely megnevezésével."""
    if not isinstance(obj, dict):
        raise TablaHiba("a tábla JSON-objektum kell legyen")
    if obj.get("formatum") != FORMATUM:
        raise TablaHiba(f"formatum: pontosan {FORMATUM!r} kell")
    cim = _szoveg(_kell(obj, "cim", "tabla"), "cim", 200)

    # nézet
    nezet_nyers = _objektum(obj["nezet"], "nezet") if "nezet" in obj else {"kx": 0, "ky": 0, "nagyitas": 1}
    nezet = {"kx": _szam(nezet_nyers.get("kx", 0), "nezet.kx", -MAX_KOORD, MAX_KOORD),
             "ky": _szam(nezet_nyers.get("ky", 0), "nezet.ky", -MAX_KOORD, MAX_KOORD),
             "nagyitas": _szam(nezet_nyers.get("nagyitas", 1), "nezet.nagyitas", 0.1, 4, tizedes=4)}

    # jelölés-definíciók
    jel_nyers = _lista(obj["jelolesek"], "jelolesek", MAX_JELOLES) if "jelolesek" in obj \
        else [dict(j) for j in ALAP_JELOLESEK]
    jelolesek: list = []
    jel_idk: set = set()
    for i, j in enumerate(jel_nyers):
        hol = f"jelolesek[{i}]"
        j = _objektum(j, hol)
        jid = j.get("id")
        if not isinstance(jid, str) or not JELOLES_ID_MINTA.fullmatch(jid):
            raise TablaHiba(f"{hol}.id: érvénytelen jelölés-azonosító")
        if jid in jel_idk:
            raise TablaHiba(f"{hol}.id: ismétlődő jelölés-azonosító {jid!r}")
        jel_idk.add(jid)
        uj = {"id": jid, "nev": _szoveg(_kell(j, "nev", hol), f"{hol}.nev", 60, 1)}
        if "jel" in j:
            uj["jel"] = _szoveg(j["jel"], f"{hol}.jel", 3)
        jelolesek.append(uj)

    idk: set = set()          # kártya, pont, link, tű, madzag közös névtere

    # kártyák
    kartyak: list = []
    pontok_kartyankent: dict = {}
    for i, k in enumerate(_lista(_kell(obj, "kartyak", "tabla"), "kartyak", MAX_KARTYA)):
        hol = f"kartyak[{i}]"
        k = _objektum(k, hol)
        kid = _uj_azonosito(k.get("id"), f"{hol}.id", idk)
        uj = {"id": kid,
              "x": _szam(_kell(k, "x", hol), f"{hol}.x", -MAX_KOORD, MAX_KOORD),
              "y": _szam(_kell(k, "y", hol), f"{hol}.y", -MAX_KOORD, MAX_KOORD),
              "szel": _szam(k.get("szel", 260), f"{hol}.szel", 160, 800),
              "cim": _szoveg(k.get("cim", ""), f"{hol}.cim", 500),
              "jelolesek": _jelolesek(k.get("jelolesek", []), f"{hol}.jelolesek", jel_idk)}
        if "rogzitett" in k and _logikai(k["rogzitett"], f"{hol}.rogzitett"):
            uj["rogzitett"] = True
        if "forras" in k:
            uj["forras"] = _szoveg(k["forras"], f"{hol}.forras", 40, 1)
        if "uj" in k and _logikai(k["uj"], f"{hol}.uj"):
            uj["uj"] = True
        if "javaslat" in k and _logikai(k["javaslat"], f"{hol}.javaslat"):
            uj["javaslat"] = True
        pontok: list = []
        pont_idk: set = set()
        for pi, p in enumerate(_lista(k.get("pontok", []), f"{hol}.pontok", MAX_PONT)):
            phol = f"{hol}.pontok[{pi}]"
            p = _objektum(p, phol)
            pid = _uj_azonosito(p.get("id"), f"{phol}.id", idk)
            pont_idk.add(pid)
            szint = p.get("szint", 0)
            if isinstance(szint, bool) or not isinstance(szint, int) or not 0 <= szint <= 3:
                raise TablaHiba(f"{phol}.szint: egész szám kell 0…3 között")
            pontok.append({"id": pid, "szoveg": _szoveg(_kell(p, "szoveg", phol), f"{phol}.szoveg", 4000),
                           "szint": szint, "jelolesek": _jelolesek(p.get("jelolesek", []), f"{phol}.jelolesek", jel_idk)})
        uj["pontok"] = pontok
        linkek: list = []
        for li, lk in enumerate(_lista(k.get("linkek", []), f"{hol}.linkek", MAX_LINK)):
            lhol = f"{hol}.linkek[{li}]"
            lk = _objektum(lk, lhol)
            lid = _uj_azonosito(lk.get("id"), f"{lhol}.id", idk)
            tipus = lk.get("tipus")
            if tipus not in LINK_TIPUSOK:
                raise TablaHiba(f"{lhol}.tipus: csak {list(LINK_TIPUSOK)} lehet")
            url = _szoveg(_kell(lk, "url", lhol), f"{lhol}.url", 2000, 1)
            if tipus in ("mappa", "fajl"):
                if not url.startswith("/"):
                    raise TablaHiba(f"{lhol}.url: a {tipus}-linknek abszolút helyi út kell")
                if tipus == "fajl" and "\x00" in url:
                    raise TablaHiba(f"{lhol}.url: az út NUL karaktert tartalmaz")
            elif tipus == "kep":
                azon = lk.get("azon")
                if not isinstance(azon, str) or not KEP_AZON_MINTA.fullmatch(azon):
                    raise TablaHiba(f"{lhol}.azon: a kép-linknek <16 hexa>.<png|jpg|gif|webp> azonosító kell")
                if url != KEP_URL_ELOTAG + azon:
                    raise TablaHiba(f"{lhol}.url: a kép-link url-je pontosan csatolmany/<azon> lehet")
            elif tipus in ("pinterest", "pinterest-tabla"):
                if not url[:8].lower().startswith("https://"):
                    raise TablaHiba(f"{lhol}.url: https:// kell")
                if tipus == "pinterest-tabla":
                    try:
                        pin_host = _urlparse.urlsplit(url).hostname
                    except ValueError:
                        pin_host = None
                    if not pin_host or not _linkek.pinterest_host(pin_host):
                        raise TablaHiba(f"{lhol}.url: a pinterest-tabla linknek Pinterest-hoszt kell")
            elif not url[:8].lower().startswith(("http://", "https://")):
                raise TablaHiba(f"{lhol}.url: http:// vagy https:// kell")
            ul = {"id": lid, "url": url, "tipus": tipus}
            if lk.get("cim") is not None:           # a null = hiányzó (a /api/link is így adja)
                ul["cim"] = _szoveg(lk["cim"], f"{lhol}.cim", 300)
            if tipus not in ("fajl", "kep") and lk.get("kep") is not None:     # fajl / kep: nincs `kep` mező (eldobjuk)
                kep = _szoveg(lk["kep"], f"{lhol}.kep", 2000)
                if not kep.startswith("https://"):
                    raise TablaHiba(f"{lhol}.kep: csak https:// kezdetű lehet")
                if tipus == "pinterest-tabla" and not _linkek.pin_kep_rendben(kep):
                    raise TablaHiba(f"{lhol}.kep: a pinterest-tabla képe csak a pinimg.com hosztról jöhet")
                ul["kep"] = kep
            if tipus == "kep":
                ul["azon"] = lk["azon"]
            elif tipus == "pinterest":
                if lk.get("azon") is not None:
                    azon = _szoveg(lk["azon"], f"{lhol}.azon", 32)
                    if not PIN_AZON_MINTA.fullmatch(azon):
                        raise TablaHiba(f"{lhol}.azon: a pin-azonosító 1–32 számjegy")
                    ul["azon"] = azon
            elif tipus == "pinterest-tabla":
                azon = lk.get("azon")
                if not isinstance(azon, str) or not PIN_TABLA_AZON_MINTA.fullmatch(azon):
                    raise TablaHiba(f"{lhol}.azon: a pinterest-tabla azonosítója <felhasználó>/<tábla> kell")
                ul["azon"] = azon
            elif tipus != "fajl" and lk.get("azon") is not None:                # fajl: nincs `azon` (eldobjuk)
                ul["azon"] = _szoveg(lk["azon"], f"{lhol}.azon", 300)
            linkek.append(ul)
        uj["linkek"] = linkek
        pontok_kartyankent[kid] = pont_idk
        kartyak.append(uj)

    # tűk
    tuk: list = []
    tu_idk: set = set()
    for i, t in enumerate(_lista(_kell(obj, "tuk", "tabla"), "tuk", MAX_TU)):
        hol = f"tuk[{i}]"
        t = _objektum(t, hol)
        tid = _uj_azonosito(t.get("id"), f"{hol}.id", idk)
        tu_idk.add(tid)
        ut = {"id": tid,
              "x": _szam(_kell(t, "x", hol), f"{hol}.x", -MAX_KOORD, MAX_KOORD),
              "y": _szam(_kell(t, "y", hol), f"{hol}.y", -MAX_KOORD, MAX_KOORD),
              "cimke": _szoveg(t.get("cimke", ""), f"{hol}.cimke", 200)}
        if "rogzitett" in t and _logikai(t["rogzitett"], f"{hol}.rogzitett"):
            ut["rogzitett"] = True
        if "meret" in t:
            if not isinstance(t["meret"], str) or t["meret"] not in TU_MERETEK:
                raise TablaHiba(f"{hol}.meret: csak {list(TU_MERETEK)} lehet")
            ut["meret"] = t["meret"]
        if "szin" in t:
            if not isinstance(t["szin"], str) or t["szin"] not in SZINEK:
                raise TablaHiba(f"{hol}.szin: csak {list(SZINEK)} lehet")
            if t["szin"] != "piros":                    # a tű alapszíne a piros: nem tároljuk
                ut["szin"] = t["szin"]
        tuk.append(ut)

    # madzagok
    madzagok: list = []
    ag_szulo: dict = {}          # gyerek-kártya → szülő-kártya
    ag_pontok: set = set()       # (kártya, pont): honnan indul már ág
    for i, m in enumerate(_lista(_kell(obj, "madzagok", "tabla"), "madzagok", MAX_MADZAG)):
        hol = f"madzagok[{i}]"
        m = _objektum(m, hol)
        mid = _uj_azonosito(m.get("id"), f"{hol}.id", idk)
        a = _vegpont(_kell(m, "a", hol), f"{hol}.a", pontok_kartyankent, tu_idk)
        b = _vegpont(_kell(m, "b", hol), f"{hol}.b", pontok_kartyankent, tu_idk)
        if a == b:
            raise TablaHiba(f"{hol}: a két végpont ugyanaz")
        fajta = m.get("fajta", "madzag")
        if fajta not in MADZAG_FAJTAK:
            raise TablaHiba(f"{hol}.fajta: csak {list(MADZAG_FAJTAK)} lehet")
        if fajta == "ag":
            if "kartya" not in a or "pont" not in a:
                raise TablaHiba(f"{hol}.a: az ág kezdete kártya+pont (a szülő pontja) kell legyen")
            if "kartya" not in b or "pont" in b:
                raise TablaHiba(f"{hol}.b: az ág vége kártya (a gyerek) kell legyen")
            if a["kartya"] == b["kartya"]:
                raise TablaHiba(f"{hol}: az ág két kártyája nem lehet ugyanaz")
            if b["kartya"] in ag_szulo:
                raise TablaHiba(f"{hol}.b: ebbe a kártyába már fut ág")
            if (a["kartya"], a["pont"]) in ag_pontok:
                raise TablaHiba(f"{hol}.a: ebből a pontból már indul ág")
            felmenok = a["kartya"]                      # kör: a szülő felmenői közt van-e a gyerek
            lepes = 0
            while felmenok is not None and lepes <= MAX_KARTYA + 1:
                if felmenok == b["kartya"]:
                    raise TablaHiba(f"{hol}: az ágak kört alkotnának")
                felmenok = ag_szulo.get(felmenok)
                lepes += 1
            ag_szulo[b["kartya"]] = a["kartya"]
            ag_pontok.add((a["kartya"], a["pont"]))
        uj_madzag = {"id": mid, "a": a, "b": b,
                     "cimke": _szoveg(m.get("cimke", ""), f"{hol}.cimke", 200), "fajta": fajta}
        if "jelleg" in m:
            if fajta != "madzag":
                raise TablaHiba(f"{hol}.jelleg: csak a szabad madzagnak (fajta: madzag) lehet jellege")
            if not isinstance(m["jelleg"], str) or m["jelleg"] not in MADZAG_JELLEGEK:
                raise TablaHiba(f"{hol}.jelleg: csak {list(MADZAG_JELLEGEK)} lehet")
            uj_madzag["jelleg"] = m["jelleg"]
        if "szin" in m:
            if fajta != "madzag":
                raise TablaHiba(f"{hol}.szin: csak a szabad madzagnak (fajta: madzag) lehet színe")
            if not isinstance(m["szin"], str) or m["szin"] not in SZINEK:
                raise TablaHiba(f"{hol}.szin: csak {list(SZINEK)} lehet")
            uj_madzag["szin"] = m["szin"]
        if "forras" in m or "uj" in m:                  # ügynök / parancs kötötte (mint a kártyánál): csak a szabad madzagon
            if fajta != "madzag":
                raise TablaHiba(f"{hol}: csak a szabad madzagnak (fajta: madzag) lehet forrása / új jelzése")
            if "forras" in m:
                uj_madzag["forras"] = _szoveg(m["forras"], f"{hol}.forras", 40, 1)
            if "uj" in m and _logikai(m["uj"], f"{hol}.uj"):
                uj_madzag["uj"] = True
        madzagok.append(uj_madzag)

    # keretek (opcionális; a tagság levezetett: `muveletek.keret_tagok`)
    keretek: list | None = None
    if "keretek" in obj:
        keretek = []
        for i, c in enumerate(_lista(obj["keretek"], "keretek", MAX_KERET)):
            hol = f"keretek[{i}]"
            c = _objektum(c, hol)
            cid = c.get("id")
            if not isinstance(cid, str) or not KERET_ID_MINTA.fullmatch(cid):
                raise TablaHiba(f"{hol}.id: c-<10 [a-z0-9]> alakú azonosító kell")
            _uj_azonosito(cid, f"{hol}.id", idk)
            keretek.append({
                "id": cid,
                "x": _szam(_kell(c, "x", hol), f"{hol}.x", -MAX_KOORD, MAX_KOORD),
                "y": _szam(_kell(c, "y", hol), f"{hol}.y", -MAX_KOORD, MAX_KOORD),
                "sz": _szam(_kell(c, "sz", hol), f"{hol}.sz", *KERET_SZEL),
                "m": _szam(_kell(c, "m", hol), f"{hol}.m", *KERET_MAG),
                "cim": _szoveg(c.get("cim", ""), f"{hol}.cim", 500)})

    tiszta = {"formatum": FORMATUM, "cim": cim, "nezet": nezet, "jelolesek": jelolesek,
              "kartyak": kartyak, "tuk": tuk, "madzagok": madzagok}
    if keretek is not None:
        tiszta["keretek"] = keretek
    return tiszta


def _elemszam(tabla: dict) -> int:
    return len(tabla["kartyak"]) + len(tabla["tuk"]) + len(tabla["madzagok"])


def _elemszam_bajtokbol(bajtok: bytes) -> int | None:
    """Gyors elemszám a nyers bájtokból (kártya + tű + madzag); nem értelmezhető → None."""
    try:
        obj = json.loads(bajtok.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(obj, dict):
        return None
    osszes = 0
    for kulcs in ("kartyak", "tuk", "madzagok"):
        ertek = obj.get(kulcs, [])
        if not isinstance(ertek, list):
            return None
        osszes += len(ertek)
    return osszes


# ------------------------------------------------------------------------------------ fájlrendszer

def mkdir_0700(ut: Path) -> None:
    """Hiányzó mappa(szint)ek létrehozása 0700 móddal."""
    ut = Path(ut)
    if ut.is_dir():
        return
    if not ut.parent.exists():
        mkdir_0700(ut.parent)
    try:
        os.mkdir(ut, 0o700)
    except FileExistsError:
        pass
    if not ut.is_dir():
        raise NotADirectoryError(f"nem mappa: {ut}")


def _tabla_ut(mappa: Path, nev: str) -> Path:
    if not nev_rendben(nev):
        raise TablaHiba(f"érvénytelen táblanév: {nev!r} (kisbetű, szám, kötőjel; legfeljebb 40 karakter)")
    return alkonyvtarak_ellenoriz(Path(mappa)) / "tablak" / f"{nev}.json"


def _biztos_olvas(ut: Path) -> bytes | None:
    """A fájl bájtjai, vagy None, ha nincs. Symlinket, FIFO-t és más nem közönséges fájlt nem olvas
    (O_NOFOLLOW + O_NONBLOCK + fstat), a méretkorlát fölött sem — így az olvasás nem akadhat el, és nem
    szivárogtat a mappán kívüli fájlról."""
    try:
        fd = os.open(ut, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise TablaHiba(f"a(z) {Path(ut).name} nem közönséges fájl (symlink?) — nem olvasom") from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise TablaHiba(f"a(z) {Path(ut).name} nem közönséges fájl — nem olvasom")
        if st.st_size > MAX_BAJT:
            raise TablaHiba(f"a(z) {Path(ut).name} túl nagy ({st.st_size} bájt)")
        bajtok = b""
        while len(bajtok) <= MAX_BAJT:
            darab = os.read(fd, 65536)
            if not darab:
                break
            bajtok += darab
    finally:
        os.close(fd)
    if len(bajtok) > MAX_BAJT:
        raise TablaHiba(f"a(z) {Path(ut).name} túl nagy")
    return bajtok


def _atomi_ir(cel: Path, bajtok: bytes) -> None:
    """mkstemp ugyanabban a mappában → írás → fsync → os.replace; hiba esetén nem marad ideiglenes fájl.
    A mkstemp meglévő névre (symlinkre is) nem nyit, így az írás nem téríthető el a mappán kívülre."""
    cel = Path(cel)
    fd, tmp_nev = tempfile.mkstemp(prefix=f".{cel.name}.", suffix=".tmp", dir=cel.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(bajtok)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_nev, cel)
    finally:
        if os.path.lexists(tmp_nev):
            os.unlink(tmp_nev)


@contextmanager
def _zar(mappa: Path):
    """Folyamatok közötti zár az adatmappára: flock magán a `tablak` KÖNYVTÁR fájlleírón (nincs zárfájl, amit egy
    symlink vagy FIFO eltéríthetne). Nem újrabelépő: a zár alatt tarolo-függvényt hívni TILOS (holtpont)."""
    tablak = alkonyvtarak_ellenoriz(Path(mappa)) / "tablak"
    mkdir_0700(tablak)
    fd = os.open(tablak, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _ido(most: float | None) -> int:
    return int(time.time() if most is None else most)


def _bajtokbol(bajtok: bytes, nev: str) -> dict:
    try:
        nyers = json.loads(bajtok.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise TablaHiba(f"a(z) {nev} nem érvényes JSON: {str(exc)[:200]}") from exc
    return ervenyesit(nyers)


# ------------------------------------------------------------------------------------- előzmények

def _mentes_ido(mentes_id: str) -> int:
    return calendar.timegm(time.strptime(mentes_id[:16], "%Y%m%dT%H%M%SZ"))


def _mentes_nevek(mentes_mappa: Path) -> list:
    """[(ido, id), …] legújabb elöl; csak a szabályos nevű, közönséges fájlok."""
    try:
        nevek = os.listdir(mentes_mappa)
    except (FileNotFoundError, NotADirectoryError):
        return []
    elemek = []
    for n in nevek:
        if not n.endswith(".json"):
            continue
        azon = n[:-5]
        if not MENTES_ID_MINTA.fullmatch(azon):
            continue
        try:
            if not stat.S_ISREG(os.lstat(os.path.join(mentes_mappa, n)).st_mode):
                continue
            elemek.append((_mentes_ido(azon), azon))
        except (OSError, ValueError, OverflowError):
            continue
    elemek.sort(reverse=True)
    return elemek


def _mentes_ha_kell(mappa: Path, nev: str, regi: bytes, uj_elemszam: int, ido: int, mentes_elotte: bool) -> None:
    """A lecserélt állapot (`regi`, változatlan bájtok) előzménybe, ha kell: (a) még nincs mentés · (b) a legfrissebb
    300 mp-nél régebbi · (c) nagy fogyás · (d) kérték. Azonos változat nem kerül kétszer egymás után."""
    mm = alfa_mely(mappa, "mentesek", nev)              # a táblánkénti mentésmappa mélyen sem tartalmazhat szimlinket (írás / ritkítás előtt)
    lista = _mentes_nevek(mm)
    kell = mentes_elotte or not lista
    if not kell and ido - lista[0][0] > MENTES_KOZ_MP:
        kell = True
    if not kell:
        regi_db = _elemszam_bajtokbol(regi)
        if regi_db is not None and regi_db >= 4 and uj_elemszam * 2 < regi_db:
            kell = True
    if not kell:
        return
    regi_verzio = verzio(regi)
    if lista and lista[0][1].endswith("-" + regi_verzio):
        return
    mkdir_0700(mm)
    azon = f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(ido))}-{regi_verzio}"
    _atomi_ir(mm / f"{azon}.json", regi)
    _ritkit(mm, ido)


def _ritkit(mentes_mappa: Path, ido: int) -> None:
    """A 7 napnál régebbiekből naptári naponként (UTC) csak a legfrissebb marad; 400 fölött a legrégebbiek törlődnek."""
    if os.path.islink(mentes_mappa):                  # közvetlen hívásnál is: szimlinkes mentésmappában nem törlünk
        raise AlkonyvtarHiba(mentes_mappa, "mentesek", "szimlink")
    elemek = _mentes_nevek(mentes_mappa)             # legújabb elöl
    hatar = ido - MENTES_NAPOK * 86400
    torlendo: list = []
    latott: set = set()
    for e_ido, azon in elemek:
        if e_ido < hatar:
            nap = time.strftime("%Y%m%d", time.gmtime(e_ido))
            if nap in latott:
                torlendo.append(azon)
            else:
                latott.add(nap)
    torolt = set(torlendo)
    maradek = [e for e in elemek if e[1] not in torolt]
    for _, azon in maradek[MENTES_MAX:]:
        torlendo.append(azon)
    for azon in torlendo:
        try:
            os.unlink(os.path.join(mentes_mappa, f"{azon}.json"))
        except FileNotFoundError:
            pass


def mentesek(mappa: Path, nev: str) -> list:
    """A tábla előzményei, legújabb elöl: {"id", "ido", "kartyak", "tuk", "madzagok"} (olvashatatlannál "hiba")."""
    mappa = alkonyvtarak_ellenoriz(Path(mappa))      # a mappa EGYSZER feloldva; az ellenőrzés és minden írás ezen az úton megy
    _tabla_ut(mappa, nev)
    mm = alfa_ellenoriz(mappa, "mentesek", nev)
    kimenet = []
    for ido, azon in _mentes_nevek(mm):
        elem: dict = {"id": azon, "ido": ido}
        try:
            bajtok = _biztos_olvas(mm / f"{azon}.json")
            obj = json.loads(bajtok.decode("utf-8")) if bajtok is not None else None
            if not isinstance(obj, dict):
                raise ValueError("nem tábla")
            for kulcs in ("kartyak", "tuk", "madzagok"):
                ertek = obj.get(kulcs, [])
                elem[kulcs] = len(ertek) if isinstance(ertek, list) else 0
        except (TablaHiba, OSError, ValueError, RecursionError) as exc:
            elem["hiba"] = str(exc)[:200]
        kimenet.append(elem)
    return kimenet


def mentes_olvas(mappa: Path, nev: str, mentes_id: str) -> dict:
    """Egy előzmény tartalma (ellenőrzött tábla). Nincs ilyen: `FileNotFoundError`."""
    mappa = alkonyvtarak_ellenoriz(Path(mappa))      # a mappa EGYSZER feloldva; az ellenőrzés és minden írás ezen az úton megy
    _tabla_ut(mappa, nev)
    if not isinstance(mentes_id, str) or not MENTES_ID_MINTA.fullmatch(mentes_id):
        raise FileNotFoundError(mentes_id)
    bajtok = _biztos_olvas(alfa_ellenoriz(mappa, "mentesek", nev) / f"{mentes_id}.json")
    if bajtok is None:
        raise FileNotFoundError(mentes_id)
    return _bajtokbol(bajtok, f"{nev}/{mentes_id}")


# ------------------------------------------------------------------------------------------ tükör

def _tukor_fejlec_sajat(fej: bytes, nev: str) -> bool:
    """A tükör TELJES azonosítója: 1. sor `# <cím>`, a 2. sor a Strings-jelzéssel kezdődik, ÉS tartalmazza a `forrás: <nev>.json`
    mezőt (a tábla azonosítóját) — az előtag önmagában nem tulajdonjog (bárki bemásolhatja)."""
    sorok = fej.decode("utf-8", "replace").split("\n", 2)
    return (len(sorok) >= 2 and sorok[0].startswith("# ") and sorok[1].startswith(TUKOR_JELZO)
            and f" · forrás: {nev}.json · változat: " in sorok[1])


def _sajat_tukor(ut: Path, nev: str | None = None) -> bool | None:
    """None: nincs ilyen fájl (a kötet kis-nagybetű-érzéketlensége miatt a nagybetűs nevű is „van”) · True: közönséges fájl,
    amelynek fejléce a TELJES Strings-azonosítót hordozza (jelzés + `forrás: <nev>.json`; `nev` alapból a fájl neve `.md` nélkül)
    · False: bármi más (idegen fájl, szimlink, FIFO, túl nagy…)."""
    return _sajat_tukor_ino(ut, nev)[0]


def _sajat_tukor_ino(ut: Path, nev: str | None = None) -> tuple[bool | None, tuple[int, int] | None]:
    """Mint a `_sajat_tukor`, de a megnyitott fájl (dev, ino) párját is adja (ugyanabból az fd-ből, `fstat`)."""
    nev = Path(ut).stem if nev is None else nev
    try:
        fd = os.open(ut, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None, None
    except OSError:
        return False, None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return False, None
        fej = os.read(fd, 1024)
    finally:
        os.close(fd)
    return (True, (st.st_dev, st.st_ino)) if _tukor_fejlec_sajat(fej, nev) else (False, None)


def _meg_ugyanaz(ut: Path, azonos: tuple[int, int]) -> bool:
    """A cél közvetlen (lstat) újraellenőrzése: közönséges fájl, ugyanaz a (dev, ino), amit saját tükörként ellenőriztünk."""
    try:
        st = os.lstat(ut)
    except OSError:
        return False
    return stat.S_ISREG(st.st_mode) and (st.st_dev, st.st_ino) == azonos


_LINK_NINCS = (errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS, errno.EACCES, errno.EXDEV, errno.EMLINK, 45)


def _tukor_atomi(cel: Path, bajtok: bytes, nev: str | None = None) -> None:
    """Atomi tükör-írás, ami NEM-saját fájlt soha nem ír felül.
      · saját = a fejléc a TELJES azonosítót hordozza (Strings-jelzés + `forrás: <nev>.json`);
      · új névre `os.link` (létezőre — kis-nagybetű-érzéketlen kötet idegen `CLAUDE.md`-jére is — elbukik); ha a kötet nem tud
        hardlinket (exFAT: `Errno 45` / `EPERM` / `ENOTSUP`), tartalék: `open(O_CREAT|O_EXCL|O_NOFOLLOW)` az új névre;
      · létező SAJÁT tükörre `os.replace`, DE közvetlenül előtte `lstat`-tal újra: a cél ugyanaz az inode (dev, ino), amit saját
        tükörként ellenőriztünk — ha eltér, nem cserélünk, hangos hiba (`FileExistsError`).
    Maradék verseny: az utolsó `lstat` és a `rename` között (mikroszekundum) egy másik folyamat még lecserélhet — a POSIX nem ad
    feltételes rename-et; a Strings saját zára (`tablak/` flock) ugyanezen programok közt kizárja, idegen író ellen nem véd."""
    cel = Path(cel)
    nev = cel.stem if nev is None else nev
    fd, tmp_nev = tempfile.mkstemp(prefix=f".{cel.name}.", suffix=".tmp", dir=cel.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(bajtok)
            f.flush()
            os.fsync(f.fileno())
        for _ in range(3):
            sajat, azonos = _sajat_tukor_ino(cel, nev)
            if sajat is False:
                raise FileExistsError(f"a(z) {cel.name} nem a Strings tükre — nem írom felül")
            if sajat is True:
                if not _meg_ugyanaz(cel, azonos):
                    raise FileExistsError(f"a(z) {cel.name} a tükör-ellenőrzés és a csere között megváltozott — nem írom felül")
                os.replace(tmp_nev, cel)
                return
            try:
                os.link(tmp_nev, cel)                 # nincs ilyen név: atomi, kizárólagos létrehozás
                return
            except FileExistsError:
                continue                              # közben megjelent valami: újraellenőrzés
            except OSError as exc:
                if exc.errno not in _LINK_NINCS:
                    raise
            try:                                      # tartalék (nincs hardlink): kizárólagos, nem követő létrehozás az új névre
                ujfd = os.open(cel, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            except FileExistsError:
                continue
            try:
                with os.fdopen(ujfd, "wb") as f:
                    f.write(bajtok)
                    f.flush()
                    os.fsync(f.fileno())
            except BaseException:
                try:
                    os.unlink(cel)                    # a félig írt új tükör nem maradhat
                except OSError:
                    pass
                raise
            return
        raise FileExistsError(f"a(z) {cel.name} közben megjelent — nem írom felül")
    finally:
        if os.path.lexists(tmp_nev):
            os.unlink(tmp_nev)


def _regi_foglalt_tukor_torol(ut: Path, nev: str) -> str | None:
    """Foglalt nevű tábla régi tükre (régi verzióból maradt `claude.md`): CSAK ha a fejléce a TELJES Strings-azonosítót hordozza
    (a `nev.json` forrással), töröljük — előtte `lstat`-tal (dev, ino) újraellenőrzünk. Idegen fájlhoz (pl. a felhasználó
    `CLAUDE.md`-je egy kis-nagybetű-érzéketlen köteten) nem nyúlunk. Üzenet, ha törölt; None, ha nem volt mit."""
    sajat, azonos = _sajat_tukor_ino(ut, nev)
    if sajat is not True or not _meg_ugyanaz(ut, azonos):
        return None
    try:
        os.unlink(ut)
    except OSError:
        return None
    return f"a(z) „{nev}” foglalt név: a régi {Path(ut).name} Strings-tükör törölve"


def _tukor_ir(mappa: Path, nev: str, tabla: dict, ver: str) -> str | None:
    """`<név>.md` a JSON mellé. A hibája NEM bukás: rövid okot ad vissza (a JSON már mentve van). Foglalt nevű tábla
    tükre nem készül (a régi, a Strings által írt ilyen tükör törlődik), és idegen (nem a Strings által írt) fájlt soha
    nem ír felül."""
    if nev_foglalt(nev):
        try:
            _regi_foglalt_tukor_torol(Path(mappa) / "tablak" / f"{nev}.md", nev)
        except Exception:  # noqa: BLE001 — a takarítás hibája sem bukás
            pass
        return f"a(z) „{nev}” foglalt név (memória- / utasításfájl neve lenne): nincs Markdown-tükör"
    try:
        from . import muveletek
        cim = " ".join(tabla["cim"].split())
        fejlec = (f"# {cim}\n{TUKOR_JELZO} · "
                  f"forrás: {nev}.json · változat: {ver} -->\n")
        torzs = muveletek.kivonat(tabla, Path(mappa) / "csatolmanyok" / nev)
        _tukor_atomi(Path(mappa) / "tablak" / f"{nev}.md", (fejlec + ("\n" + torzs if torzs else "")).encode("utf-8"), nev)
    except FileExistsError as exc:
        return str(exc)
    except Exception as exc:  # noqa: BLE001 — a tükör hibája nem bukás; a rövid ok megy vissza a hívónak
        return f"{type(exc).__name__}: {str(exc)[:160]}"
    return None


def tukrok_potol(mappa: Path) -> list:
    """Induláskor (szerver): a SZABÁLYOS nevű táblák hiányzó `.md` tükrét pótolja (nem ír felül semmit: csak ahol nincs fájl),
    a foglalt nevű táblák régi Strings-tükrét törli. Zár alatt. Visszaadja a rövid üzenetek listáját (hiba nem bukás)."""
    mappa = alkonyvtarak_ellenoriz(Path(mappa))
    tablak = mappa / "tablak"
    uzenetek: list = []
    if not tablak.is_dir():
        return uzenetek
    with _zar(mappa):
        for f in sorted(tablak.glob("*.json")):
            nev = f.name[:-5]
            if not nev_rendben(nev):
                continue
            try:
                bajtok = _biztos_olvas(f)
                if bajtok is None:
                    continue
                if nev_foglalt(nev):
                    uz = _regi_foglalt_tukor_torol(tablak / f"{nev}.md", nev)
                elif _sajat_tukor(tablak / f"{nev}.md", nev) is None:
                    uz = _tukor_ir(mappa, nev, _bajtokbol(bajtok, nev), verzio(bajtok))
                else:
                    uz = None
            except (TablaHiba, OSError, ValueError, RecursionError) as exc:
                uz = f"{nev}: {str(exc)[:160]}"
            if uz:
                uzenetek.append(uz)
    return uzenetek


# ----------------------------------------------------------------------------------- olvasás / írás

def olvas(mappa: Path, nev: str) -> tuple[dict, str]:
    """(tábla, változat). Nincs fájl: `FileNotFoundError`; hibás vagy nem közönséges fájl: `TablaHiba`."""
    mappa = alkonyvtarak_ellenoriz(Path(mappa))      # a mappa EGYSZER feloldva; az ellenőrzés és minden írás ezen az úton megy
    bajtok = _biztos_olvas(_tabla_ut(mappa, nev))
    if bajtok is None:
        raise FileNotFoundError(nev)
    return _bajtokbol(bajtok, nev), verzio(bajtok)


def aktualis_verzio(mappa: Path, nev: str) -> str | None:
    """A fájl változata, vagy None, ha nincs (a tartalmat nem ellenőrzi)."""
    mappa = alkonyvtarak_ellenoriz(Path(mappa))      # a mappa EGYSZER feloldva; az ellenőrzés és minden írás ezen az úton megy
    bajtok = _biztos_olvas(_tabla_ut(mappa, nev))
    return None if bajtok is None else verzio(bajtok)


def _kiir(mappa: Path, nev: str, regi: bytes | None, tiszta: dict, ido: int, mentes_elotte: bool) -> dict:
    """Zár ALATT: előzmény (ha kell) → atomi írás → tükör. Azonos bájtoknál nem csinál semmit."""
    bajtok = sorosit(tiszta)
    if len(bajtok) > MAX_BAJT:
        raise TablaHiba(f"a tábla túl nagy ({len(bajtok)} bájt > {MAX_BAJT})")
    uj_verzio = verzio(bajtok)
    if regi is not None and regi == bajtok:
        return {"verzio": uj_verzio, "valtozott": False, "tukor_hiba": None}
    alfa_mely(mappa, "tablak")                          # futás közben betett mély szimlink (tablak/a/b/link) is hangos hiba
    if regi is not None:
        _mentes_ha_kell(mappa, nev, regi, _elemszam(tiszta), ido, mentes_elotte)
    _atomi_ir(_tabla_ut(mappa, nev), bajtok)
    return {"verzio": uj_verzio, "valtozott": True, "tukor_hiba": _tukor_ir(mappa, nev, tiszta, uj_verzio)}


def ir(mappa: Path, nev: str, tabla: object, elozo: str | None, *, mentes_elotte: bool = False,
       most: float | None = None) -> dict:
    """Ellenőriz, és ha `elozo` az aktuális változat (új fájlnál None), zárolva, atomian kiírja.

    Visszaad: {"verzio", "valtozott", "tukor_hiba"}. Eltérő `elozo` → `Utkozes(aktuális változat)`.
    """
    mappa = alkonyvtarak_ellenoriz(Path(mappa))      # a mappa EGYSZER feloldva; az ellenőrzés és minden írás ezen az úton megy
    ut = _tabla_ut(mappa, nev)
    if elozo is None and nev_foglalt(nev):                # létrehozás foglalt néven: hangos hiba, ZÁR / mappa-létrehozás NÉLKÜL (semmi nem íródik)
        raise TablaHiba(_foglalt_uzenet(nev))
    tiszta = ervenyesit(tabla)
    ido = _ido(most)
    with _zar(mappa):
        regi = _biztos_olvas(ut)
        aktualis = None if regi is None else verzio(regi)
        if elozo != aktualis:
            raise Utkozes(aktualis)
        if regi is None and nev_foglalt(nev):
            raise TablaHiba(_foglalt_uzenet(nev))
        return _kiir(mappa, nev, regi, tiszta, ido, mentes_elotte)


def modosit(mappa: Path, nev: str, fuggveny, *, most: float | None = None) -> dict:
    """EGY zár alatt: olvas → `fuggveny(tabla) -> (uj_tabla, eredmeny)` → ellenőriz → ír.

    A `fuggveny` nem hívhat tarolo-függvényt (a zár nem újrabelépő). Nincs ilyen tábla: `FileNotFoundError`.
    Visszaad: {"verzio", "eredmeny", "tukor_hiba"}.
    """
    mappa = alkonyvtarak_ellenoriz(Path(mappa))      # a mappa EGYSZER feloldva; az ellenőrzés és minden írás ezen az úton megy
    ut = _tabla_ut(mappa, nev)
    ido = _ido(most)
    with _zar(mappa):
        regi = _biztos_olvas(ut)
        if regi is None:
            raise FileNotFoundError(nev)
        uj_tabla, eredmeny = fuggveny(_bajtokbol(regi, nev))
        r = _kiir(mappa, nev, regi, ervenyesit(uj_tabla), ido, False)
    return {"verzio": r["verzio"], "eredmeny": eredmeny, "tukor_hiba": r["tukor_hiba"]}


def biztosit_alap(mappa: Path) -> None:
    """Ha nincs `tablak/fo.json`: létrehozza az üres „Fő tábla”-t."""
    mappa = alkonyvtarak_ellenoriz(Path(mappa))      # a mappa EGYSZER feloldva; az ellenőrzés és minden írás ezen az úton megy
    ut = _tabla_ut(mappa, ALAP_TABLA)
    with _zar(mappa):
        if os.path.lexists(ut):
            return
        _kiir(mappa, ALAP_TABLA, None, ures_tabla(), _ido(None), False)


def lista(mappa: Path) -> list:
    """A táblák: nev, cim, modositva (epoch mp), kartyak, tuk, madzagok; a hibás fájl `hiba` mezőt kap a számok helyett."""
    mappa = alkonyvtarak_ellenoriz(Path(mappa))      # a mappa EGYSZER feloldva; az ellenőrzés és minden írás ezen az úton megy
    kimenet: list = []
    alkonyvtarak_ellenoriz(Path(mappa))
    tablak = Path(mappa) / "tablak"
    if not tablak.is_dir():
        return kimenet
    for f in sorted(tablak.glob("*.json")):
        nev = f.name[:-5]
        if not nev_rendben(nev) or f.is_symlink():
            continue
        try:
            elem: dict = {"nev": nev, "cim": nev, "modositva": int(f.lstat().st_mtime)}
        except OSError:
            continue
        try:
            tabla, _ = olvas(mappa, nev)
            elem["cim"] = tabla["cim"]
            elem["kartyak"] = len(tabla["kartyak"])
            elem["tuk"] = len(tabla["tuk"])
            elem["madzagok"] = len(tabla["madzagok"])
        except (TablaHiba, OSError, ValueError, RecursionError) as exc:      # egy rossz fájl ne vigye el a listát
            elem["hiba"] = str(exc)[:300]
        kimenet.append(elem)
    return kimenet


def visszaallit(mappa: Path, nev: str, mentes_id: str, elozo: str | None, *, most: float | None = None) -> dict:
    """Az előzmény tartalmát teszi az aktuális helyére; előbb mindig menti a lecserélt állapotot.

    Visszaad: {"verzio", "tabla"}. Nincs ilyen mentés: `FileNotFoundError`; eltérő `elozo`: `Utkozes`.
    """
    mappa = alkonyvtarak_ellenoriz(Path(mappa))      # a mappa EGYSZER feloldva; az ellenőrzés és minden írás ezen az úton megy
    ut = _tabla_ut(mappa, nev)
    ido = _ido(most)
    with _zar(mappa):
        tiszta = mentes_olvas(mappa, nev, mentes_id)
        regi = _biztos_olvas(ut)
        aktualis = None if regi is None else verzio(regi)
        if elozo != aktualis:
            raise Utkozes(aktualis)
        r = _kiir(mappa, nev, regi, tiszta, ido, True)
    return {"verzio": r["verzio"], "tabla": tiszta}
