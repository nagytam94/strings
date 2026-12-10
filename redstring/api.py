"""api — a Strings tábla-API magja, szállítás-független.

A tábla-API-t két szállító szolgálja ki: a saját stdlib-szerver (`szerver.py`) és egy befogadó felület FastAPI-modulja.
A logika egy helyen él: `kezel(korny, metodus, ut, lekerdezes, torzs, fejlecek)` útvonalat illeszt, metódust ellenőriz
(405), a törzset értelmezi (JSON: 400; a `csatolmany` POST törzse nyers kép), és `(állapotkód, válasz)` párt ad. A válasz
JSON-objektum (`dict`) — kivéve a bináris végpontokat (kép), ott egy `Nyers` objektum (bájtok + Content-Type +
fejlécek). Hibánál `ApiHiba`-t dob, amit a szállító `{"hiba": …, **tobblet}` válasszá alakít (405-nél `Allow`).

A szállító dolga: Host / Origin védelem, `Content-Type` (415) és törzsméret (413) — a határokat a `torzs_szabaly`
adja —, a kötelező fejlécek, a statikus fájlok. Csak stdlib, Python 3.9-kompatibilis.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib import parse

from . import VERZIO, beallitasok, csatolmany, export, frissites, kutatas, linkek, muveletek, tarolo
from .csatolmany import CsatolmanyHiba

MAX_TORZS = 4_000_000
KEPESSEGEK = ("szin",)          # a szerver képességei (`/api/egeszseg`): a felület csak ezek meglétekor kínál új szerkesztést
MAX_KEP_TORZS = csatolmany.MAX_KEP
_TABLA_UT = re.compile(r"/tabla/([^/]+)(?:/(verzio|mentesek|visszaallit|kartya|export|csatolmany-utbol|csatolmany|kutatas)"
                       r"|/mentes/([^/]+)|/csatolmany/([^/]+))?")
BIZTONSAGI_NYERS = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox; frame-ancestors 'none'"}


class Nyers:
    """Bináris (nem JSON) válasz: `.bajtok` (bytes) · `.tipus` (Content-Type) · `.fejlecek` (dict: MINDEN további
    fejléc, a `Cache-Control`, `X-Content-Type-Options` és `Content-Security-Policy` is — a szállító ezeket küldi, és
    a saját alapértelmezésével ütköző nevet (pl. `Cache-Control`) ez írja felül, kis-nagybetűtől függetlenül)."""

    def __init__(self, bajtok: bytes, tipus: str, fejlecek: dict | None = None) -> None:
        self.bajtok = bajtok
        self.tipus = tipus
        self.fejlecek = dict(fejlecek or {})


def torzs_szabaly(metodus: str, ut: str) -> tuple:
    """A szállítónak: a kérés törzsére vonatkozó szabály → (legnagyobb méret bájtban, fajta). Fajta: `"json"`
    (`application/json`) vagy `"kep"` (`image/*` vagy `application/octet-stream` — a `csatolmany` POST nyers képtörzse,
    20 MB). A többi út marad 4 MB JSON. `ut`: az `/api` UTÁNI rész."""
    m = _TABLA_UT.fullmatch(ut)
    if metodus == "POST" and m and m.group(2) == "csatolmany":
        return MAX_KEP_TORZS, "kep"
    return MAX_TORZS, "json"


def torzs_tipus_rendben(fajta: str, content_type: str | None) -> bool:
    """Igaz, ha a `Content-Type` (paraméterek nélkül, kisbetűsítve) megfelel a `torzs_szabaly` fajtájának."""
    tipus = (content_type or "").split(";")[0].strip().lower()
    if fajta == "kep":
        return tipus == "application/octet-stream" or (tipus.startswith("image/") and len(tipus) > 6)
    return tipus == "application/json"


class ApiHiba(Exception):
    """Kezelt hiba: a szállító a kódot és a magyar üzenetet adja a kliensnek.

    `.kod` (int) · `.uzenet` (str) · `.tobblet` (dict | None — a JSON-ba kerülő további mezők, pl. a 409 `verzio` és
    `tabla` mezői) · `.allow` (str | None — a 405-höz tartozó `Allow` fejléc)."""

    def __init__(self, kod: int, uzenet: str, tobblet: dict | None = None, allow: str | None = None) -> None:
        super().__init__(uzenet)
        self.kod = kod
        self.uzenet = uzenet
        self.tobblet = tobblet
        self.allow = allow


def alap_felfedo(ut: str) -> None:
    """Megmutatja az utat a Finderben (`open -R`: nem nyit meg és nem futtat). Shell nélkül, időkorláttal."""
    subprocess.run(["/usr/bin/open", "-R", ut], timeout=5, check=True,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Kornyezet:
    """Amit a `kezel` a szállítótól kap: `.mappa` (Path, az adatmappa), `.felfedo(ut)` (hívható; alap: a Finder-mutató),
    `.link_leker(url, idokorlat) -> bytes` (hívható | None; a YouTube-adathoz — alap: urllib), `.keresek() -> int`
    (hívható; a szállító indulása óta kiszolgált kérések száma, az `/egeszseg` mezője — alap: mindig 0),
    `.munkas_indit(mappa)` (hívható; a kutatás-munkás indítása egy kérés felvétele után — alap: leválasztott
    `redstring kutat-munkas` folyamat; a tesztben hamis) és `.kutato(tema) -> dict` (a kutató; a `munkas_indit` alapja
    nem használja — új folyamatban fut —, csak a `szal_munkas_indito`-val összekötve) és `.frissito` (a frissítés-kereső,
    `frissites.Frissito`; alap: a valódi — publikus buildben keres, belső buildben semmit nem csinál). A kulcsszavas
    paraméterek KULCSSZAVASAK, hogy a meglévő szállítók (a Terminal-modul pozícionális hívása) változatlanul működjenek."""

    def __init__(self, mappa: Path, felfedo=None, link_leker=None, keresek=None, *, kutato=None,
                 munkas_indit=None, elerheto=None, mappa_megnyito=None, frissito=None) -> None:
        self.mappa = Path(mappa)
        self.frissito = frissito or frissites.Frissito()
        self.felfedo = felfedo or alap_felfedo
        self.mappa_megnyito = mappa_megnyito or beallitasok.finder_megnyito     # a Beállítások „Megnyitás a Finderben” gombja: csak a saját adatmappa
        self.link_leker = link_leker
        self.keresek = keresek or (lambda: 0)
        self.kutato = kutato
        self.munkas_indit = munkas_indit or (kutatas.szal_munkas_indito(kutato) if kutato else kutatas.alap_munkas_indit)
        # a kutatás képessége: alap a valódi ellenőrzés (`kutatas.elerheto`); beinjektált kutató / munkás-indító
        # (teszt) mellett a hívó vállalja, hogy van
        nyers_elerheto = elerheto or ((lambda: (True, "")) if (kutato or munkas_indit) else (lambda: kutatas.elerheto()))
        # az `/egeszseg` SOHA nem vár a `claude`-ra: beinjektált `elerheto`-nél (gyors, teszt) annak értéke, különben a
        # háttérszálon futó ellenőrzés pillanatnyi állapota (`ellenorzes` | `van` | `nincs`)
        self.valodi_elerheto = not (elerheto or kutato or munkas_indit)
        if not self.valodi_elerheto:
            nyers_allapot = lambda: (lambda v: ("van" if v[0] else "nincs", v[1]))(nyers_elerheto())
        else:
            nyers_allapot = lambda: kutatas.elerheto_allapot()
        # a Beállítások Kutasd ki-kapcsolója: kikapcsolva a kutatás „nincs” (a felület nem kínálja, a kérés 503) — a környezeti
        # változó (`REDSTRING_KUTATAS=ki`) erősebb, annak szövege marad. A `nyers_*` a kapcsoló NÉLKÜLI észlelés (a panelnek).
        self.nyers_elerheto, self.nyers_allapot = nyers_elerheto, nyers_allapot
        self.elerheto = self._kapcsolos_elerheto
        self.elerheto_allapot = self._kapcsolos_allapot

    def _beallitas_ki(self) -> bool:
        return not kutatas.kornyezet_ki() and beallitasok.kutatas_ki(self.mappa)

    def _kapcsolos_elerheto(self) -> tuple:
        return (False, kutatas.KI_BEALLITAS_SZOVEG) if self._beallitas_ki() else self.nyers_elerheto()

    def _kapcsolos_allapot(self) -> tuple:
        if self._beallitas_ki():
            return ("nincs", beallitasok.fajl_hiba(self.mappa) or kutatas.KI_BEALLITAS_SZOVEG)   # sérült fájl: a szöveg jelzi
        return self.nyers_allapot()


# ------------------------------------------------------------------------------------------ törzs

def _torzs_json(torzs: bytes | None) -> dict:
    """A kérés JSON-törzse (objektum): nincs / hibás JSON / nem objektum → 400."""
    if not torzs:
        raise ApiHiba(400, "hiányzik a JSON-törzs")
    if len(torzs) > MAX_TORZS:
        raise ApiHiba(413, "túl nagy kérés-törzs")
    try:
        obj = json.loads(bytes(torzs).decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise ApiHiba(400, "a törzs nem érvényes JSON") from None
    if not isinstance(obj, dict):
        raise ApiHiba(400, "a törzs JSON-objektum kell legyen")
    return obj


# ------------------------------------------------------------------------------------- útvonalak

def _csak(metodus: str, *engedett: str) -> None:
    if metodus not in engedett:
        raise ApiHiba(405, "nem támogatott metódus", allow=", ".join(engedett))


def _nev_kell(nev: str) -> None:
    if not tarolo.nev_rendben(nev):
        raise ApiHiba(404, "nincs ilyen tábla")


def _utkozes(korny: Kornyezet, nev: str) -> ApiHiba:
    """409: az aktuális állapottal (a kliens ebből összefésül)."""
    tabla, ver = None, None
    try:
        tabla, ver = tarolo.olvas(korny.mappa, nev)
    except FileNotFoundError:
        pass
    except tarolo.TablaHiba:
        try:
            ver = tarolo.aktualis_verzio(korny.mappa, nev)
        except tarolo.TablaHiba:
            ver = None
    return ApiHiba(409, "a tábla közben megváltozott", {"verzio": ver, "tabla": tabla})


def _tabla_olvas(korny: Kornyezet, nev: str) -> tuple:
    _nev_kell(nev)
    try:
        tabla, ver = tarolo.olvas(korny.mappa, nev)
    except FileNotFoundError:
        raise ApiHiba(404, "nincs ilyen tábla") from None
    except tarolo.TablaHiba as exc:
        raise ApiHiba(500, f"a(z) {nev} tábla fájlja hibás: {exc}") from None
    return 200, {"tabla": tabla, "verzio": ver}


def _tabla_ir(korny: Kornyezet, nev: str, torzs: bytes | None) -> tuple:
    if not tarolo.nev_rendben(nev):
        raise ApiHiba(400, "érvénytelen táblanév")
    obj = _torzs_json(torzs)
    elozo = obj.get("elozo")
    if "tabla" not in obj or (elozo is not None and not isinstance(elozo, str)):
        raise ApiHiba(400, "a törzs: {\"tabla\": {…}, \"elozo\": \"<változat>\" | null}")
    try:
        eredmeny = tarolo.ir(korny.mappa, nev, obj["tabla"], elozo)
    except tarolo.Utkozes:
        raise _utkozes(korny, nev) from None
    except tarolo.TablaHiba as exc:
        raise ApiHiba(400, str(exc)) from None
    return 200, eredmeny


def _verzio(korny: Kornyezet, nev: str) -> tuple:
    try:
        return 200, {"verzio": tarolo.aktualis_verzio(korny.mappa, nev)}
    except tarolo.TablaHiba as exc:
        raise ApiHiba(500, str(exc)) from None


def _mentes_olvas(korny: Kornyezet, nev: str, mentes_id: str) -> tuple:
    try:
        tabla = tarolo.mentes_olvas(korny.mappa, nev, mentes_id)
    except FileNotFoundError:
        raise ApiHiba(404, "nincs ilyen mentés") from None
    except tarolo.TablaHiba as exc:
        raise ApiHiba(500, f"a mentés hibás: {exc}") from None
    return 200, {"tabla": tabla}


def _visszaallit(korny: Kornyezet, nev: str, torzs: bytes | None) -> tuple:
    obj = _torzs_json(torzs)
    mentes, elozo = obj.get("mentes"), obj.get("elozo")
    if not isinstance(mentes, str) or (elozo is not None and not isinstance(elozo, str)):
        raise ApiHiba(400, "a törzs: {\"mentes\": \"<id>\", \"elozo\": \"<változat>\" | null}")
    try:
        eredmeny = tarolo.visszaallit(korny.mappa, nev, mentes, elozo)
    except FileNotFoundError:
        raise ApiHiba(404, "nincs ilyen mentés") from None
    except tarolo.Utkozes:
        raise _utkozes(korny, nev) from None
    except tarolo.TablaHiba as exc:
        raise ApiHiba(500, f"a visszaállítás nem sikerült: {exc}") from None
    return 200, eredmeny


def _kartya(korny: Kornyezet, nev: str, torzs: bytes | None) -> tuple:
    obj = _torzs_json(torzs)
    if not isinstance(obj.get("cim"), str):
        raise ApiHiba(400, "a törzs: {\"cim\": \"…\", \"pontok\"?, \"linkek\"?, \"jelolesek\"?, \"forras\"?}")
    pontok, link_lista, jelolesek = obj.get("pontok", []), obj.get("linkek", []), obj.get("jelolesek", [])
    forras = obj.get("forras")
    if forras is not None and not isinstance(forras, str):
        raise ApiHiba(400, "a forras szöveg kell legyen")
    try:
        eredmeny = tarolo.modosit(korny.mappa, nev, lambda t: muveletek.kartya_hozzaad(
            t, obj["cim"], pontok, link_lista, jelolesek, forras))
    except FileNotFoundError:
        raise ApiHiba(404, "nincs ilyen tábla") from None
    except tarolo.TablaHiba as exc:
        raise ApiHiba(400, str(exc)) from None
    return 200, {"verzio": eredmeny["verzio"], "id": eredmeny["eredmeny"]}


def _export(korny: Kornyezet, nev: str, torzs: bytes | None) -> tuple:
    _torzs_json(torzs)
    try:
        tabla, _ = tarolo.olvas(korny.mappa, nev)
    except FileNotFoundError:
        raise ApiHiba(404, "nincs ilyen tábla") from None
    except tarolo.TablaHiba as exc:
        raise ApiHiba(500, f"a(z) {nev} tábla fájlja hibás: {exc}") from None
    ut = export.alap_ut(korny.mappa, nev)
    kihagyott = export.kiir(ut, tabla)
    return 200, {"ut": str(ut), "kihagyott": kihagyott}


def _link(korny: Kornyezet, lekerdezes: str) -> tuple:
    url = (parse.parse_qs(lekerdezes, keep_blank_values=True).get("url") or [None])[0]
    if url is None:
        raise ApiHiba(400, "hiányzik az url paraméter")
    try:
        f = linkek.helyi_besorol(linkek.felismer(url))
    except linkek.LinkHiba as exc:
        raise ApiHiba(400, str(exc)) from None
    if f["tipus"] == "youtube" and not str(f["azon"]).startswith("list:"):
        adat = linkek.youtube_adat(f["azon"], leker=korny.link_leker)
        if adat:
            f["cim"] = adat.get("cim") or f["cim"]
            f["kep"] = adat.get("kep") or f["kep"]
    elif f["tipus"] == "pinterest":
        adat = linkek.pinterest_adat(url, leker=korny.link_leker)
        if adat:
            f["cim"] = adat.get("cim") or f["cim"]
            f["kep"] = adat.get("kep") or f["kep"]
    elif f["tipus"] == "pinterest-tabla":
        adat = linkek.pinterest_tabla_adat(f["azon"], leker=korny.link_leker)
        if adat:
            f["cim"] = adat.get("cim") or f["cim"]
            f["kep"] = adat.get("kep") or f["kep"]
    return 200, {k: f.get(k) for k in ("tipus", "azon", "cim", "kep", "beagyaz")}


def _kutatas_felvesz(korny: Kornyezet, nev: str, torzs: bytes | None) -> tuple:
    """`POST /api/tabla/<n>/kutatas` — `{"kartya": id, "pont": id?}` → 201 a kérés; a munkás indul. A téma a MENTETT
    táblából áll össze (a kliens szabad szöveget nem küld)."""
    van, ok = korny.elerheto()
    if not van:   # nem kerül a sorba: a felület amúgy sem kínálja, de egy régi / kézi kérés se vegyen fel semmit
        raise ApiHiba(503, f"A kutatás most nem elérhető: {ok}. {kutatas.HIANY_SZOVEG}")
    obj = _torzs_json(torzs)
    try:
        kerelem = kutatas.kerelem_letrehoz(korny.mappa, nev, obj.get("kartya"), obj.get("pont"))
    except kutatas.KutatasHiba as hiba:
        raise ApiHiba(hiba.kod, hiba.uzenet, hiba.tobblet) from None
    except OSError as exc:
        sys.stderr.write(f"[redstring] a kutatás-kérés mentése nem sikerült: {type(exc).__name__}: {str(exc)[:200]}\n")
        raise ApiHiba(500, "a kutatás-kérés mentése nem sikerült") from None
    _munkas_indit(korny)
    return 201, kerelem


def _kutatas_lista(korny: Kornyezet, nev: str) -> tuple:
    """`GET /api/tabla/<n>/kutatas` → {"keresek": […legújabb elöl, ≤ 50], "plafon": {…}} (előtte lusta söprés)."""
    try:
        tarolo.olvas(korny.mappa, nev)
    except FileNotFoundError:
        raise ApiHiba(404, "nincs ilyen tábla") from None
    except tarolo.TablaHiba as exc:
        raise ApiHiba(500, f"a(z) {nev} tábla fájlja hibás: {exc}") from None
    try:
        valasz = kutatas.kerelmek(korny.mappa, nev)
        gazdatlan = kutatas.arva_var(korny.mappa)
    except OSError as exc:
        sys.stderr.write(f"[redstring] a kutatás-sor olvasása nem sikerült: {type(exc).__name__}: {str(exc)[:200]}\n")
        raise ApiHiba(500, "a kutatás-sor olvasása nem sikerült") from None
    if gazdatlan:                                  # a sornak nincs gazdája (sikertelen indítás / megszakadt munkás)
        _munkas_indit(korny)
    if kutatas.ki_van(korny.mappa):                # a függők szünetelnek: a panel ezt mutatja
        valasz = dict(valasz, szunetel=True)
    return 200, valasz


def _munkas_indit(korny: Kornyezet) -> None:
    """A munkás indítása; a hibája nem bukás (a kérés `var` marad, a következő kérés / indulás újra indítja). Kikapcsolt
    kutatásnál (környezet vagy kapcsoló) nem indul el: a függők `var`-ban maradnak (szünetel)."""
    if kutatas.ki_van(korny.mappa):
        return
    try:
        korny.munkas_indit(korny.mappa)
    except (OSError, subprocess.SubprocessError) as exc:
        sys.stderr.write(f"[redstring] a kutatás-munkás nem indult el: {type(exc).__name__}: {str(exc)[:200]}\n")


def _felfed(korny: Kornyezet, torzs: bytes | None) -> tuple:
    ut = _torzs_json(torzs).get("ut")
    if not isinstance(ut, str) or not ut or "\x00" in ut:
        raise ApiHiba(400, "a törzs: {\"ut\": \"<abszolút helyi út>\"}")
    ut = os.path.expanduser(ut) if ut.startswith("~") else ut
    if not os.path.isabs(ut):
        raise ApiHiba(400, "abszolút út kell")
    if not os.path.lexists(ut):
        raise ApiHiba(404, "nincs ilyen út")
    try:
        korny.felfedo(ut)
    except (OSError, subprocess.SubprocessError):
        raise ApiHiba(500, "a megmutatás a Finderben nem sikerült") from None
    return 200, {"ok": True}


def _beallitas_hiba(hiba: beallitasok.BeallitasHiba) -> ApiHiba:
    return ApiHiba(hiba.kod, str(hiba))


def _beallitasok_allapot(korny: Kornyezet) -> dict:
    """A Beállítások-panel egész képe (SOSEM VÁRAKOZIK a `claude`-ra: a keresés háttérszálon fut, addig `claude: null`)."""
    b, fajl_hiba = beallitasok.betolt(korny.mappa)
    allapot, ok = korny.nyers_allapot()
    claude = beallitasok.claude_info() if korny.valodi_elerheto and not kutatas.kornyezet_ki() else None
    return {"verzio": VERZIO, "beallitasok": b,
            "kutatas": {"allapot": allapot, "ok": ok, "kapcsolo": b["kutatas"], "beallitas_hiba": fajl_hiba, "kornyezet_ki": kutatas.kornyezet_ki(),
                        "claude": claude},
            "ai": beallitasok.parancs_allapot(),
            "adat": beallitasok.adat_allapot(korny.mappa)}


def _beallitasok_utvonal(korny: Kornyezet, metodus: str, ut: str, torzs: bytes | None, fejlecek: dict | None) -> tuple:
    """`/beallitasok` (GET: a panel képe · POST: beállítás írása) és a műveletek (POST): `kutatas-ellenorzes` ·
    `parancs` (a `redstring` parancs bekötése) · `mappa-megnyit` (a SAJÁT adatmappa a Finderben, útvonal nélkül) ·
    `mappa-csere` ({"ut"}: a táblák MÁSOLÁSA az új mappába). Idegen eredetű böngésző-kérés → 403 (mint a fájl-végpontoknál)."""
    _same_origin(fejlecek)
    resz = ut[len("/beallitasok"):]
    try:
        if resz == "":
            _csak(metodus, "GET", "POST")
            if metodus == "POST":
                beallitasok.ir(korny.mappa, _torzs_json(torzs))
            return 200, _beallitasok_allapot(korny)
        _csak(metodus, "POST")
        if resz == "/kutatas-ellenorzes":
            if korny.valodi_elerheto:
                kutatas.elerheto_torol()
                kutatas.elerheto_hatterben()
                beallitasok.claude_info(frissit=True)
            return 200, _beallitasok_allapot(korny)
        if resz == "/parancs":
            return 200, beallitasok.parancs_bekot()
        if resz == "/mappa-megnyit":
            try:
                korny.mappa_megnyito(str(korny.mappa))
            except (OSError, subprocess.SubprocessError):
                raise ApiHiba(500, "a mappa megnyitása a Finderben nem sikerült") from None
            return 200, {"ok": True}
        if resz == "/mappa-alap":
            return 200, beallitasok.mappa_alapra()
        if resz == "/mappa-csere":
            return 200, beallitasok.mappa_csere(korny.mappa, _torzs_json(torzs).get("ut"))
    except beallitasok.BeallitasHiba as hiba:
        raise _beallitas_hiba(hiba) from None
    except OSError as exc:
        sys.stderr.write(f"[redstring] beállítások: {type(exc).__name__}: {str(exc)[:200]}\n")
        raise ApiHiba(500, "a művelet fájlrendszer-hibára futott (a mappa vagy a beállítások fájlja nem írható / olvasható); "
                           "nem változott semmi, próbáld újra, vagy válassz másik mappát") from None
    raise ApiHiba(404, "nincs ilyen cím")


def _frissites_utvonal(korny: Kornyezet, metodus: str, ut: str, torzs: bytes | None, fejlecek: dict | None) -> tuple:
    """`GET /frissites` (az állapot; auto bekapcsolva és 24 óránál régebbi keresésnél háttérkeresést indít) · `POST`:
    `/frissites/keres` (most keres) · `/frissites/auto` {"auto": bool} · `/frissites/letolt` (letöltés + sha256 ellenőrzés a
    `…/Strings/frissites/<verzió>/` mappába) · `/frissites/nyugta` (a frissítő-napló eredményének nyugtázása).
    Mindenhol same-origin kell (a GET mellékhatásos: hálózati kérést indíthat); belső buildben az író végpontok 409-et adnak."""
    _same_origin(fejlecek)
    f = korny.frissito
    resz = ut[len("/frissites"):]
    kut = kutatas.munkas_fut(korny.mappa)         # fut-e „Kutasd ki” munkás (olvasó ellenőrzés, nem hoz létre semmit)
    if resz == "":
        _csak(metodus, "GET")
        return 200, f.allapot(hatter=True, kutatas_fut=kut)
    if resz not in ("/keres", "/auto", "/letolt", "/nyugta"):
        raise ApiHiba(404, "nincs ilyen cím")
    _csak(metodus, "POST")
    if not f.elerheto():
        raise ApiHiba(409, "a belső példány a telepit.sh-val frissül")
    try:
        if resz == "/keres":
            return 200, f.keres()
        if resz == "/letolt":
            return 200, f.letolt(kutatas_fut=kut)
        if resz == "/nyugta":
            f.nyugta()
            return 200, f.allapot(kutatas_fut=kut)
        be = _torzs_json(torzs).get("auto")
        if not isinstance(be, bool):
            raise ApiHiba(400, "a törzs: {\"auto\": true | false}")
        f.auto_allit(be)
        return 200, f.allapot(kutatas_fut=kut)
    except frissites.FrissitesHiba as hiba:
        raise ApiHiba(hiba.kod, hiba.uzenet) from None
    except OSError as exc:
        sys.stderr.write(f"[redstring] frissítés: {type(exc).__name__}: {str(exc)[:200]}\n")
        raise ApiHiba(500, "az állapotfájl nem írható") from None


def _csatolmany_hiba(hiba: CsatolmanyHiba) -> ApiHiba:
    return ApiHiba(hiba.kod, hiba.uzenet)


def _same_origin(fejlecek: dict | None) -> None:
    """Fájlt / képet / listát adó GET: ha a kérésben van `Sec-Fetch-Site`, és nem `same-origin` → 403."""
    ertek = (fejlecek or {}).get("sec-fetch-site")
    if ertek is not None and ertek.strip().lower() != "same-origin":
        raise ApiHiba(403, "idegen eredetű kérés")


def _csatolmany_fel(korny: Kornyezet, nev: str, torzs: bytes | None, fejlecek: dict | None) -> tuple:
    if torzs and fejlecek is not None and not torzs_tipus_rendben("kep", fejlecek.get("content-type")):
        raise ApiHiba(415, "a Content-Type image/* vagy application/octet-stream kell legyen")
    if torzs is not None and len(torzs) > MAX_KEP_TORZS:
        raise ApiHiba(413, "túl nagy kép")
    try:
        eredmeny = csatolmany.kep_ment(korny.mappa, nev, bytes(torzs or b""))
    except CsatolmanyHiba as exc:
        raise _csatolmany_hiba(exc) from None
    except OSError as exc:
        sys.stderr.write(f"[redstring] a kép mentése nem sikerült: {type(exc).__name__}: {str(exc)[:200]}\n")
        raise ApiHiba(500, "a kép mentése nem sikerült") from None
    return 201, eredmeny


def _csatolmany_utbol(korny: Kornyezet, nev: str, torzs: bytes | None) -> tuple:
    obj = _torzs_json(torzs)
    ut = obj.get("ut")
    if isinstance(ut, str) and ut.startswith("~"):
        ut = os.path.expanduser(ut)
    try:
        bajtok, fajlnev = csatolmany.kep_utbol(ut)
        eredmeny = csatolmany.kep_ment(korny.mappa, nev, bajtok)
    except CsatolmanyHiba as exc:
        raise _csatolmany_hiba(exc) from None
    except OSError as exc:
        sys.stderr.write(f"[redstring] a kép mentése nem sikerült: {type(exc).__name__}: {str(exc)[:200]}\n")
        raise ApiHiba(500, "a kép mentése nem sikerült") from None
    return 201, dict(eredmeny, nev=fajlnev)


def _csatolmany_le(korny: Kornyezet, nev: str, azon: str, fejlecek: dict | None) -> tuple:
    _same_origin(fejlecek)
    try:
        bajtok, tipus = csatolmany.kep_olvas(korny.mappa, nev, azon)
    except CsatolmanyHiba as exc:
        raise _csatolmany_hiba(exc) from None
    except OSError:
        raise ApiHiba(404, "nincs ilyen kép") from None
    return 200, Nyers(bajtok, tipus, dict(BIZTONSAGI_NYERS,
                                         **{"Cache-Control": "private, max-age=31536000, immutable"}))


def _fajl_parameterek(lekerdezes: str) -> tuple:
    q = parse.parse_qs(lekerdezes, keep_blank_values=True)
    tabla, ut = (q.get("tabla") or [None])[0], (q.get("ut") or [None])[0]
    if tabla is None or ut is None:
        raise ApiHiba(400, "hiányzik a tabla vagy az ut paraméter")
    return tabla, ut


def _megnyit(korny: Kornyezet, lekerdezes: str) -> csatolmany.Megnyitott:
    """A kért út MEGNYITVA és engedélyezve (a hívó zárja): az olvasás a nyitott leírón megy, nem az útvonalon."""
    tabla, ut = _fajl_parameterek(lekerdezes)
    try:
        return csatolmany.ut_megnyit(korny.mappa, tabla, ut)
    except CsatolmanyHiba as exc:
        raise _csatolmany_hiba(exc) from None


def _fajl(korny: Kornyezet, lekerdezes: str, fejlecek: dict | None, nyers: bool) -> tuple:
    _same_origin(fejlecek)
    with _megnyit(korny, lekerdezes) as m:
        try:
            if nyers:
                bajtok, tipus = csatolmany.fajl_nyers(m)
                return 200, Nyers(bajtok, tipus, dict(BIZTONSAGI_NYERS, **{"Cache-Control": "no-store"}))
            return 200, csatolmany.fajl_leiras(m)
        except CsatolmanyHiba as exc:
            raise _csatolmany_hiba(exc) from None
        except OSError:
            raise ApiHiba(404, "nincs ilyen fájl") from None


def _mappa_lista(korny: Kornyezet, lekerdezes: str, fejlecek: dict | None) -> tuple:
    _same_origin(fejlecek)
    with _megnyit(korny, lekerdezes) as m:
        try:
            return 200, csatolmany.mappa_lista(m)
        except CsatolmanyHiba as exc:
            raise _csatolmany_hiba(exc) from None


def _tabla_utvonal(korny: Kornyezet, metodus: str, nev: str, mutvelet: str | None, mentes_id: str | None,
                   csatolmany_azon: str | None, torzs: bytes | None, fejlecek: dict | None) -> tuple:
    if csatolmany_azon is not None:
        _csak(metodus, "GET")
        _nev_kell(nev)
        return _csatolmany_le(korny, nev, csatolmany_azon, fejlecek)
    if mentes_id is not None:
        _csak(metodus, "GET")
        _nev_kell(nev)
        return _mentes_olvas(korny, nev, mentes_id)
    if mutvelet is None:
        _csak(metodus, "GET", "PUT")
        if metodus == "PUT":
            return _tabla_ir(korny, nev, torzs)
        return _tabla_olvas(korny, nev)
    if mutvelet == "verzio":
        _csak(metodus, "GET")
        _nev_kell(nev)
        return _verzio(korny, nev)
    if mutvelet == "mentesek":
        _csak(metodus, "GET")
        _nev_kell(nev)
        return 200, {"mentesek": tarolo.mentesek(korny.mappa, nev)}
    if mutvelet == "kutatas":
        _csak(metodus, "GET", "POST")
        _nev_kell(nev)
        if metodus == "GET":
            _same_origin(fejlecek)           # a lista lekérése a gazdátlan sort újraindíthatja: idegen eredetről nem
        return _kutatas_lista(korny, nev) if metodus == "GET" else _kutatas_felvesz(korny, nev, torzs)
    _csak(metodus, "POST")                       # visszaallit · kartya · export · csatolmany · csatolmany-utbol
    _nev_kell(nev)
    if mutvelet == "visszaallit":
        return _visszaallit(korny, nev, torzs)
    if mutvelet == "kartya":
        return _kartya(korny, nev, torzs)
    if mutvelet == "csatolmany":
        return _csatolmany_fel(korny, nev, torzs, fejlecek)
    if mutvelet == "csatolmany-utbol":
        return _csatolmany_utbol(korny, nev, torzs)
    return _export(korny, nev, torzs)


def _utvonal(korny: Kornyezet, metodus: str, ut: str, lekerdezes: str, torzs: bytes | None,
             fejlecek: dict | None) -> tuple:
    if ut == "/egeszseg":
        _csak(metodus, "GET")
        allapot, ok = korny.elerheto_allapot()
        van = allapot == "van"
        valasz = {"app": "red-string", "verzio": VERZIO, "keresek": int(korny.keresek()),
                  "uid": os.getuid() if hasattr(os, "getuid") else None,     # a szerver felhasználója: a másik fiók appja nem veszi sajátjának
                  "kepessegek": list(KEPESSEGEK) + (["kutatas"] if van else []),
                  "kutatas_allapot": allapot}
        if allapot == "nincs":
            valasz["kutatas_ok"] = ok      # a „nincs” oka (szöveg); „ellenorzes” állapotban még nincs ok
        return 200, valasz
    if ut == "/beallitasok" or ut.startswith("/beallitasok/"):
        return _beallitasok_utvonal(korny, metodus, ut, torzs, fejlecek)
    if ut == "/frissites" or ut.startswith("/frissites/"):
        return _frissites_utvonal(korny, metodus, ut, torzs, fejlecek)
    if ut == "/tablak":
        _csak(metodus, "GET")
        return 200, {"tablak": tarolo.lista(korny.mappa)}
    if ut == "/link":
        _csak(metodus, "GET")
        _same_origin(fejlecek)               # mellékhatásos GET (külső lekérés): idegen eredetről nem
        return _link(korny, lekerdezes)
    if ut == "/felfed":
        _csak(metodus, "POST")
        return _felfed(korny, torzs)
    if ut in ("/fajl", "/fajl/nyers"):
        _csak(metodus, "GET")
        return _fajl(korny, lekerdezes, fejlecek, ut == "/fajl/nyers")
    if ut == "/mappa":
        _csak(metodus, "GET")
        return _mappa_lista(korny, lekerdezes, fejlecek)
    m = _TABLA_UT.fullmatch(ut)
    if not m:
        raise ApiHiba(404, "nincs ilyen cím")
    return _tabla_utvonal(korny, metodus, m.group(1), m.group(2), m.group(3), m.group(4), torzs, fejlecek)


def kezel(korny: Kornyezet, metodus: str, ut: str, lekerdezes: str = "", torzs: bytes | None = None,
          fejlecek: dict | None = None) -> tuple:
    """Egy API-kérés → (állapotkód, válasz). Hibánál `ApiHiba`.

    `ut`: az `/api` UTÁNI rész (pl. `/tabla/fo/verzio`, `/link`, `/egeszseg`); `lekerdezes`: a nyers query-string;
    `torzs`: a kérés törzse bájtokban (None, ha nincs); `fejlecek`: a kérés fejlécei (név → érték; a nevek
    kisbetűsítve is érkezhetnek, a `kezel` maga kisbetűsíti) — ebből csak a `content-type` (a `csatolmany` POST
    415-éhez) és a `sec-fetch-site` (a fájlt / képet / listát adó GET-ek 403-ához) számít; `None` = nincs ilyen
    ellenőrzés (a közvetlen hívók). A válasz JSON-objektum (`dict`), a bináris végpontoknál (`GET
    csatolmany/<azon>`, `GET /fajl/nyers`) `Nyers`. A váratlan kivétel 500 „belső hiba”, a részlet a stderr-re megy."""
    if fejlecek is not None:
        fejlecek = {str(k).lower(): str(v) for k, v in dict(fejlecek).items()}
    try:
        return _utvonal(korny, metodus, ut, lekerdezes, torzs, fejlecek)
    except ApiHiba:
        raise
    except Exception as exc:  # noqa: BLE001 — a kezelő kivétele 500, a részlet a stderr-re megy
        sys.stderr.write(f"[redstring] kezelő-hiba: {type(exc).__name__}: {str(exc)[:300]}\n")
        sys.stderr.flush()
        raise ApiHiba(500, "belső hiba") from None
