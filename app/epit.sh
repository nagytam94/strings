#!/bin/bash
# Strings — az app megépítése: fordít, ikont gyárt, bundle-t rak össze, ad-hoc aláír.
# Használat: app/epit.sh [--repo <út>] [--ki <mappa>] [--azonosito <id>] [--onallo] [--python <mappa>]… [--universal] [--port-felhasznalonkent]
#   --repo       a szerver repója (beallitas.json-ba kerül; a VERSION is innen jön). Alap: a szkriptből számolt repó-gyökér.
#   --ki         a kimeneti mappa (ide kerül a "Strings.app"). Alap: <repó>/build
#   --azonosito  CFBundleIdentifier. Alap: app.stringsboard.Strings
#   --onallo     a redstring/ web/ bin/ skills/ VERSION a bundle-be kerül (Contents/Resources/app), a repó nélkül is indul
#   --python     kicsomagolt python-build-standalone fa (python/) → Contents/Resources/python-<arch>; többször adható
#   --universal  a bináris arm64 + x86_64
#   --port-felhasznalonkent  a port 8896 + uid % 1000 (futáskor számolva): több fiókos Macen mindenkinek külön szerver
# Nem telepít sehova (sem Asztalra, sem az Applications-be) — azt a megrendelő végzi.
# Kilépési kódok: 0 siker · 64 használat · 70 szoftverhiba (fordítás/aláírás) · 78 beállítási hiba.
set -euo pipefail

SZKRIPT_MAPPA="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$SZKRIPT_MAPPA/.." && pwd)"
KI=""
AZONOSITO="app.stringsboard.Strings"
ONALLO=0
UNIVERSAL=0
PORT_UID=0
PYTHONOK=()

hasznalat() {
  sed -n '2,13p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2
}

while [ $# -gt 0 ]; do
  case "$1" in
    --repo) [ $# -ge 2 ] || { hasznalat; exit 64; }
            REPO="$(cd "$2" 2>/dev/null && pwd)" || { echo "epit: a repó nem létezik: $2" >&2; exit 78; }
            shift 2 ;;
    --ki)   [ $# -ge 2 ] || { hasznalat; exit 64; }
            KI="$2"; shift 2 ;;
    --azonosito) [ $# -ge 2 ] && [ -n "$2" ] || { hasznalat; exit 64; }
            AZONOSITO="$2"; shift 2 ;;
    --onallo) ONALLO=1; shift ;;
    --universal) UNIVERSAL=1; shift ;;
    --port-felhasznalonkent) PORT_UID=1; shift ;;
    --python) [ $# -ge 2 ] || { hasznalat; exit 64; }
            [ -x "$2/bin/python3" ] || { echo "epit: nincs $2/bin/python3 (kicsomagolt python-build-standalone 'python/' fa kell)" >&2; exit 78; }
            PYTHONOK+=("$(cd "$2" && pwd)"); shift 2 ;;
    -h|--help) hasznalat; exit 0 ;;
    *) hasznalat; exit 64 ;;
  esac
done
[ -n "$KI" ] || KI="$REPO/build"

# A swiftc-et az /usr/bin-i shim indítja (az xcrun állítja be az SDK-t); a CLT-beli közvetlen hívás SDK nélkül elhasal.
SWIFTC="${SWIFTC:-/usr/bin/swiftc}"
SDK="$(xcrun --sdk macosx --show-sdk-path)"
[ -x "$SWIFTC" ] && [ -d "$SDK" ] || { echo "epit: nincs swiftc vagy SDK (Command Line Tools?)" >&2; exit 78; }

TMP="$(mktemp -d "${TMPDIR:-/tmp}/redstring-epit.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

# A minimum macOS EGY helyen: ez megy a fordítási célba (-target) ÉS az Info.plist LSMinimumSystemVersion-jébe (Info.plist.minta: @MIN_MACOS@);
# a build-release.sh a kész bundle plistjét a bináris `vtool -show-build` minos-ával veti össze, és eltérésnél megáll.
MIN_MACOS="13.0"

VERZIO="0.0.0.1"
if [ -f "$REPO/VERSION" ]; then
  V="$(tr -d '[:space:]' < "$REPO/VERSION")"
  [ -n "$V" ] && VERZIO="$V"
fi
echo "epit: verzió $VERZIO · repó $REPO · kimenet $KI"

# 1. Az app lefordítása
echo "epit: swiftc (RedString.swift)"
forditas() {   # forditas <arch> <kimenet>
  "$SWIFTC" -O -sdk "$SDK" -target "$1-apple-macos$MIN_MACOS" -framework Cocoa -framework WebKit \
    "$SZKRIPT_MAPPA/RedString.swift" -o "$2" || { echo "epit: a fordítás hibára futott ($1)" >&2; exit 70; }
}
if [ "$UNIVERSAL" = 1 ]; then
  forditas arm64 "$TMP/RedString-arm64"
  forditas x86_64 "$TMP/RedString-x86_64"
  lipo -create "$TMP/RedString-arm64" "$TMP/RedString-x86_64" -output "$TMP/RedString" || { echo "epit: a lipo hibára futott" >&2; exit 70; }
