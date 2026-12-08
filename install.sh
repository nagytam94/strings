#!/bin/bash
# install.sh — a Strings megépítése és telepítése erről a klónról (macOS).
#
#   ./install.sh              ~/Applications/Strings.app
#   ./install.sh --rendszer   /Applications/Strings.app
#   ./install.sh --parancs    + a `redstring` parancs: ~/.local/bin/redstring
#   ./install.sh --szaraz     csak kiírja, mit tenne
#   STRINGS_PYTHON=<út> ./install.sh   az építéshez ezt a Pythont használja (pl. /usr/bin/python3 — „Homebrew nélkül” méréshez)
#
# Kell hozzá: macOS 13.3+, Command Line Tools (swiftc), Python 3.9+.
# Az adatmappához (~/RedString) nem nyúl. Kilépés: 0 rendben · 1 hiba · 2 használati hiba.
set -euo pipefail

AZONOSITO="app.stringsboard.Strings"
APP_NEV="Strings.app"
SZARAZ=0; RENDSZER=0; PARANCS=0
for a in "$@"; do
  case "$a" in
    --szaraz) SZARAZ=1 ;;
    --rendszer) RENDSZER=1 ;;
    --parancs) PARANCS=1 ;;
    -h|--help) sed -n '2,11p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "használat: $0 [--rendszer] [--parancs] [--szaraz]" >&2; exit 2 ;;
  esac
done

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
if [ "$RENDSZER" = 1 ]; then CEL_MAPPA="/Applications"; else CEL_MAPPA="$HOME/Applications"; fi
CEL_APP="$CEL_MAPPA/$APP_NEV"
CEL_PARANCS="$HOME/.local/bin/redstring"
PARANCS_REL="Strings.app/Contents/Resources/app/bin/redstring"
# a parancs-link CSAK akkor „a miénk”, ha PONTOSAN a Strings valamelyik saját telepítésére mutat (~/Applications vagy /Applications)
sajat_link() { [ -L "$1" ] && case "$(readlink "$1")" in "$HOME/Applications/$PARANCS_REL"|"/Applications/$PARANCS_REL") true ;; *) false ;; esac; }

# fut-e a példány? (a ps kimenetét előbb elmentjük: pipefail + grep -q együtt SIGPIPE-ra hamisat adna)
fut_e() { local lista; lista="$(ps -axo comm= 2>/dev/null || true)"; /usr/bin/grep -Fqx "$1/Contents/MacOS/Strings" <<< "$lista"; }
mond() { printf 'install: %s\n' "$*"; }
hiba() { printf 'install: HIBA — %s\n' "$*" >&2; exit 1; }

# 1. előfeltételek
[ "$(uname -s)" = Darwin ] || hiba "ez az app csak macOS-en fut"
VER="$(sw_vers -productVersion 2>/dev/null || echo 0)"
IFS=. read -r V1 V2 _ <<< "$VER"
V1="${V1:-0}"; V2="${V2:-0}"
{ [ "$V1" -gt 13 ] 2>/dev/null || { [ "$V1" -eq 13 ] && [ "$V2" -ge 3 ]; }; } 2>/dev/null || hiba "macOS 13.3 vagy újabb kell (ez: $VER)"
xcrun --find swiftc >/dev/null 2>&1 || hiba "nincs swiftc — telepítsd a Command Line Tools-t: xcode-select --install"

