#!/usr/bin/env python3
"""Szivárgás-ellenőrző (általános rész): gép-útvonal, e-mail és titok-minták keresése egy fában — FAIL-CLOSED.

Használat:
  szivargas_ellenor.py <fa>      a fa minden bejegyzése; kilépés: 0 tiszta · 1 lelet (fájl:sor:minta) · 2 használati hiba

Amit nem tud szövegként olvasni, azt BÁJTKÉNT vizsgálja (ASCII + UTF-16LE/BE a nyers bájtokban, PNG zTXt/iTXt, zip/gzip/
bz2/xz tartalom); a szimlink maga lelet; ami végképp nem vizsgálható (olvashatatlan, túl nagy, ismeretlen tömörített
konténer, nem szabályos fájl), az is lelet — sosem „tiszta”. A minták kis-nagybetű-érzéketlenek (ahol név-jellegűek),
NFC/NFD-normalizáltak és ékezet nélkül is fognak; az e-mail URL-ben is.
A kiadó (belső) szivargas_gat.py ezt a modult bővíti a belső név-mintákkal; a publikus repó (scripts/build-release.sh)
csak ezt az általános részt hordozza, belső név nélkül. Csak stdlib, Python >= 3.9.
"""
import bz2
import gzip
import io
import lzma
import os
import re
import stat
import struct
import sys
import base64
import binascii
import hashlib
import unicodedata
import zipfile
import zlib

# (név, regex, jelzők)
MINTAK = [
    ("gep-utvonal", r"/Users/(?!(?:valaki|x)(?![A-Za-z0-9_.-]))[A-Za-z0-9._-]+", 0),
    ("email", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}", 0),
    ("titok-anthropic", r"sk-" + r"ant-", 0),
    ("titok-github", r"ghp" + r"_", 0),
    ("titok-slack", r"xox[bp]" + r"-", 0),
    ("titok-aws", r"\bAK" + r"IA[0-9A-Z]{8,}", 0),
    ("titok-kulcs", r"-----" + r"BEGIN", 0),
]
_FORD = [(n, re.compile(r, f)) for n, r, f in MINTAK]


def bovit(extra):
    """További (név, regex, jelzők) minták felvétele (a belső kiadó-gát hívja)."""
    for n, r, f in extra:
        _FORD.append((n, re.compile(r, f)))


def _email_engedett(szoveg):
    """Az e-mail-minta kivételei: @example.*, noreply, és a `kep@2x.png` jellegű fájlnevek."""
    kisbetu = szoveg.lower()
    if "@example." in kisbetu or "noreply" in kisbetu:
        return True
    domain = szoveg.split("@", 1)[1]
    return bool(re.match(r"\d+x\.", domain))


def _url_hitelesito(elotte, talalat):
    """Az URL HITELESÍTŐ-része (`://user@host`, `://user:jelszo@host` — közvetlenül a séma után) nem e-mail (URL-hamisítás-
    tesztek, `ssh://git@host`). Minden más helyen — út, query (`https://x/?email=valaki@example.org`), töredék — igen."""
    return elotte.endswith("://") or bool(re.search(r"://[^\s/?#@\"':]+:$", elotte))


def _szoveg_leletek(szoveg):
    """Egy szöveg leletei: [(sor-index 0-tól, minta-név, találat)]."""
    ki = []
    for nev, rx in _FORD:
        for m in rx.finditer(szoveg):
            if nev == "email":
                if _email_engedett(m.group(0)):
                    continue
                sor_eleje = szoveg.rfind("\n", 0, m.start()) + 1
                if _url_hitelesito(szoveg[sor_eleje:m.start()], m.group(0)):
                    continue
            ki.append((szoveg.count("\n", 0, m.start()), nev, m.group(0)))
    return ki


def _valtozatok(szoveg):
    """A szöveg és normalizált változatai: NFC, NFD, ékezet nélküli (egy ékezetes név NFD-ben vagy ékezet nélkül is lelet)."""
    nfc = unicodedata.normalize("NFC", szoveg)
    nfd = unicodedata.normalize("NFD", szoveg)
    nyers = "".join(c for c in nfd if not unicodedata.combining(c))
    ki = [szoveg]
    for v in (nfc, nfd, nyers):
        if v != szoveg and v not in ki:
            ki.append(v)
    return ki