else
  forditas arm64 "$TMP/RedString"
fi

# 2. Az ikon: a kész 1024 px PNG -> iconset -> icns
echo "epit: ikon"
IKON_PNG="$SZKRIPT_MAPPA/ikon/strings-ikon-1024.png"   # forrás: app/ikon/strings-ikon.svg (a Csomó-logó), 1024 px, átlátszó sarkok
[ -f "$IKON_PNG" ] || { echo "epit: hiányzik az ikon: $IKON_PNG" >&2; exit 78; }
cp "$IKON_PNG" "$TMP/ikon-1024.png"
ISET="$TMP/RedString.iconset"
mkdir -p "$ISET"
for par in 16:icon_16x16 32:icon_16x16@2x 32:icon_32x32 64:icon_32x32@2x 128:icon_128x128 256:icon_128x128@2x \
           256:icon_256x256 512:icon_256x256@2x 512:icon_512x512; do
  meret="${par%%:*}"; nev="${par#*:}"
  sips -z "$meret" "$meret" "$TMP/ikon-1024.png" --out "$ISET/$nev.png" >/dev/null
done
cp "$TMP/ikon-1024.png" "$ISET/icon_512x512@2x.png"
iconutil -c icns -o "$TMP/RedString.icns" "$ISET" || { echo "epit: az iconutil hibára futott" >&2; exit 70; }

# 3. A bundle összerakása (ideiglenes helyen; csak a végén kerül a helyére)
APP_TMP="$TMP/Strings.app"
mkdir -p "$APP_TMP/Contents/MacOS" "$APP_TMP/Contents/Resources"
cp "$TMP/RedString" "$APP_TMP/Contents/MacOS/Strings"
chmod 755 "$APP_TMP/Contents/MacOS/Strings"
sed -e "s/@VERZIO@/$VERZIO/g" -e "s|@AZONOSITO@|$AZONOSITO|g" -e "s/@MIN_MACOS@/$MIN_MACOS/g" "$SZKRIPT_MAPPA/Info.plist.minta" > "$APP_TMP/Contents/Info.plist"
plutil -lint "$APP_TMP/Contents/Info.plist" >/dev/null || { echo "epit: az Info.plist hibás" >&2; exit 70; }
cp "$TMP/RedString.icns" "$APP_TMP/Contents/Resources/RedString.icns"
RES="$APP_TMP/Contents/Resources"
BEALL_REPO="$REPO"
if [ "$ONALLO" = 1 ]; then
  echo "epit: önálló bundle (redstring/ web/ bin/ skills/ VERSION → Resources/app)"
  mkdir -p "$RES/app"
  for x in redstring web bin; do
    [ -d "$REPO/$x" ] || { echo "epit: hiányzik: $REPO/$x" >&2; exit 78; }
    ditto "$REPO/$x" "$RES/app/$x"
  done
  [ -f "$REPO/VERSION" ] && cp "$REPO/VERSION" "$RES/app/VERSION"
  # a Claude-skill is a bundle-be kerül (a `redstring parancs-telepites` másolja ki a ~/.claude/skills/strings/ alá);
  # a publikus fában a gyökérben, a belső repóban a kiadas/publikus/ alatt van. Az aláírás ELŐTT, hogy a pecsét lefedje.
  SKILL=""
  for s in "$REPO/skills/strings/SKILL.md" "$REPO/kiadas/publikus/skills/strings/SKILL.md"; do
    [ -f "$s" ] && { SKILL="$s"; break; }
  done
  [ -n "$SKILL" ] || { echo "epit: hiányzik a skills/strings/SKILL.md" >&2; exit 78; }
  mkdir -p "$RES/app/skills/strings"
  cp "$SKILL" "$RES/app/skills/strings/SKILL.md"
  find "$RES/app" \( -name __pycache__ -o -name '.DS_Store' \) -prune -exec rm -rf {} +
  BEALL_REPO="@bundle/app"
fi
BEALL_PY=""
for PYD in ${PYTHONOK[@]+"${PYTHONOK[@]}"}; do
  PYARCH="$(lipo -archs "$PYD/bin/python3" 2>/dev/null || true)"
  case "$PYARCH" in
    arm64|x86_64) ;;
    *) echo "epit: a(z) $PYD/bin/python3 architektúrája nem állapítható meg egyértelműen ('$PYARCH')" >&2; exit 78 ;;
  esac
  [ ! -e "$RES/python-$PYARCH" ] || { echo "epit: két --python is $PYARCH architektúrájú" >&2; exit 78; }
  echo "epit: beépített Python ($PYARCH) ← $PYD"
  ditto "$PYD" "$RES/python-$PYARCH"
  BEALL_PY="@bundle/python-@arch/bin/python3"
