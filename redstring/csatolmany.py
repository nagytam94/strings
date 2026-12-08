"""csatolmany — a táblákhoz csatolt képek és helyi fájlok kezelése.

Három dolog él itt:
  1. a KÉPTÁR: `<adatmappa>/csatolmanyok/<tábla>/<azon>` — a táblára tett képek másolata; az `azon` a tartalom
     SHA-256-jának első 16 hexa jegye + a TARTALOMBÓL megállapított kiterjesztés (a kliens neve / típusa soha nem
     kerül a fájlnévbe); 0700 mappa, 0600 fájl, atomi írás, symlinket sehol nem követ. A képtár mappái NYITOTT
     leírókkal vannak rögzítve (szimlinkmentes `openat`-lánc az adatmappától), a létrehozás / írás / átnevezés /
     olvasás ezekhez képest megy (`dir_fd=`): a mappa útvonalának utólagos cseréje nem terelheti ki;
  2. az OLVASÁSI ENGEDÉLY: a szerver csak azt a helyi utat olvassa fel, amelyet a tábla maga csatolt (`fajl` link),
     vagy a csatolt `mappa` link ALATT van (a mappához viszonyított részben nincs ponttal kezdődő elem). A kért utat
     ELŐBB megnyitjuk, az engedélyt a NYITOTT leíró azonossága / valódi útja dönti el, és KIZÁRÓLAG ebből a leíróból
     olvasunk / listázunk — az engedélyezés és az olvasás között az útvonal cseréje nem számít (TOCTOU-mentes);
  3. a helyi fájl / mappa leírása (`fajl_leiras`, `mappa_lista`) és a KÉPfájl nyers olvasása.

A függvények `CsatolmanyHiba`-t dobnak (`.kod` a HTTP-állapotkód, `.uzenet` magyar szöveg); az `api` ezt fordítja
`ApiHiba`-vá. Csak stdlib, Python 3.9-kompatibilis.
"""
from __future__ import annotations

import errno
import fcntl
import hashlib
import os
import stat
from pathlib import Path

from . import tarolo

MAX_KEP = 20_000_000          # a képtárba tehető / nyersen kiadható kép legnagyobb mérete (bájt)
MAX_SZOVEG = 1_000_000        # a /api/fajl `szoveg` mezőjének legnagyobb mérete (bájt)
MAX_ELEM = 500                # a /api/mappa legfeljebb ennyi elemet ad
MAX_BEOLVAS_ELEM = 50_000     # ennél több bejegyzést egy mappából nem olvasunk be (a lista csonkolt)
MAX_UT = 2000
SZOVEG_MINTA_BAJT = 8192      # a szöveg / bináris döntéshez ennyit nézünk meg a fájl elejéből

KEP_FAJTAK = {                # kiterjesztés → Content-Type
    "png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp",
}


class CsatolmanyHiba(Exception):
    """Kezelt hiba: `.kod` (HTTP-állapotkód) és `.uzenet` (magyar)."""

    def __init__(self, kod: int, uzenet: str) -> None:
        super().__init__(uzenet)
        self.kod = kod
        self.uzenet = uzenet


# ---------------------------------------------------------------------------------------- képfajta

def kep_kiterjesztes(bajtok: bytes) -> str | None:
    """`png` · `jpg` · `gif` · `webp`, a fejléc-bájtok szerint; más → None. A fájlnévnek nincs szerepe."""
    if bajtok.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if bajtok.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if bajtok.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if len(bajtok) >= 12 and bajtok[:4] == b"RIFF" and bajtok[8:12] == b"WEBP":
        return "webp"
    return None


def kep_mime(azon_vagy_kiterjesztes: str) -> str | None:
    """Content-Type az `azon` (vagy a kiterjesztés) végződéséből."""
    return KEP_FAJTAK.get(azon_vagy_kiterjesztes.rsplit(".", 1)[-1])


# ------------------------------------------------------------------------------------------ képtár