def _kulcs(talalat):
    nyers = "".join(c for c in unicodedata.normalize("NFD", talalat) if not unicodedata.combining(c))
    return nyers.lower()


def sor_leletek(sor):
    """Egy sor leletei: [(minta-név, találat)] (kis-nagybetű-, NFC/NFD- és ékezet-független)."""
    lattak, ki = set(), []
    for v in _valtozatok(sor):
        for _i, nev, t in _szoveg_leletek(v):
            if (nev, _kulcs(t)) not in lattak:
                lattak.add((nev, _kulcs(t)))
                ki.append((nev, t))
    return ki


_B64 = re.compile(r"[A-Za-z0-9+/]{12,}={0,2}")

MAX_FAJL = 64 * 1024 * 1024      # ennél nagyobbat nem vizsgálunk végig -> lelet (nem „tiszta”)
MAX_KICSOMAGOLT = 128 * 1024 * 1024
MAX_MELYSEG = 4

_TOMORITETLEN_NEM_VIZSGALHATO = (
    (b"7z\xbc\xaf\x27\x1c", "7z-archívum"), (b"Rar!\x1a\x07", "rar-archívum"),
    (b"\x28\xb5\x2f\xfd", "zstd-tömörítés"), (b"%PDF", "pdf (tömörített folyamok)"),
)


def _dekodolasok(adat):
    """A bájtok minden értelmes szöveges olvasata: [(jelző, szöveg)]. Az első az UTF-8 (ebből jön a sorszám)."""
    ki = [("utf8", adat.decode("utf-8", "replace")), ("latin1", adat.decode("latin-1"))]
    # base64-be ágyazott szöveg (pl. data-URI, beágyazott konfig): minden >= 12 jeles base64-darab dekódolva is vizsgálandó
    b64 = []
    for m in _B64.finditer(ki[1][1]):
        tok = m.group(0)
        try:
            b64.append(base64.b64decode(tok + "=" * (-len(tok) % 4), validate=False).decode("latin-1"))
        except (binascii.Error, ValueError):
            continue
    if b64:
        ki.append(("base64", "\n".join(b64)))
    # UTF-16 mindkét bájtsorrenddel és mindkét igazítással: a bináris fájlba ágyazott szöveg tetszőleges címen lehet
    for kod in ("utf-16-le", "utf-16-be"):
        for eltol in (0, 1):
            ki.append((kod + str(eltol), adat[eltol:len(adat) - ((len(adat) - eltol) % 2)].decode(kod, "replace")))
    return ki


def bajt_leletek(adat, melyseg=0):
    """Nyers bájtok vizsgálata: [(sor, minta, találat)] — a sor csak UTF-8 szövegnél értelmes (1-től), különben 0.
    Fail-closed: ami nem vizsgálható, az `nem-vizsgalhato` lelet."""
    lattak, nevek, ki = set(), set(), []
    szoveges = b"\0" not in adat[:8192]
    for jelzo, szoveg in _dekodolasok(adat):
        for v in _valtozatok(szoveg):
            for sor, nev, t in _szoveg_leletek(v):
                sor = sor + 1 if (jelzo == "utf8" and v is szoveg and szoveges) else 0
                if (sor > 0 and (nev, _kulcs(t), sor) in lattak) or (sor == 0 and (nev, _kulcs(t)) in nevek):
                    continue
                lattak.add((nev, _kulcs(t), sor))
                nevek.add((nev, _kulcs(t)))
                ki.append((sor, nev, t))
    ki += [x for x in _tartalom_vizsgal(adat, melyseg) if (x[1], _kulcs(x[2])) not in nevek]
    return ki