done
# Licencek (az aláírás ELŐTT, hogy a pecsét lefedje): a Strings MIT LICENSE-e mindig; a beépített Python (python-build-standalone)
# harmadik fél licencei (OpenSSL Apache-2.0, Tcl/Tk, SQLite, libffi, zlib… — lásd app/licencek/README.md) KÖTELEZŐEN, ha Python kerül a
# bundle-be: a rögzített MANIFEST.sha256 minden fájlja egyezzen, és legyen THIRD-PARTY-NOTICES.txt — különben nincs bundle (fail-closed).
LIC=""
for l in "$REPO/LICENSE" "$REPO/kiadas/publikus/LICENSE"; do [ -f "$l" ] && { LIC="$l"; break; }; done
if [ "$ONALLO" = 1 ] || [ ${#PYTHONOK[@]} -gt 0 ]; then
  [ -n "$LIC" ] || { echo "epit: hiányzik a LICENSE (a bundle-be kell)" >&2; exit 78; }
  cp "$LIC" "$RES/LICENSE"
  # az eltávolító is a bundle-ben (a bootstrap-pel telepítőnek nincs klónja): <Strings.app>/Contents/Resources/uninstall.sh
  for u in "$REPO/uninstall.sh" "$REPO/kiadas/publikus/uninstall.sh"; do [ -f "$u" ] && { cp "$u" "$RES/uninstall.sh"; chmod 755 "$RES/uninstall.sh"; break; }; done
  # a frissítő is a bundle-ben: <Strings.app>/Contents/Resources/bootstrap.sh (a Swift-híd `--helyi` móddal futtatja; a build-release ellenőrzi a meglétét)
  for b in "$REPO/bootstrap.sh" "$REPO/kiadas/publikus/bootstrap.sh"; do [ -f "$b" ] && { cp "$b" "$RES/bootstrap.sh"; chmod 755 "$RES/bootstrap.sh"; break; }; done
fi
if [ ${#PYTHONOK[@]} -gt 0 ]; then
  LICDIR="$SZKRIPT_MAPPA/licencek"
  [ -f "$LICDIR/MANIFEST.sha256" ] && [ -f "$LICDIR/THIRD-PARTY-NOTICES.txt" ] ||
    { echo "epit: hiányzik az app/licencek/MANIFEST.sha256 vagy a THIRD-PARTY-NOTICES.txt — futtasd az app/licencek/letolt.sh-t (lásd README.md)" >&2; exit 78; }
  ( cd "$LICDIR" && shasum -a 256 -c MANIFEST.sha256 >/dev/null 2>&1 ) ||
    { echo "epit: az app/licencek tartalma nem egyezik a MANIFEST.sha256-tal" >&2; exit 78; }
  [ "$(wc -l < "$LICDIR/MANIFEST.sha256" | tr -d ' ')" -ge 3 ] ||
    { echo "epit: az app/licencek/MANIFEST.sha256 gyanúsan rövid" >&2; exit 78; }
  mkdir -p "$RES/LICENSES"
  while read -r _ f; do cp "$LICDIR/${f#\*}" "$RES/LICENSES/"; done < "$LICDIR/MANIFEST.sha256"
  cp "$LICDIR/THIRD-PARTY-NOTICES.txt" "$RES/THIRD-PARTY-NOTICES.txt"
fi
BEALL_PY="$BEALL_PY" BEALL_PORT_UID="$PORT_UID" python3 - "$BEALL_REPO" > "$RES/beallitas.json" <<'PY'
import json, os, sys
lista = ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"]
if os.environ.get("BEALL_PY"):
    lista.insert(0, os.environ["BEALL_PY"])
print(json.dumps({
    "repo": sys.argv[1],
    "port": 8896,
    "port_felhasznalonkent": os.environ.get("BEALL_PORT_UID") == "1",
    "python": lista,
    "szerver": ["-m", "redstring.szerver"],
}, ensure_ascii=False, indent=1))
PY

# 4. Ad-hoc aláírás + ellenőrzés
CS=()
if [ "$ONALLO" = 1 ] || [ ${#PYTHONOK[@]} -gt 0 ]; then CS=(--deep); fi
codesign --force ${CS[@]+"${CS[@]}"} --sign - "$APP_TMP" 2>"$TMP/codesign.err" || { cat "$TMP/codesign.err" >&2; echo "epit: az aláírás hibára futott" >&2; exit 70; }
codesign --verify ${CS[@]+"${CS[@]}"} --strict "$APP_TMP" || { echo "epit: az aláírás ellenőrzése hibára futott" >&2; exit 70; }

# 5. A helyére (a régi buildet csak most cseréljük)
mkdir -p "$KI"
rm -rf "$KI/Strings.app"
mv "$APP_TMP" "$KI/Strings.app"
codesign --verify ${CS[@]+"${CS[@]}"} --strict "$KI/Strings.app" || { echo "epit: a végleges bundle aláírása nem érvényes" >&2; exit 70; }

echo "epit: kész: $KI/Strings.app"