py_jo() { [ -x "$1" ] && "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; }
PY=""
if [ -n "${STRINGS_PYTHON:-}" ]; then
  py_jo "$STRINGS_PYTHON" || hiba "a STRINGS_PYTHON ($STRINGS_PYTHON) nem futtatható, vagy nem Python 3.9+"
  PY="$STRINGS_PYTHON"
fi
for p in /opt/homebrew/bin/python3 /usr/local/bin/python3; do
  [ -z "$PY" ] || break
  if py_jo "$p"; then PY="$p"; fi
done
# a /usr/bin/python3 friss Macen csonk, ami telepítő-ablakot dob: csak ha a Command Line Tools megvan
if [ -z "$PY" ] && xcode-select -p >/dev/null 2>&1 && py_jo /usr/bin/python3; then PY=/usr/bin/python3; fi
[ -n "$PY" ] || hiba "Python 3.9 vagy újabb kell (Homebrew: brew install python, vagy xcode-select --install)"
mond "Python: $PY · cél: $CEL_APP"

[ -x "$REPO/app/epit.sh" ] || hiba "nincs app/epit.sh — a klón sérült?"

# 2. idegen bundle védelme + futó példány
azonosito_olvas() { /usr/libexec/PlistBuddy -c "Print :CFBundleIdentifier" "$1/Contents/Info.plist" 2>/dev/null || true; }
if [ -e "$CEL_APP" ]; then
  REGI="$(azonosito_olvas "$CEL_APP")"
  [ "$REGI" = "$AZONOSITO" ] || hiba "a célhelyen már van egy másik app ($CEL_APP, azonosító: '${REGI:-ismeretlen}') — nem írom felül; töröld vagy nevezd át, ha ez tényleg a tiéd"
  if fut_e "$CEL_APP"; then
    hiba "a Strings fut — lépj ki belőle (⌘Q), aztán futtasd újra"
  fi
fi
if [ "$PARANCS" = 1 ] && { [ -e "$CEL_PARANCS" ] || [ -L "$CEL_PARANCS" ]; }; then
  if sajat_link "$CEL_PARANCS"; then :
  else hiba "már van egy $CEL_PARANCS, ami nem a Strings saját linkje (${CEL_PARANCS} → $(readlink "$CEL_PARANCS" 2>/dev/null || echo 'nem link')) — nem írom felül; töröld vagy nevezd át, ha ez tényleg a tiéd"; fi
fi

if [ "$SZARAZ" = 1 ]; then
  mond "(száraz) $REPO/app/epit.sh --onallo --universal --port-felhasznalonkent --ki <ideiglenes>"
  mond "(száraz) → $CEL_APP"
  [ "$PARANCS" = 1 ] && mond "(száraz) link: $CEL_PARANCS → $CEL_APP/Contents/Resources/app/bin/redstring"
  mond "(száraz) az adat: ${REDSTRING_MAPPA:-$HOME/RedString} — nem érintem"
  exit 0
fi

# 3. építés ideiglenes mappába, majd csere a helyén
TMP="$(mktemp -d "${TMPDIR:-/tmp}/redstrings-install.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT
mond "építés (ez eltarthat egy-két percig)…"
# mindig universal (arm64 + x86_64): a swiftc mindkét célra fordít, így Intel Macen is fut, Apple Silicon-on is
PATH="$(dirname "$PY"):$PATH" "$REPO/app/epit.sh" --onallo --universal --port-felhasznalonkent --ki "$TMP" || hiba "az építés hibára futott (lásd fent)"
[ -d "$TMP/$APP_NEV" ] || hiba "az építés nem hagyott bundle-t"
mkdir -p "$CEL_MAPPA" 2>/dev/null || hiba "nem hozható létre: $CEL_MAPPA"
[ -w "$CEL_MAPPA" ] || hiba "nem írható: $CEL_MAPPA (rendszer-telepítéshez: sudo ./install.sh --rendszer)"
# az új példány a célmappa mellé (azonos kötet), ott ellenőrizzük; a régi csak a végső ellenőrzés UTÁN törlődik, hibánál visszakerül
MELLETT="$CEL_MAPPA/.Strings.uj.$$"; REGI_MELLETT="$CEL_MAPPA/.Strings.regi.$$"
rm -rf "$MELLETT" "$REGI_MELLETT"
ditto "$TMP/$APP_NEV" "$MELLETT" || { rm -rf "$MELLETT"; hiba "a bundle nem másolható a célmappába: $CEL_MAPPA"; }
VOLT_REGI=0
if [ -e "$CEL_APP" ]; then
  VOLT_REGI=1
  mv "$CEL_APP" "$REGI_MELLETT" || { rm -rf "$MELLETT"; hiba "a régi példány nem helyezhető át: $CEL_APP"; }
fi
if ! mv "$MELLETT" "$CEL_APP"; then
  [ "$VOLT_REGI" = 0 ] || mv "$REGI_MELLETT" "$CEL_APP" 2>/dev/null || true
  rm -rf "$MELLETT"
  hiba "a bundle nem került a helyére: $CEL_APP$([ "$VOLT_REGI" = 1 ] && echo ' — a régi visszakerült')"
fi
if [ "$(azonosito_olvas "$CEL_APP")" != "$AZONOSITO" ] || ! codesign --verify --deep --strict "$CEL_APP" 2>/dev/null; then
  rm -rf "$CEL_APP"
  [ "$VOLT_REGI" = 0 ] || mv "$REGI_MELLETT" "$CEL_APP" 2>/dev/null || true
  hiba "a telepített példány ellenőrzése elbukott (azonosító / aláírás)$([ "$VOLT_REGI" = 1 ] && echo ' — a régi visszakerült')"
fi
[ "$VOLT_REGI" = 0 ] || rm -rf "$REGI_MELLETT"
mond "telepítve: $CEL_APP"
# a telepítés helye (az eltávolító innen olvassa); hiba nem végzetes
case "$CEL_APP" in
  *'"'*|*'\\'*) mond "figyelmeztetés: a telepítés helye nem jegyezhető fel" ;;
  *) LEJEGYZES="$HOME/Library/Application Support/Strings"
     { mkdir -p "$LEJEGYZES" && printf '{"app": "%s"}\n' "$CEL_APP" > "$LEJEGYZES/telepites.json.$$" && mv -f "$LEJEGYZES/telepites.json.$$" "$LEJEGYZES/telepites.json"; } 2>/dev/null ||
       { rm -f "$LEJEGYZES/telepites.json.$$" 2>/dev/null; mond "figyelmeztetés: a telepítés helye nem jegyezhető fel"; } ;;
esac

if [ "$PARANCS" = 1 ]; then
  mkdir -p "$(dirname "$CEL_PARANCS")"
  ln -sfn "$CEL_APP/Contents/Resources/app/bin/redstring" "$CEL_PARANCS"
  mond "parancs: $CEL_PARANCS"
  case ":$PATH:" in *":$(dirname "$CEL_PARANCS"):"*) ;; *) mond "figyelem: $(dirname "$CEL_PARANCS") nincs a PATH-on — add hozzá a shell-profilodhoz" ;; esac
fi
mond "az adat itt él: ${REDSTRING_MAPPA:-$HOME/RedString} (nem írtam, nem törlöm)"
mond "kész — indítsd: open \"$CEL_APP\""