def _tartalom_vizsgal(adat, melyseg):
    """A konténerek belseje: PNG zTXt/iTXt, zip, gzip, bz2, xz. Ismeretlen tömörített konténer → lelet."""
    ki = []
    if melyseg >= MAX_MELYSEG:
        return [(0, "nem-vizsgalhato", "túl mély beágyazás")]
    for magic, nev in _TOMORITETLEN_NEM_VIZSGALHATO:
        if adat.startswith(magic):
            ki.append((0, "nem-vizsgalhato", nev))
    try:
        if adat.startswith(b"\x89PNG\r\n\x1a\n"):
            for resz in _png_tomoritett(adat):
                ki += bajt_leletek(resz, melyseg + 1)
        elif adat.startswith(b"PK\x03\x04") or adat.startswith(b"PK\x05\x06"):
            with zipfile.ZipFile(io.BytesIO(adat)) as zf:
                osszes = 0
                for info in zf.infolist():
                    ki += [(0, nev + "(zip-név)", t) for nev, t in sor_leletek(info.filename)]
                    if info.is_dir():
                        continue
                    osszes += info.file_size
                    if osszes > MAX_KICSOMAGOLT:
                        raise ValueError("túl nagy kicsomagolt méret")
                    ki += bajt_leletek(zf.read(info), melyseg + 1)
        elif adat.startswith(b"\x1f\x8b"):
            ki += bajt_leletek(_korlatos(gzip.decompress(adat)), melyseg + 1)
        elif adat.startswith(b"BZh"):
            ki += bajt_leletek(_korlatos(bz2.decompress(adat)), melyseg + 1)
        elif adat.startswith(b"\xfd7zXZ\x00"):
            ki += bajt_leletek(_korlatos(lzma.decompress(adat)), melyseg + 1)
    except (ValueError, OSError, EOFError, zlib.error, lzma.LZMAError, zipfile.BadZipFile, RuntimeError,
            NotImplementedError, struct.error) as e:
        ki.append((0, "nem-vizsgalhato", "a tartalom nem bontható ki: %s" % type(e).__name__))
    return ki


def _korlatos(adat):
    if len(adat) > MAX_KICSOMAGOLT:
        raise ValueError("túl nagy kicsomagolt méret")
    return adat


def _png_tomoritett(adat):
    """A PNG tömörített szöveges chunkjainak (zTXt, iTXt) kibontott tartalma; hibás szerkezet → ValueError."""
    ki, i = [], 8
    while i < len(adat):
        if i + 8 > len(adat):
            raise ValueError("csonka PNG-chunk")
        hossz, tipus = struct.unpack(">I4s", adat[i:i + 8])
        test = adat[i + 8:i + 8 + hossz]
        if len(test) != hossz:
            raise ValueError("csonka PNG-chunk")
        if tipus == b"zTXt":
            kulcs, _, maradek = test.partition(b"\0")
            ki.append(_korlatos(zlib.decompress(maradek[1:])))
        elif tipus == b"iTXt":
            kulcs, _, maradek = test.partition(b"\0")
            if maradek[:1] == b"\x01":
                _nyelv, _, maradek = maradek[2:].partition(b"\0")
                _forditott, _, maradek = maradek.partition(b"\0")
                ki.append(_korlatos(zlib.decompress(maradek)))
        i += 12 + hossz
        if tipus == b"IEND":
            break
    return ki


# ---------------------------------------------------------------- harmadik fél licencszövegei (szűk, hash-hez kötött kivétel)
# A letöltött, szó szerinti és módosíthatatlan licencszövegek (`app/licencek/LICENSE.*.txt`, a bundle-ben `Resources/LICENSES/`)
# szerzői e-mail-címeket tartalmaznak. KIVÉTEL CSAK ÍGY: az útvonal ilyen alakú ÉS a fájl sha256-ja a `MANIFEST.sha256`-ban a fájl
# nevénél szerepel; és csak az `email` kategóriára — minden más minta (név, út, titok, belső név) ott is él. Módosított tartalom
# (sha-eltérés) vagy más útvonal → teljes vizsgálat. A kivétel tartalom-hashhez kötött, nem mintához.
_LICENC_UT = re.compile(r"(?:^|/)(?:app/licencek|Resources/LICENSES)/(LICENSE\.[^/]+\.txt)$")
_SHA_SOR = re.compile(r"^([0-9a-f]{64}) [ *](LICENSE\.[^/\s]+\.txt)$")
_BIZTOS_MANIFEST = None            # a belső gát ide állítja a SAJÁT (nem a vizsgált fában lévő) manifest útját


def manifest_betolt(ut):
    """A `MANIFEST.sha256` -> {fájlnév: sha256}; ami nem értelmezhető vagy nincs, az üres (kivétel nélkül)."""
    ki = {}
    try:
        with open(ut, "r", encoding="utf-8") as fh:
            for sor in fh.read().splitlines():
                m = _SHA_SOR.match(sor.strip())
                if m:
                    ki[m.group(2)] = m.group(1)
    except (OSError, UnicodeDecodeError):
        return {}
    return ki


