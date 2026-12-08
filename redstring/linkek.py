"""linkek — a kártyákhoz csatolt linkek felismerése (YouTube, Pinterest, Google Drive / Docs, helyi fájl / mappa, web).

`felismer` HÁLÓZAT (és fájlrendszer) NÉLKÜL dolgozik: csak az URL szerkezetét nézi (a hosztot pontosan egyezteti, az
azonosítók mintája szigorú); a helyi utat `mappa`-ként adja, a `helyi_besorol` dönti el a fájlrendszerből, hogy
`fajl` vagy `mappa`. A csomag kimenő hálózati hívásai a `youtube_adat` és a `pinterest_adat` (oEmbed), és mindkettő
csak a saját magunk által felépített címre megy — a felhasználó nyers URL-je soha nem (a Pinterest-link a kódolt
paraméterbe kerül, a cél hoszt fix). Csak stdlib, Python 3.9-kompatibilis.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from http.client import HTTPException
from urllib import parse, request

MAX_URL = 2000
MAX_VALASZ = 200_000
GYORSITOTAR_MAX = 500
HIBA_JEGYZES_MP = 60.0
OEMBED = "https://www.youtube.com/oembed?format=json&url="
PIN_OEMBED = "https://www.pinterest.com/oembed.json?url="

_ID_VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")
_ID_HOSSZU = re.compile(r"[A-Za-z0-9_-]{10,128}")
_YT_HOSZTOK = frozenset({"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
                         "youtube-nocookie.com", "www.youtube-nocookie.com"})
_DRIVE_FAJL = re.compile(r"/file/(?:u/\d+/)?d/([A-Za-z0-9_-]{10,128})(?:/.*)?")
_DRIVE_MAPPA = re.compile(r"/drive/(?:u/\d+/)?folders/([A-Za-z0-9_-]{10,128})(?:/.*)?")
_DOC = re.compile(r"/(document|spreadsheets|presentation|forms)/(?:u/\d+/)?d/([A-Za-z0-9_-]{10,128})(?:/.*)?")
_PIN_UT = re.compile(r"/pin/([0-9]{1,32})/?")
_PIN_IT_UT = re.compile(r"/([A-Za-z0-9_-]{2,32})/?")
_PIN_TABLA_UT = re.compile(r"/([A-Za-z0-9_.-]{1,60})/([A-Za-z0-9_.%-]{1,120})/?")
_PIN_FOGLALT = frozenset({"pin", "search", "ideas", "today", "business", "explore"})      # nem felhasználó: első szakasz
_PIN_PROFIL_RESZEK = frozenset({"pins", "boards", "followers", "following"})              # a profil aloldalai, nem tábla
PIN_BEAGYAZ = "https://assets.pinterest.com/ext/embed.html?grid="
_PIN_TABLA_AZON = re.compile(r"(?!\.+/)[A-Za-z0-9_.-]{1,60}/(?!\.+$)[A-Za-z0-9_.%-]{1,120}")
_PIN_MASODIK_SZINT = frozenset({"co", "com", "org", "net", "ac", "gov"})
_IDOTARTAM = re.compile(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?")


class LinkHiba(ValueError):
    """Érvénytelen vagy nem támogatott link (a kliens hibája → 400)."""


def _eredmeny(tipus: str, azon: str | None = None, cim: str | None = None, kep: str | None = None,
              beagyaz: str | None = None) -> dict:
    return {"tipus": tipus, "azon": azon, "cim": cim, "kep": kep, "beagyaz": beagyaz}


def _kezdoido(lekerdezes: dict) -> int | None:
    """`t=` / `start=`: `90`, `90s`, `1m30s`, `1h2m3s` → másodperc (nem értelmezhető → None)."""
    for kulcs in ("t", "start"):
        ertek = (lekerdezes.get(kulcs) or [None])[0]
        if not ertek:
            continue
        if ertek.isdigit():
            mp = int(ertek)
        else:
            m = _IDOTARTAM.fullmatch(ertek)
            if not m or not any(m.groups()):
                continue
            ora, perc, mp_ = (int(g) if g else 0 for g in m.groups())
            mp = ora * 3600 + perc * 60 + mp_
        if 0 <= mp <= 1_000_000:
            return mp
    return None


def _youtube(host: str, parts: parse.SplitResult) -> dict | None:
    """A YouTube-alakok; ami nem felismerhető videó / lista (csatorna, főoldal, rossz azonosító…), az None → `web`."""
    szegmensek = [s for s in parts.path.split("/") if s]
    lekerdezes = parse.parse_qs(parts.query)
    lista_azon = (lekerdezes.get("list") or [None])[0]
    video = None
    lista_lehet = False
    if host == "youtu.be":
        if szegmensek and _ID_VIDEO.fullmatch(szegmensek[0]):
            video = szegmensek[0]
    elif szegmensek:
        elso = szegmensek[0]
        if elso == "watch":
            kandidat = (lekerdezes.get("v") or [None])[0]
            if kandidat and _ID_VIDEO.fullmatch(kandidat):
                video = kandidat
            lista_lehet = True
        elif elso == "playlist":
            lista_lehet = True
        elif elso in ("shorts", "embed", "live", "v") and len(szegmensek) >= 2:
            if elso == "embed" and szegmensek[1] == "videoseries":
                lista_lehet = True
            elif _ID_VIDEO.fullmatch(szegmensek[1]):
                video = szegmensek[1]
    if video is not None:
        beagyaz = f"https://www.youtube-nocookie.com/embed/{video}"
        start = _kezdoido(lekerdezes)
        if start:
            beagyaz += f"?start={start}"
        return _eredmeny("youtube", video, None, f"https://i.ytimg.com/vi/{video}/hqdefault.jpg", beagyaz)
    if lista_lehet and lista_azon and _ID_HOSSZU.fullmatch(lista_azon):
        return _eredmeny("youtube", f"list:{lista_azon}", None, None,
                         f"https://www.youtube-nocookie.com/embed/videoseries?list={lista_azon}")
    return None


def _pinterest_host(host: str) -> bool:
    """`pinterest.<tld>` vagy az aldomainje (`hu.pinterest.com`, `www.pinterest.co.uk`…); `pinterest.evil.com`,
    `evilpinterest.com`, `pinterest.com.evil.com` NEM."""
    cimkek = host.lower().split(".")
    if len(cimkek) < 2 or not all(cimkek):
        return False

    def tld(c: str) -> bool:
        return 2 <= len(c) <= 6 and c.isascii() and c.isalpha()

    if len(cimkek) >= 2 and cimkek[-2] == "pinterest" and tld(cimkek[-1]):
        return True
    return (len(cimkek) >= 3 and cimkek[-3] == "pinterest" and cimkek[-2] in _PIN_MASODIK_SZINT
            and len(cimkek[-1]) == 2 and tld(cimkek[-1]))


pinterest_host = _pinterest_host


def tabla_nev_cimbol(azon: str) -> str:
    """A Pinterest-tábla olvasható neve a `<felhasználó>/<tábla>` azonosítóból (a tábla-részből: százalék-kódolás
    visszafejtve, `-` → szóköz); üres eredménynél a teljes azonosító."""
    resz = azon.split("/", 1)[-1]
    try:
        resz = parse.unquote(resz)
    except (ValueError, UnicodeDecodeError):
        pass
    return " ".join(resz.replace("-", " ").split())[:300] or azon


def _pinterest(host: str, parts: parse.SplitResult) -> dict | None:
    """Pinterest-pin (`/pin/<számjegyek>/`), `pin.it/<kód>` rövid link vagy Pinterest-TÁBLA (`/<felhasználó>/<tábla>/`);
    minden más Pinterest-oldal → None (`web`). Csak `https`. A pin-azonosító a számjegyek; a rövid linknek nincs
    azonosítója; a tábla azonosítója `<felhasználó>/<tábla>` (a cím a tábla nevéből, hálózat nélkül; a beágyazott
    előnézet a Pinterest saját `assets.pinterest.com/ext/embed.html?grid=` oldala)."""
    if parts.scheme != "https":
        return None
    if host == "pin.it":
        return _eredmeny("pinterest") if _PIN_IT_UT.fullmatch(parts.path) else None
    if _pinterest_host(host):
        m = _PIN_UT.fullmatch(parts.path)
        if m:
            return _eredmeny("pinterest", m.group(1))
        t = _PIN_TABLA_UT.fullmatch(parts.path)
        if t:
            felh, tabla = t.group(1), t.group(2)
            if (felh.lower() not in _PIN_FOGLALT and not felh.startswith("_") and not tabla.startswith("_")
                    and tabla.lower() not in _PIN_PROFIL_RESZEK):
                azon = f"{felh}/{tabla}"
                return _eredmeny("pinterest-tabla", azon, tabla_nev_cimbol(azon), None,
                                 f"{PIN_BEAGYAZ}{azon}/")
    return None


def _drive_docs(host: str, parts: parse.SplitResult) -> dict | None:
    lekerdezes = parse.parse_qs(parts.query)
    if host == "drive.google.com":
        m = _DRIVE_MAPPA.fullmatch(parts.path)
        if m:
            azon = m.group(1)
            return _eredmeny("drive-mappa", azon, None, None,
                             f"https://drive.google.com/embeddedfolderview?id={azon}#grid")
        azon = None
        m = _DRIVE_FAJL.fullmatch(parts.path)
        if m:
            azon = m.group(1)
        elif parts.path in ("/open", "/uc"):
            kandidat = (lekerdezes.get("id") or [None])[0]
            if kandidat and _ID_HOSSZU.fullmatch(kandidat):
                azon = kandidat
        if azon:
            return _eredmeny("drive-fajl", azon, None, f"https://drive.google.com/thumbnail?id={azon}&sz=w400",
                             f"https://drive.google.com/file/d/{azon}/preview")
    elif host == "docs.google.com":
        m = _DOC.fullmatch(parts.path)
        if m:
            fajta, azon = m.group(1), m.group(2)
            beagyaz = None if fajta == "forms" else f"https://docs.google.com/{fajta}/d/{azon}/preview"
            return _eredmeny("google-doc", f"{fajta}:{azon}", None, None, beagyaz)
    return None


def _vezerlo_van(szoveg: str) -> bool:
    return any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in szoveg)


def _helyi_ut(ut: str) -> dict:
    kibontott = os.path.expanduser(ut) if ut.startswith("~") else ut
    if not kibontott.startswith("/") or kibontott.startswith("//") or "\x00" in kibontott:
        raise LinkHiba("a helyi mappa-linknek abszolút útnak kell lennie")
    if any(ord(c) < 32 or ord(c) == 127 for c in kibontott):
        raise LinkHiba("az út vezérlőkaraktert tartalmaz")
    return _eredmeny("mappa", os.path.normpath(kibontott))


def helyi_besorol(f: dict) -> dict:
    """A `felismer` helyi-út eredményét (`mappa`) pontosítja a fájlrendszerből: létező, NEM mappa → `fajl`
    (`azon` = a normalizált abszolút út, `cim` = a fájlnév). Nem létező út marad `mappa` (mint eddig). Más típust
    nem érint. A hívó dönti el, hogy a képfájlból képtári másolat lesz-e."""
    if f.get("tipus") != "mappa" or not f.get("azon"):
        return f
    ut = f["azon"]
    try:
        if os.path.exists(ut) and not os.path.isdir(ut):
            return _eredmeny("fajl", ut, os.path.basename(ut) or ut)
    except (OSError, ValueError):
        pass
    return f


def felismer(url: object) -> dict:
    """Besorolja a linket: {"tipus", "azon", "cim", "kep", "beagyaz"} (hiányzó érték None). HÁLÓZAT NÉLKÜL.

    Nem támogatott séma (`javascript:`, `data:`…), üres vagy szóközös érték → `LinkHiba`.
    """
    if not isinstance(url, str):
        raise LinkHiba("a link szöveg kell legyen")
    url = url.strip()
    if not url:
        raise LinkHiba("üres link")
    if len(url) > MAX_URL:
        raise LinkHiba(f"túl hosszú link ({len(url)} > {MAX_URL})")
    if url.startswith("/") or url.startswith("~"):
        return _helyi_ut(url)               # a helyi út lehet szóközös („Mobile Documents”); a vezérlőkaraktert a `_helyi_ut` tiltja
    if _vezerlo_van(url):
        raise LinkHiba("a link szóközt vagy vezérlőkaraktert tartalmaz")
    try:
        parts = parse.urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise LinkHiba("értelmezhetetlen link") from exc
    if parts.scheme == "file":
        if parts.netloc not in ("", "localhost"):
            raise LinkHiba("a file:// link csak a helyi gépre mutathat")
        return _helyi_ut(parse.unquote(parts.path))
    if parts.scheme not in ("http", "https"):
        raise LinkHiba(f"nem támogatott link-séma: {parts.scheme or '(nincs)'}")
    host = parts.hostname
    if not host:
        raise LinkHiba("a linkből hiányzik a hoszt")
    if port is None and parts.username is None and parts.password is None:
        if host == "youtu.be" or host in _YT_HOSZTOK:
            talalat = _youtube(host, parts)
        elif host == "pin.it" or _pinterest_host(host):
            talalat = _pinterest(host, parts)
        else:
            talalat = _drive_docs(host, parts)
        if talalat is not None:
            return talalat
    return _eredmeny("web", None, host[4:] if host.startswith("www.") else host)


# ------------------------------------------------------------------------------------- YouTube-adat

_zar = threading.Lock()
_gyorsitotar: dict = {}          # azon → (lejárat | None, érték | None): a siker örök (None, érték), a hiba 60 mp


def _most() -> float:
    return time.monotonic()


class _NincsAtiranyitas(request.HTTPRedirectHandler):
    """Átirányítást nem követ: a kérés csak a saját magunk által épített címre mehet."""

    def redirect_request(self, *args, **kwargs):
        return None


def _alap_leker(url: str, idokorlat: float) -> bytes:
    kerd = request.Request(url, headers={"User-Agent": "RedString/1", "Accept": "application/json"})
    with request.build_opener(_NincsAtiranyitas).open(kerd, timeout=idokorlat) as valasz:
        adat = valasz.read(MAX_VALASZ + 1)
    if len(adat) > MAX_VALASZ:
        raise ValueError("túl nagy válasz")
    return adat


def _oembed_lekerdez(oembed_url: str, leker, idokorlat: float) -> dict | None:
    """Az oEmbed-válasz JSON-objektuma, vagy None (hiba, időtúllépés, értelmezhetetlen / túl nagy válasz)."""
    try:
        nyers = leker(oembed_url, idokorlat)
        if not isinstance(nyers, (bytes, bytearray)) or len(nyers) > MAX_VALASZ:
            return None
        adat = json.loads(bytes(nyers).decode("utf-8"))
    except (OSError, ValueError, TypeError, KeyError, HTTPException, RecursionError):
        return None        # hiba / időtúllépés / értelmezhetetlen válasz → nincs adat (a hívó web-linkként él tovább)
    return adat if isinstance(adat, dict) else None


def _szoveg_mezo(adat: dict, kulcs: str, maximum: int) -> str | None:
    ertek = adat.get(kulcs)
    return ertek[:maximum] if isinstance(ertek, str) and ertek.strip() else None


def _lekerdez(azon: str, leker, idokorlat: float) -> dict | None:
    url = OEMBED + parse.quote(f"https://www.youtube.com/watch?v={azon}", safe="")
    adat = _oembed_lekerdez(url, leker, idokorlat)
    if adat is None:
        return None
    kep = adat.get("thumbnail_url")
    kep = kep if isinstance(kep, str) and kep.startswith("https://") and len(kep) <= 2000 else None
    cim = _szoveg_mezo(adat, "title", 300)
    if cim is None and kep is None:
        return None
    return {"cim": cim, "szerzo": _szoveg_mezo(adat, "author_name", 300), "kep": kep}


def _gyors(kulcs: str, lekerdezo) -> dict | None:
    """Közös gyorsítótár-logika: a siker örök, a hiba 60 mp; ≤ 500 elem."""
    most = _most()
    with _zar:
        bejegyzes = _gyorsitotar.get(kulcs)
        if bejegyzes is not None:
            lejarat, ertek = bejegyzes
            if lejarat is None:
                return dict(ertek)
            if most < lejarat:
                return None
            del _gyorsitotar[kulcs]
    ertek = lekerdezo()
    with _zar:
        _gyorsitotar.pop(kulcs, None)
        _gyorsitotar[kulcs] = (None, ertek) if ertek is not None else (_most() + HIBA_JEGYZES_MP, None)
        while len(_gyorsitotar) > GYORSITOTAR_MAX:
            del _gyorsitotar[next(iter(_gyorsitotar))]
    return dict(ertek) if ertek is not None else None


def youtube_adat(azon: object, *, leker=None, idokorlat: float = 4.0) -> dict | None:
    """{"cim", "szerzo", "kep"} az oEmbed-ből, vagy None (hiba, időtúllépés, lista-azonosító).

    `leker(url, idokorlat) -> bytes` beadható (alap: urllib, válasz ≤ 200 000 bájt). Memória-gyorsítótár
    azonosítónként (≤ 500 elem); a sikertelen lekérést 60 mp-ig jegyzi.
    """
    if not isinstance(azon, str) or not _ID_VIDEO.fullmatch(azon):
        return None
    return _gyors(azon, lambda: _lekerdez(azon, leker or _alap_leker, idokorlat))


def pin_kep_rendben(kep: object) -> bool:
    """A Pinterest-bélyegkép csak `https://` és `pinimg.com` (vagy aldomainje) hosztról fogadható el."""
    if not isinstance(kep, str) or len(kep) > 2000 or not kep.startswith("https://"):
        return False
    try:
        host = parse.urlsplit(kep).hostname
    except ValueError:
        return False
    return bool(host) and (host == "pinimg.com" or host.endswith(".pinimg.com"))


def _pin_kanonikus(url: object) -> tuple | None:
    """(gyorsítótár-kulcs, a SAJÁT ÉPÍTÉSŰ kanonikus link) egy felismert Pinterest-linkre; más → None. A kanonikus link
    a számjegyekből / a rövid kódból épül, nem a felhasználó nyers szövegéből."""
    try:
        f = felismer(url)
        parts = parse.urlsplit(str(url).strip())
    except (LinkHiba, ValueError):
        return None
    if f["tipus"] != "pinterest":
        return None
    if f["azon"]:
        return f"pin:{f['azon']}", f"https://www.pinterest.com/pin/{f['azon']}/"
    kod = _PIN_IT_UT.fullmatch(parts.path).group(1)
    return f"pin.it:{kod}", f"https://pin.it/{kod}"


def pinterest_adat(url: object, *, leker=None, idokorlat: float = 4.0) -> dict | None:
    """{"cim", "szerzo", "kep"} a Pinterest oEmbed-ből egy FELISMERT Pinterest-linkre, vagy None.

    A lekérés EGYETLEN, saját építésű címre megy: `https://www.pinterest.com/oembed.json?url=<kódolt link>`
    (időkorlát 4 mp, átirányítás nélkül, válasz ≤ 200 000 bájt). A `kep` csak https + pinimg.com hosztról
    fogadható el (más → None). Gyorsítótár és hibajegyzés a YouTube-éval azonos."""
    kanon = _pin_kanonikus(url)
    if kanon is None:
        return None
    kulcs, link = kanon

    def lekerdezo() -> dict | None:
        adat = _oembed_lekerdez(PIN_OEMBED + parse.quote(link, safe=""), leker or _alap_leker, idokorlat)
        if adat is None:
            return None
        kep = adat.get("thumbnail_url")
        kep = kep if pin_kep_rendben(kep) else None
        cim = _szoveg_mezo(adat, "title", 300)
        if cim is None and kep is None:
            return None
        return {"cim": cim, "szerzo": _szoveg_mezo(adat, "author_name", 300), "kep": kep}

    return _gyors(kulcs, lekerdezo)


# ------------------------------------------------------------------------------------ Pinterest-tábla

PIDGETS = "https://widgets.pinterest.com/v3/pidgets/boards/"
MAX_TABLA_VALASZ = 1_500_000           # a pidgets-válasz (≈ 25–50 pin) nagyobb, mint egy oEmbed-válasz
_PIN_KEP_MERETEK = ("236x", "237x", "564x")


def _alap_leker_nagy(url: str, idokorlat: float) -> bytes:
    kerd = request.Request(url, headers={"User-Agent": "RedString/1", "Accept": "application/json"})
    with request.build_opener(_NincsAtiranyitas).open(kerd, timeout=idokorlat) as valasz:
        adat = valasz.read(MAX_TABLA_VALASZ + 1)
    if len(adat) > MAX_TABLA_VALASZ:
        raise ValueError("túl nagy válasz")
    return adat


def _pidgets_adat(azon: str, leker, idokorlat: float) -> dict | None:
    """Az 1. ág: a (nem dokumentált) pidgets JSON — a tábla neve + az első pin képe (vagy a tábla bélyegképe)."""
    try:
        nyers = leker(f"{PIDGETS}{azon}/pins/", idokorlat)
        if not isinstance(nyers, (bytes, bytearray)) or len(nyers) > MAX_TABLA_VALASZ:
            return None
        adat = json.loads(bytes(nyers).decode("utf-8"))
    except (OSError, ValueError, TypeError, KeyError, HTTPException, RecursionError):
        return None
    if not isinstance(adat, dict) or adat.get("status") not in (None, "success"):
        return None
    belso = adat.get("data")
    if not isinstance(belso, dict):
        return None
    tabla = belso.get("board") if isinstance(belso.get("board"), dict) else {}
    cim = _szoveg_mezo(tabla, "name", 300)
    kep = None
    pinek = belso.get("pins")
    for pin in (pinek if isinstance(pinek, list) else [])[:25]:
        kepek = pin.get("images") if isinstance(pin, dict) else None
        if not isinstance(kepek, dict):
            continue
        for meret in _PIN_KEP_MERETEK:
            jel = kepek.get(meret)
            cim_url = jel.get("url") if isinstance(jel, dict) else None
            if pin_kep_rendben(cim_url):
                kep = cim_url
                break
        if kep:
            break
    if kep is None and pin_kep_rendben(tabla.get("image_thumbnail_url")):
        kep = tabla["image_thumbnail_url"]
    if cim is None and kep is None:
        return None
    return {"cim": cim, "kep": kep}


def _tabla_oembed(azon: str, leker, idokorlat: float) -> dict | None:
    """A 2. ág: az oEmbed — csak a cím (a tábla-oEmbednek nincs bélyegképe)."""
    link = f"https://www.pinterest.com/{azon}/"
    adat = _oembed_lekerdez(PIN_OEMBED + parse.quote(link, safe=""), leker, idokorlat)
    if adat is None:
        return None
    cim = _szoveg_mezo(adat, "title", 300)
    return {"cim": cim, "kep": None} if cim else None


def pinterest_tabla_adat(azon: object, *, leker=None, idokorlat: float = 4.0) -> dict | None:
    """{"cim", "kep"} egy Pinterest-táblára (`azon` = `<felhasználó>/<tábla>`): előbb a pidgets JSON (név + az első
    kép, csak `pinimg.com`), ha az nem megy, az oEmbed (cím). Egyik sem → None (a hívó a tábla nevét használja a
    címből). Csak SAJÁT ÉPÍTÉSŰ címekre megy (az azonosító mintája szigorú), időkorláttal, átirányítás nélkül;
    `leker(url, idokorlat) -> bytes` beadható. A sikert örökre, a hibát 60 mp-ig jegyzi a gyorsítótár."""
    if not isinstance(azon, str) or not _PIN_TABLA_AZON.fullmatch(azon):
        return None
    leker_fv = leker or _alap_leker_nagy

    def lekerdezo() -> dict | None:
        return _pidgets_adat(azon, leker_fv, idokorlat) or _tabla_oembed(azon, leker_fv, idokorlat)

    return _gyors(f"tabla:{azon}", lekerdezo)