def _tabla_nev(nev: str) -> str:
    if not tarolo.nev_rendben(nev):
        raise CsatolmanyHiba(404, "nincs ilyen tábla")
    return nev


def kepmappa(mappa: Path, nev: str) -> Path:
    """A tábla képtára: `<adatmappa>/csatolmanyok/<tábla>` (nem hoz létre semmit)."""
    return Path(mappa) / "csatolmanyok" / nev


_MAPPA_NYIT = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _nyit_mappa(nev: str, szulo_fd: int, letrehoz: bool) -> int | None:
    """A `szulo_fd` alatti `nev` mappa nyitott leírója (symlinket NEM követ). Nincs: `letrehoz` esetén 0700 móddal
    létrehozza, különben None. Symlink vagy más nem-mappa a helyén → `CsatolmanyHiba(500)` (a képtár nem terelhető el)."""
    try:
        return os.open(nev, _MAPPA_NYIT, dir_fd=szulo_fd)
    except FileNotFoundError:
        if not letrehoz:
            return None
    except OSError:
        raise CsatolmanyHiba(500, f"a képtár útja nem közönséges mappa: {nev}") from None
    try:
        os.mkdir(nev, 0o700, dir_fd=szulo_fd)
    except FileExistsError:
        pass
    try:
        return os.open(nev, _MAPPA_NYIT, dir_fd=szulo_fd)
    except OSError:
        raise CsatolmanyHiba(500, f"a képtár útja nem közönséges mappa: {nev}") from None


def _tar_mappa(mappa: Path, nev: str, letrehoz: bool) -> int | None:
    """A tábla képtár-mappájának NYITOTT leírója (a hívó zárja): adatmappa → `csatolmanyok` → `<tábla>`, minden szint
    az előzőhöz képest `openat`-tal, symlink nélkül. Nincs és nem hozzuk létre → None. Az adatmappa maga lehet
    symlink (a tulajdonos döntése) — csak a belseje szigorú."""
    if letrehoz:
        tarolo.mkdir_0700(Path(mappa))
    try:
        alap = os.open(os.fspath(mappa), os.O_RDONLY | os.O_DIRECTORY)
    except (FileNotFoundError, NotADirectoryError):
        return None
    try:
        gyoker = _nyit_mappa("csatolmanyok", alap, letrehoz)
        if gyoker is None:
            return None
        try:
            return _nyit_mappa(nev, gyoker, letrehoz)
        finally:
            os.close(gyoker)
    finally:
        os.close(alap)


def azonosito(bajtok: bytes, kiterjesztes: str) -> str:
    """`sha256(tartalom)[:16]` + `.` + kiterjesztés."""
    return hashlib.sha256(bajtok).hexdigest()[:16] + "." + kiterjesztes


def kep_ment(mappa: Path, nev: str, bajtok: bytes) -> dict:
    """A képet a tábla képtárába teszi → `{"azon", "url", "meret", "tipus"}`.

    Üres → 400 · `MAX_KEP` fölött → 413 · nem PNG / JPEG / GIF / WebP (a tartalom szerint) → 415. Ugyanaz a tartalom
    ugyanazt az azonosítót adja (nem hiba). Az írás atomi (ideiglenes fájl + `os.replace`)."""
    _tabla_nev(nev)
    if not bajtok:
        raise CsatolmanyHiba(400, "üres kép")
    if len(bajtok) > MAX_KEP:
        raise CsatolmanyHiba(413, f"túl nagy kép (legfeljebb {MAX_KEP} bájt)")
    kit = kep_kiterjesztes(bajtok)
    if kit is None:
        raise CsatolmanyHiba(415, "csak PNG, JPEG, GIF vagy WebP kép tehető a táblára")
    azon = azonosito(bajtok, kit)
    try:
        mappa = tarolo.alkonyvtarak_ellenoriz(Path(mappa))
        tarolo.alfa_mely(mappa, "csatolmanyok", nev)        # futás közben betett mély szimlink (csatolmanyok/<tábla>/a/link) is hangos hiba
    except tarolo.AlkonyvtarHiba as exc:
        raise CsatolmanyHiba(500, str(exc)) from None
    dfd = _tar_mappa(mappa, nev, True)
    try:
        tmp = f".{azon}.{os.urandom(6).hex()}.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dfd)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(bajtok)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, azon, src_dir_fd=dfd, dst_dir_fd=dfd)          # a rögzített mappán belül
        finally:
            try:
                os.unlink(tmp, dir_fd=dfd)
            except FileNotFoundError:
                pass
    finally:
        os.close(dfd)
    return {"azon": azon, "url": "csatolmany/" + azon, "meret": len(bajtok), "tipus": KEP_FAJTAK[kit]}