def biztos_manifest(ut):
    """Megbízható manifest kijelölése (a vizsgált fától független); ha be van állítva, a fában lévőt nem veszi figyelembe."""
    global _BIZTOS_MANIFEST
    _BIZTOS_MANIFEST = ut if ut and os.path.isfile(ut) else None


def licenc_kivetel(rel, adat, gyoker=None):
    """Igaz, ha `rel` (a gyökértől vett út) egy manifestben rögzített, változatlan licencszöveg."""
    m = _LICENC_UT.search(rel.replace(os.sep, "/"))
    if not m:
        return False
    if _BIZTOS_MANIFEST:
        manifest = manifest_betolt(_BIZTOS_MANIFEST)
    elif gyoker:
        manifest = manifest_betolt(os.path.join(gyoker, "app", "licencek", "MANIFEST.sha256"))
    else:
        return False
    return manifest.get(m.group(1)) == hashlib.sha256(adat).hexdigest()


def fajl_leletek(rel, adat, gyoker=None):
    """Egy fájl bájt-leletei; a manifestes licencszövegnél az `email` kategória kivétel, minden más marad."""
    leletek = bajt_leletek(adat)
    if licenc_kivetel(rel, adat, gyoker):
        leletek = [x for x in leletek if x[1] != "email"]
    return leletek


def fa_vizsgal(gyoker):
    """A fa MINDEN bejegyzése (fájl, mappa, szimlink); a .git mappa kimarad. Leletek: [(fájl, sor, minta, találat)].
    Fail-closed: szimlink, nem szabályos fájl, olvashatatlan, túl nagy → lelet."""
    leletek = []
    for mappa, almappak, fajlok in os.walk(gyoker):
        almappak[:] = sorted(d for d in almappak if d != ".git")
        for kulso in list(almappak):                       # a mappára mutató szimlinket az os.walk nem követi
            if os.path.islink(os.path.join(mappa, kulso)):
                almappak.remove(kulso)
                fajlok = list(fajlok) + [kulso]
        for f in sorted(fajlok):
            ut = os.path.join(mappa, f)
            rel = os.path.relpath(ut, gyoker)
            leletek += _utvonal_leletek(rel)
            if os.path.islink(ut):
                try:
                    cel = os.readlink(ut)
                except OSError:
                    cel = "?"
                leletek.append((rel, 0, "szimlink", "-> " + cel[:70]))
                leletek += [(rel, 0, nev + "(szimlink-cél)", t) for nev, t in sor_leletek(cel)]
                continue
            try:
                mod = os.lstat(ut).st_mode
                if not stat.S_ISREG(mod):
                    leletek.append((rel, 0, "nem-vizsgalhato", "nem szabályos fájl"))
                    continue
                if os.path.getsize(ut) > MAX_FAJL:
                    leletek.append((rel, 0, "nem-vizsgalhato", "túl nagy fájl (> %d MB)" % (MAX_FAJL // 1048576)))
                    continue
                with open(ut, "rb") as fh:
                    adat = fh.read()
            except OSError as e:
                leletek.append((rel, 0, "olvashatatlan", str(e)))
                continue
            for sor, nev, talalat in fajl_leletek(rel, adat, gyoker):
                leletek.append((rel, sor, nev, talalat))
    return leletek


def _utvonal_leletek(rel):
    """A fájl-/mappanév is lehet lelet."""
    return [(rel, 0, nev + "(fájlnév)", t) for nev, t in sor_leletek(rel)]


def main(argv):
    if len(argv) != 1 or argv[0].startswith("-") or not os.path.isdir(argv[0]):
        sys.stderr.write(__doc__)
        return 2
    leletek = fa_vizsgal(argv[0])
    for fajl, sor, nev, t in leletek:
        sys.stdout.write("%s:%s:%s: %s\n" % (fajl, sor, nev, t[:80]))
    if leletek:
        sys.stderr.write("szivargas_ellenor: %d lelet\n" % len(leletek))
        return 1
    print("szivargas_ellenor: tiszta (%s)" % argv[0])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
