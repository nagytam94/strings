#!/bin/bash
# letolt.sh — a beépített Python (python-build-standalone) harmadik fél licencszövegeinek rögzítése. EGYSZER futtatjuk (kiadói
# lépés, hálózat kell), az eredményt (a LICENSE.*.txt fájlokat, a MANIFEST.sha256-ot és a THIRD-PARTY-NOTICES.txt-t) commitoljuk;
# az app/epit.sh a bundle-be a rögzített tartalmat másolja, és a MANIFEST.sha256 nélkül nem épít (fail-closed).
#
#   app/licencek/letolt.sh            letölti a rögzített címke repó-gyökerének LICENSE.*.txt fájljait ide
# Forrás: https://github.com/astral-sh/python-build-standalone , a build-release.sh PBS_CIMKE-jével azonos címke (alább).
# A felülírások (RS_LIC_LISTA_URL, RS_LIC_RAW_ALAP) csak a próbához valók (file:// vagy helyi cím).
# Kilépés: 0 rendben · 1 hiba (az ok kiírva).
set -euo pipefail

CIMKE="20261201"
LISTA_URL="${RS_LIC_LISTA_URL:-https://api.github.com/repos/astral-sh/python-build-standalone/contents/?ref=$CIMKE}"
RAW_ALAP="${RS_LIC_RAW_ALAP:-https://raw.githubusercontent.com/astral-sh/python-build-standalone/$CIMKE}"
MAPPA="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
hiba() { printf 'licencek: HIBA — %s\n' "$*" >&2; exit 1; }
command -v curl >/dev/null && command -v shasum >/dev/null && command -v python3 >/dev/null || hiba "curl, shasum és python3 kell"

TMP="$(mktemp -d "${TMPDIR:-/tmp}/rs-lic.XXXXXX")"; trap 'rm -rf "$TMP"' EXIT
curl -fsSL --max-time 60 -o "$TMP/lista.json" "$LISTA_URL" || hiba "a fájllista nem tölthető le: $LISTA_URL"
python3 -I - "$TMP/lista.json" > "$TMP/nevek" <<'PY' || hiba "a fájllista nem értelmezhető"
import json, re, sys
for e in json.load(open(sys.argv[1])):
    if e.get("type") == "file" and re.fullmatch(r"LICENSE\.[A-Za-z0-9._+-]+\.txt", e.get("name", "")):
        print(e["name"])
PY
sort -o "$TMP/nevek" "$TMP/nevek"
N="$(wc -l < "$TMP/nevek" | tr -d ' ')"
[ "$N" -ge 3 ] || hiba "gyanúsan kevés licencfájl ($N) — a forrás szerkezete változott?"
while read -r nev; do
  curl -fsSL --max-time 60 -o "$TMP/$nev" "$RAW_ALAP/$nev" || hiba "nem tölthető le: $nev"
  [ -s "$TMP/$nev" ] || hiba "üres licencfájl: $nev"
done < "$TMP/nevek"

rm -f "$MAPPA"/LICENSE.*.txt
while read -r nev; do cp "$TMP/$nev" "$MAPPA/$nev"; done < "$TMP/nevek"
( cd "$MAPPA" && shasum -a 256 LICENSE.*.txt > MANIFEST.sha256 )
{
  cat <<'NOTICE'
THIRD-PARTY NOTICES — Strings

A Strings saját licence: MIT (LICENSE). A letölthető csomag beépített Python-futtatókörnyezetet tartalmaz
(python-build-standalone, CPython 3.12), és abban az alábbi harmadik fél komponenseket; mindegyik saját licenc alatt áll,
a licencszövegek a LICENSES/ mappában vannak (a python-build-standalone kiadás LICENSE.*.txt fájljai).
The Strings app is MIT-licensed (LICENSE). The download bundles a Python runtime (python-build-standalone, CPython 3.12)
with the third-party components below; each is under its own licence, the texts are in the LICENSES/ folder.

Komponensek / components (a csomagban mért verziók / versions measured in the bundle):
  - CPython 3.12 — PSF License (+ lib/python3.12/LICENSE.txt)
  - OpenSSL 3.5.x — Apache-2.0 (statikusan beépítve a _ssl és _hashlib modulokba)
  - Tcl/Tk 9.0 (+ itcl, thread) — Tcl/Tk License (libtcl9.0, libtcl9tk9.0)
  - SQLite 3.54 — public domain
  - libffi — MIT
  - zlib 1.2.12 — zlib License
  - bzip2 — bzip2 License
  - xz / liblzma — public domain / 0BSD
  - mpdecimal 4.0 — BSD-2-Clause
  - expat 2.11 — MIT
  - libedit (readline-kompatibilis) / ncurses — BSD / MIT-X11
  - pip és vendored csomagjai — lásd lib/python3.12/site-packages/pip-*.dist-info/licenses
  - Jost és a többi betű — SIL OFL 1.1 (app/web/betuk/LICENC-OFL.txt)

A pontos licencszöveg-fájlok / the exact licence files:
NOTICE
  sed 's/^/  - /' "$TMP/nevek"
  echo
  echo "Forrás / source: https://github.com/astral-sh/python-build-standalone (tag $CIMKE). sha256: MANIFEST.sha256 (a repóban)."
} > "$MAPPA/THIRD-PARTY-NOTICES.txt"
printf 'licencek: %s licencfájl rögzítve (%s) — commitold: LICENSE.*.txt, MANIFEST.sha256, THIRD-PARTY-NOTICES.txt\n' "$N" "$MAPPA"