def kep_olvas(mappa: Path, nev: str, azon: str) -> tuple:
    """(bájtok, Content-Type). Rossz alakú `azon` → 400 · nincs (vagy nem közönséges fájl / symlink) → 404."""
    _tabla_nev(nev)
    if not isinstance(azon, str) or not tarolo.KEP_AZON_MINTA.fullmatch(azon):
        raise CsatolmanyHiba(400, "érvénytelen képazonosító")
    dfd = _tar_mappa(mappa, nev, False)
    if dfd is None:
        raise CsatolmanyHiba(404, "nincs ilyen kép")
    try:
        try:
            fd = os.open(azon, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
        except OSError:
            raise CsatolmanyHiba(404, "nincs ilyen kép") from None
        try:
            bajtok = _fd_olvas(fd, MAX_KEP)
        finally:
            os.close(fd)
    finally:
        os.close(dfd)
    if bajtok is None:
        raise CsatolmanyHiba(404, "nincs ilyen kép")
    return bajtok, kep_mime(azon)


def _fd_olvas(fd: int, maximum: int) -> bytes | None:
    """A leíró tartalma, ha közönséges fájl (legfeljebb `maximum`; több → `CsatolmanyHiba(413)`); FIFO, eszköz, mappa
    → None. Csak a kapott leírót használja."""
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        return None
    if st.st_size > maximum:
        raise CsatolmanyHiba(413, f"túl nagy fájl (legfeljebb {maximum} bájt)")
    darabok: list = []
    osszes = 0
    while True:
        darab = os.read(fd, 1 << 20)
        if not darab:
            break
        osszes += len(darab)
        if osszes > maximum:
            raise CsatolmanyHiba(413, f"túl nagy fájl (legfeljebb {maximum} bájt)")
        darabok.append(darab)
    return b"".join(darabok)


def _kozonseges_olvas(ut: str | Path, maximum: int) -> bytes | None:
    """A közönséges fájl bájtjai (legfeljebb `maximum`); nincs / symlink / nem közönséges fájl → None.
    O_NOFOLLOW + O_NONBLOCK + fstat: nem akadhat el, az utolsó elemet nem követi."""
    try:
        fd = os.open(ut, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY)
    except OSError:
        return None
    try:
        return _fd_olvas(fd, maximum)
    finally:
        os.close(fd)


# ------------------------------------------------------------------------------------------ útvonal

def ut_tisztit(ut: object) -> str:
    """A kért abszolút helyi út ellenőrzése (nem szöveg / üres / nem `/`-rel kezdődik / NUL / túl hosszú → 400)."""
    if not isinstance(ut, str) or not ut:
        raise CsatolmanyHiba(400, "hiányzik az út")
    if "\x00" in ut:
        raise CsatolmanyHiba(400, "az út NUL karaktert tartalmaz")
    if not ut.startswith("/"):
        raise CsatolmanyHiba(400, "abszolút út kell")
    if len(ut) > MAX_UT:
        raise CsatolmanyHiba(400, "túl hosszú út")
    return ut


def valodi_ut(ut: str) -> str:
    """A `realpath` (a symlinkek feloldva, `..` kiegyenesítve). Hibánál (pl. túl sok szint) → 400."""
    try:
        return os.path.realpath(ut)
    except (OSError, ValueError, RuntimeError):
        raise CsatolmanyHiba(400, "az út nem oldható fel") from None


def kep_e(ut: str) -> bool:
    """Igaz, ha az `ut` valódi útján közönséges fájl áll, amelynek a TARTALMA PNG / JPEG / GIF / WebP (csak az első
    bájtokat olvassa). Nincs / nem közönséges / olvashatatlan → hamis."""
    try:
        rp = os.path.realpath(ut)
        if not stat.S_ISREG(os.lstat(rp).st_mode):
            return False
        fd = os.open(rp, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except (OSError, ValueError, RuntimeError):
        return False
    try:
        return kep_kiterjesztes(os.read(fd, 16)) is not None
    except OSError:
        return False
    finally:
        os.close(fd)


def kep_utbol(ut: object) -> tuple:
    """A helyi KÉPfájl bájtjai és a megjelenítendő fájlnév → (bájtok, név). Nincs / nem közönséges fájl → 404;
    `MAX_KEP` fölött → 413. (A képfajtát a `kep_ment` ellenőrzi: nem kép → 415.)"""
    ut = ut_tisztit(ut)
    rp = valodi_ut(ut)
    try:
        st = os.lstat(rp)
    except OSError:
        raise CsatolmanyHiba(404, "nincs ilyen fájl") from None
    if not stat.S_ISREG(st.st_mode):
        raise CsatolmanyHiba(404, "nem közönséges fájl")
    bajtok = _kozonseges_olvas(rp, MAX_KEP)
    if bajtok is None:
        raise CsatolmanyHiba(404, "nem közönséges fájl")
    return bajtok, os.path.basename(ut.rstrip("/")) or os.path.basename(rp)


# --------------------------------------------------------------------------------- olvasási engedély

def _benne_van(rp: str, mappa_rp: str) -> bool:
    """Igaz, ha `rp` maga a mappa vagy az alatt van (karakterlánc-előtag-csapda nélkül: `/a/b` nem alatta `/a/bc`)."""
    return rp == mappa_rp or rp.startswith(mappa_rp.rstrip("/") + "/")


def _rejtett_van(rel: str) -> bool:
    """Igaz, ha a (mappához viszonyított) út bármely eleme ponttal kezdődik."""
    return any(elem.startswith(".") for elem in rel.split("/") if elem)


def fd_ut(fd: int) -> str | None:
    """A MEGNYITOTT leíró valódi útja a fájlrendszertől (macOS: `F_GETPATH`; Linux: `/proc/self/fd`) — nem a kért
    szöveg: symlinkek feloldva, a nevek a lemezen tárolt alakban. Nem megállapítható → None (az engedély ekkor tiltás)."""
    f_getpath = getattr(fcntl, "F_GETPATH", None)
    if f_getpath is not None:
        try:
            nyers = fcntl.fcntl(fd, f_getpath, b"\0" * 1024)
        except OSError:
            return None
        return os.fsdecode(nyers.split(b"\0", 1)[0]) or None
    try:
        return os.readlink(f"/proc/self/fd/{fd}")
    except OSError:
        return None


def _azonos_objektum(url: str, st: os.stat_result) -> bool:
    """Igaz, ha az `url` (a symlinkjét követve) UGYANAZ a fájlrendszer-objektum, mint `st` (eszköz + inode): a
    kis- / nagybetűs és NFC / NFD névalak, a symlink és a keményhivatkozás sem téveszti meg."""
    try:
        l = os.stat(url)
    except (OSError, ValueError):
        return False
    return (l.st_dev, l.st_ino) == (st.st_dev, st.st_ino)


def _gyoker_ut(url: str) -> str | None:
    """A csatolt mappa-link VALÓDI útja (egy nyitott leírójából)."""
    try:
        fd = os.open(url, os.O_RDONLY | os.O_DIRECTORY | os.O_NONBLOCK)
    except (OSError, ValueError):
        return None
    try:
        return fd_ut(fd)
    finally:
        os.close(fd)


def _linkek(tabla: dict, tipus: str):
    for k in tabla.get("kartyak", []):
        for lk in k.get("linkek", []):
            if lk.get("tipus") == tipus:
                yield lk["url"]


def engedelyezett_fd(tabla: dict, fd: int, st: os.stat_result) -> bool:
    """Engedélyezett-e a MEGNYITOTT leíró: (a) ugyanaz az objektum, mint a tábla valamely `fajl` linkje; vagy (b) a
    valódi útja egy `mappa` link valódi útja alatt van, és a mappához viszonyított részében nincs ponttal kezdődő
    elem (a csatolt mappából a rejtett fájlok / mappák — `.env`, `.git` — nem olvashatók). A közvetlenül `fajl`
    linkként csatolt rejtett fájl olvasható. Más tábla linkje nem számít."""
    for url in _linkek(tabla, "fajl"):
        if _azonos_objektum(url, st):
            return True
    p = fd_ut(fd)
    if p is None:
        return False
    for url in _linkek(tabla, "mappa"):
        gyoker = _gyoker_ut(url)
        if gyoker is None:
            continue
        if p == gyoker:
            return True
        elotag = gyoker.rstrip("/") + "/"
        if p.startswith(elotag) and not _rejtett_van(p[len(elotag):]):
            return True
    return False


def engedelyezett(tabla: dict, rp: str) -> bool:
    """A SZÖVEGES megfelelő — csak a nem létező útra (ott nincs mit megnyitni, a válasz „nincs ilyen fájl”): a `rp`
    valódi út egyezik egy `fajl` link valódi útjával, vagy egy `mappa` link alatt van (rejtett elem nélkül)."""
    for url in _linkek(tabla, "fajl"):
        try:
            if rp == os.path.realpath(url):
                return True
        except (OSError, ValueError, RuntimeError):
            continue
    for url in _linkek(tabla, "mappa"):
        try:
            lrp = os.path.realpath(url)
        except (OSError, ValueError, RuntimeError):
            continue
        if rp == lrp or (_benne_van(rp, lrp) and not _rejtett_van(rp[len(lrp.rstrip("/")) + 1:])):
            return True
    return False


_NINCS_ILYEN = (errno.ENOENT, errno.ENOTDIR, errno.ELOOP, errno.ENAMETOOLONG)


class Megnyitott:
    """Egy ENGEDÉLYEZETT, megnyitott helyi út: `.ut` (a kért út) · `.fd` (nyitott leíró, vagy None, ha nem nyitható) ·
    `.st` (annak `fstat`-ja) · `.rp` (a leíró valódi útja, vagy a nem létező út szöveges `realpath`-ja) ·
    `.hiba_errno` (miért nem nyílt meg). Környezetkezelő: a leírót zárja. Az olvasás CSAK a leírón át megy."""

    def __init__(self, ut: str, fd: int | None, st, rp: str | None, hiba_errno: int | None = None) -> None:
        self.ut, self.fd, self.st, self.rp, self.hiba_errno = ut, fd, st, rp, hiba_errno

    def close(self) -> None:
        if self.fd is not None:
            try:
                os.close(self.fd)
            finally:
                self.fd = None

    def __enter__(self) -> "Megnyitott":
        return self

    def __exit__(self, *_hiba) -> None:
        self.close()


def ut_megnyit(mappa: Path, nev: str, ut: object) -> Megnyitott:
    """A kért utat ELŐBB megnyitja, aztán ellenőrzi az engedélyt a nyitott leíróra (`engedelyezett_fd`) — így az
    engedélyezés és az olvasás ugyanahhoz az objektumhoz kötött, az útvonal utólagos cseréje (köztes mappa → symlink)
    nem számít. Nem csatolt út (a nem létező tábla és a nem létező út is) → 403; rossz alakú `ut` / táblanév → 400;
    hibás tábla → 500. Nem létező, de csatolt út: `.fd` None. A hívó zárja (`with`)."""
    ut = ut_tisztit(ut)
    if not tarolo.nev_rendben(nev):
        raise CsatolmanyHiba(400, "érvénytelen táblanév")
    fd = None
    hiba_errno = None
    try:
        fd = os.open(ut, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY)
    except OSError as exc:
        hiba_errno = exc.errno
    try:
        st = os.fstat(fd) if fd is not None else None
        try:
            tabla, _ = tarolo.olvas(mappa, nev)
        except FileNotFoundError:
            raise CsatolmanyHiba(403, "az út nincs a táblához csatolva") from None
        except tarolo.TablaHiba as exc:
            raise CsatolmanyHiba(500, f"a(z) {nev} tábla fájlja hibás: {exc}") from None
        if fd is not None:
            if not engedelyezett_fd(tabla, fd, st):
                raise CsatolmanyHiba(403, "az út nincs a táblához csatolva")
            return Megnyitott(ut, fd, st, fd_ut(fd))
        rp = valodi_ut(ut)
        if not engedelyezett(tabla, rp):
            raise CsatolmanyHiba(403, "az út nincs a táblához csatolva")
        return Megnyitott(ut, None, None, rp, hiba_errno)
    except BaseException:
        if fd is not None:
            os.close(fd)
        raise


# ---------------------------------------------------------------------------------- fájl / mappa

def _mintabol_fajta(minta: bytes, kiterjesztes: str) -> str:
    """`kep` (a tartalom szerint) · `md` / `szoveg` · `egyeb`. Szöveg: nincs NUL bájt, és a minta UTF-8-ként
    olvasva nem főleg csere-karakter (a néhány hibás bájt még szöveg; a bináris adat nem)."""
    if kep_kiterjesztes(minta) is not None:
        return "kep"
    if b"\x00" in minta:
        return "egyeb"
    szoveg = minta.decode("utf-8", errors="replace")
    if szoveg and szoveg.count("\ufffd") > 0.3 * len(szoveg):
        return "egyeb"
    return "md" if kiterjesztes in (".md", ".markdown") else "szoveg"


def fajl_leiras(m: Megnyitott) -> dict:
    """A `/api/fajl` válasza az engedélyezett, MEGNYITOTT útra (csak a leírót használja). Nem közönséges fájl (mappa,
    FIFO, eszköz) sosem olvasódik; nem létező fájl: `letezik: false`."""
    ut = m.ut
    nev = os.path.basename(ut.rstrip("/")) or os.path.basename(m.rp or "") or "/"
    kimenet: dict = {"ut": ut, "nev": nev, "letezik": False, "meret": None, "modositva": None,
                     "fajta": "egyeb", "csonkolt": False}
    if m.fd is None:
        if m.hiba_errno not in _NINCS_ILYEN:
            kimenet["letezik"] = True                     # van, de nem nyitható meg (jogosultság): tartalom nélkül
        return kimenet
    st = m.st
    kimenet["letezik"] = True
    kimenet["modositva"] = int(st.st_mtime)
    if not stat.S_ISREG(st.st_mode):
        kimenet["meret"] = 0
        return kimenet
    kimenet["meret"] = st.st_size
    try:
        minta = os.read(m.fd, SZOVEG_MINTA_BAJT)
        fajta = _mintabol_fajta(minta, os.path.splitext(m.rp or ut)[1].lower())
        kimenet["fajta"] = fajta
        if fajta in ("md", "szoveg"):
            darabok = [minta]
            osszes = len(minta)
            while osszes <= MAX_SZOVEG:
                darab = os.read(m.fd, min(1 << 20, MAX_SZOVEG + 1 - osszes))
                if not darab:
                    break
                darabok.append(darab)
                osszes += len(darab)
            nyers = b"".join(darabok)
            kimenet["csonkolt"] = len(nyers) > MAX_SZOVEG
            kimenet["szoveg"] = nyers[:MAX_SZOVEG].decode("utf-8", errors="replace")
    except OSError:
        kimenet["fajta"] = "egyeb"
        kimenet.pop("szoveg", None)
    return kimenet


def fajl_nyers(m: Megnyitott) -> tuple:
    """A KÉPfájl bájtjai az engedélyezett, MEGNYITOTT útról → (bájtok, Content-Type). Nincs → 404; nem közönséges
    fájl, nem a négy képfajta vagy `MAX_KEP` fölött → 415."""
    if m.fd is None:
        raise CsatolmanyHiba(404, "nincs ilyen fájl")
    uzenet = "csak legfeljebb 20 MB-os PNG, JPEG, GIF vagy WebP kép adható ki"
    try:
        bajtok = _fd_olvas(m.fd, MAX_KEP)
    except CsatolmanyHiba:
        raise CsatolmanyHiba(415, uzenet) from None
    except OSError:
        raise CsatolmanyHiba(404, "nincs ilyen fájl") from None
    if bajtok is None:
        raise CsatolmanyHiba(415, uzenet)
    kit = kep_kiterjesztes(bajtok)
    if kit is None:
        raise CsatolmanyHiba(415, uzenet)
    return bajtok, KEP_FAJTAK[kit]


def _utf8_nev(nev: str) -> str:
    """Érvénytelen UTF-8 fájlnév (surrogateescape) → csere-karakteres, JSON-ba írható alak."""
    return nev.encode("utf-8", errors="replace").decode("utf-8")


def mappa_lista(m: Megnyitott) -> dict:
    """A `/api/mappa` válasza az engedélyezett, MEGNYITOTT mappára: `{"ut", "elemek": [{"nev", "fajta", "meret",
    "modositva"}], "csonkolt"}`; a listázás a nyitott leírón megy (`os.scandir(fd)`).

    Legfeljebb `MAX_ELEM` elem; a ponttal kezdődő nevek kimaradnak; mappák elöl, azon belül név szerint. Nincs ilyen
    út → 404; nem mappa → 400."""
    if m.fd is None:
        raise CsatolmanyHiba(404, "nincs ilyen mappa")
    if not stat.S_ISDIR(m.st.st_mode):
        raise CsatolmanyHiba(400, "az út nem mappa")
    elemek: list = []
    csonkolt = False
    try:
        with os.scandir(m.fd) as bejarat:
            for bejegyzes in bejarat:
                if bejegyzes.name.startswith("."):
                    continue
                if len(elemek) >= MAX_BEOLVAS_ELEM:
                    csonkolt = True
                    break
                try:
                    est = bejegyzes.stat(follow_symlinks=False)   # méret / idő: a bejegyzés SAJÁTJA — a symlink céljának (a mappán kívül) adata nem szivároghat
                except OSError:
                    continue
                try:
                    mappa_e = bejegyzes.is_dir()                  # csak a fajta (mappa-e) követi a linket, hogy a belső linkelt mappa bejárható maradjon
                except OSError:
                    mappa_e = False
                if stat.S_ISLNK(est.st_mode):
                    est = os.stat_result((est.st_mode, 0, 0, 1, 0, 0, 0, 0, est.st_mtime, 0))   # a link mérete: 0
                elemek.append({"nev": _utf8_nev(bejegyzes.name), "fajta": "mappa" if mappa_e else "fajl",
                               "meret": 0 if mappa_e else int(est.st_size), "modositva": int(est.st_mtime)})
    except PermissionError:
        raise CsatolmanyHiba(403, "a mappa nem olvasható") from None
    except OSError:
        raise CsatolmanyHiba(404, "nincs ilyen mappa") from None
    elemek.sort(key=lambda e: (e["fajta"] != "mappa", e["nev"].casefold(), e["nev"]))
    if len(elemek) > MAX_ELEM:
        csonkolt = True
        elemek = elemek[:MAX_ELEM]
    return {"ut": m.ut, "elemek": elemek, "csonkolt": csonkolt}
