#!/bin/bash
# build-release.sh — a kész, letölthető app: önálló (beépített Python), universal (arm64 + x86_64), ad-hoc aláírt zip.
#
#   scripts/build-release.sh            dist/Strings-<VERSION>-macos.zip
#   scripts/build-release.sh --szaraz   csak kiírja a tervet (nem tölt, nem épít)
#   scripts/build-release.sh --sha-kiir kiírja a rögzítendő sorokat a kiadás SHA256SUMS-ából (rögzítéshez; nem épít)
#
# Csak TISZTA git-fából épít (a követetlen/módosított fájl nem kerülhet észrevétlenül a letölthető appba), és a zip előtt
# a kész bundle Resources/app tartalmán lefuttatja az általános szivárgás-ellenőrzőt (scripts/szivargas_ellenor.py:
# gép-útvonal, e-mail, titok-minták; fail-closed). A belső névminták ellenőrzése a kiadó (kiad.sh) dolga.
# A beépített Python a python-build-standalone (CPython 3.12, install_only_stripped) két macOS-változata.
# A kiadás-címke, a fájlnevek és a sha256 ALÁBB rögzített; a letöltés után ellenőrizzük (eltérésnél megáll).
# A zip mellé a dist/-be kerül a bootstrap.sh másolata és a SHA256SUMS (a zip + a bootstrap.sh sha256-ja): ezt tölti le az
# egysoros telepítő (curl -fsSL <cím>/bootstrap.sh | bash), és ellenőrzi.
# A dist/-be kerül a RELEASE-NOTES.md is (a Release címe/jegyzete: `gh release create --notes-file dist/RELEASE-NOTES.md`):
# a szivárgás-ellenőrző ezen is lefut (fail-closed), a zip előtt. A kiadás könnyűsúlyú taggel megy (nincs tag-üzenet).
# Kilépés: 0 rendben · 1 hiba (az ok kiírva) · 2 használati hiba.
set -euo pipefail

# ---- rögzített bemenetek (frissítéskor együtt: címke, verzió, két sha256) ------------------------------------------
PBS_CIMKE="20261201"          # pl. 20241206 (a python-build-standalone kiadás-címkéje)
PBS_VERZIO="3.12.16"         # pl. 3.12.8
SHA_ARM64="36a3944fac60849b70a557f7b3ae6bbe71ffd8776a903b836e9517067de83f65"          # a cpython-<verzió>+<címke>-aarch64-apple-darwin-install_only_stripped.tar.gz sha256-ja
SHA_X86_64="67787e702e1deee0e5b718668371b122ae3df669298890c47a5a1b03874b1607"         # a cpython-<verzió>+<címke>-x86_64-apple-darwin-install_only_stripped.tar.gz sha256-ja
PBS_URL_ALAP="https://github.com/astral-sh/python-build-standalone/releases/download"
# --------------------------------------------------------------------------------------------------------------------

SZARAZ=0; SHA_KIIR=0
case "${1:-}" in
  "") ;;
  --szaraz) SZARAZ=1 ;;
  --sha-kiir) SHA_KIIR=1 ;;
  -h|--help) sed -n '2,10p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
  *) echo "használat: $0 [--szaraz|--sha-kiir]" >&2; exit 2 ;;
esac

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
mond() { printf 'build-release: %s\n' "$*"; }
hiba() { printf 'build-release: HIBA — %s\n' "$*" >&2; exit 1; }

# Teszt-mód (tesztek/test_build_release.py): a rögzített bemenetek és az építő felülírhatók — valódi építésnél nem.
EPIT="$REPO/app/epit.sh"
if [ "${RS_BUILD_TESZT:-0}" = 1 ]; then
  PBS_CIMKE="${RS_PBS_CIMKE:-$PBS_CIMKE}"; PBS_VERZIO="${RS_PBS_VERZIO:-$PBS_VERZIO}"
  SHA_ARM64="${RS_PBS_SHA_ARM64:-$SHA_ARM64}"; SHA_X86_64="${RS_PBS_SHA_X86_64:-$SHA_X86_64}"
  PBS_URL_ALAP="${RS_PBS_URL_ALAP:-$PBS_URL_ALAP}"; EPIT="${RS_EPIT:-$EPIT}"
fi

[ -n "$PBS_CIMKE" ] && [ -n "$PBS_VERZIO" ] || hiba "a python-build-standalone címke/verzió még nincs rögzítve a szkript tetején"
FAJL_ARM64="cpython-${PBS_VERZIO}+${PBS_CIMKE}-aarch64-apple-darwin-install_only_stripped.tar.gz"
FAJL_X86_64="cpython-${PBS_VERZIO}+${PBS_CIMKE}-x86_64-apple-darwin-install_only_stripped.tar.gz"
# a '+' az URL-ben %2B
url_a() { printf '%s/%s/%s' "$PBS_URL_ALAP" "$PBS_CIMKE" "${1//+/%2B}"; }

if [ "$SHA_KIIR" = 1 ]; then
  command -v curl >/dev/null || hiba "nincs curl"
  mond "a kiadás SHA256SUMS-ából (rögzítsd a szkript tetejére):"
  SUMS="$(curl -fsSL --max-time 60 "$(url_a SHA256SUMS)")" || hiba "a SHA256SUMS nem tölthető le"
  printf '%s\n' "$SUMS" | /usr/bin/grep -F -e "$FAJL_ARM64" -e "$FAJL_X86_64" || hiba "a két fájl nincs a SHA256SUMS-ban"
  exit 0
fi

[ -n "$SHA_ARM64" ] && [ -n "$SHA_X86_64" ] || hiba "a sha256-ok még nincsenek rögzítve (scripts/build-release.sh --sha-kiir)"
[ -f "$REPO/VERSION" ] || hiba "nincs VERSION"
VERZIO="$(tr -d '[:space:]' < "$REPO/VERSION")"
[ -n "$VERZIO" ] || hiba "üres VERSION"
[ -x "$EPIT" ] || hiba "nincs app/epit.sh"
DIST="$REPO/dist"; CACHE="$DIST/cache"; MUNKA="$DIST/munka"
ZIP="$DIST/Strings-$VERZIO-macos.zip"
ELLENOR="$REPO/scripts/szivargas_ellenor.py"
BOOTSTRAP="$REPO/bootstrap.sh"
[ -f "$ELLENOR" ] || hiba "nincs scripts/szivargas_ellenor.py"
[ -f "$BOOTSTRAP" ] || hiba "nincs bootstrap.sh"

# csak tiszta git-fából: a követett fájlok módosítatlanok, nincs követetlen fájl, és a bundle-be másolt mappákban
# nincs .gitignore-ral elrejtett fájl sem (a __pycache__ / .DS_Store-t az építő úgyis törli)
command -v git >/dev/null || hiba "nincs git"
git -C "$REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1 || hiba "nem git-fa — a kiadás csak tiszta git-klónból épül"
PISZKOS="$(git -C "$REPO" status --porcelain --untracked-files=all -- . ':(exclude)dist' 2>/dev/null | /usr/bin/grep -v -e '__pycache__' -e '\.DS_Store' || true)"
[ -z "$PISZKOS" ] || hiba "a git-fa nem tiszta — commitolj vagy takaríts, aztán újra: $(printf '%s' "$PISZKOS" | head -3 | tr '\n' ' ')"
IGNORALT="$(git -C "$REPO" status --porcelain --ignored -- redstring web bin app VERSION 2>/dev/null | /usr/bin/grep '^!!' | /usr/bin/grep -v -e '__pycache__' -e '\.DS_Store' -e '\.pyc$' || true)"
[ -z "$IGNORALT" ] || hiba "a bundle-be másolt mappákban .gitignore-ral elrejtett fájl van — töröld, vagy építs friss klónból: $(printf '%s' "$IGNORALT" | head -3 | tr '\n' ' ')"

if [ "$SZARAZ" = 1 ]; then
  mond "(száraz) verzió $VERZIO"
  mond "(száraz) letöltés: $(url_a "$FAJL_ARM64")  sha256 $SHA_ARM64"
  mond "(száraz) letöltés: $(url_a "$FAJL_X86_64")  sha256 $SHA_X86_64"
  mond "(száraz) $EPIT --onallo --universal --port-felhasznalonkent --python <arm64> --python <x86_64> --ki $MUNKA/app"
  mond "(száraz) feltétel: tiszta git-fa · zip előtt: szivargas_ellenor.py a Resources/app tartalmán és a dist/RELEASE-NOTES.md-n"
  mond "(száraz) codesign --force --deep -s - · codesign --verify --deep --strict · minimum-macOS gát (plist = vtool minos, mindkét arch) · bundle: bootstrap.sh · ditto --norsrc --noextattr (LICENSE + THIRD-PARTY-NOTICES.txt + uninstall.sh a gyökérben) → $ZIP · ellenőrzés: 0 ._* / __MACOSX, unzip utáni codesign"
  exit 0
fi

command -v curl >/dev/null && command -v ditto >/dev/null && command -v codesign >/dev/null || hiba "curl, ditto és codesign kell (macOS)"
mkdir -p "$CACHE"
rm -rf "$MUNKA"; mkdir -p "$MUNKA"
trap 'rm -rf "$MUNKA"' EXIT

sha_ok() { [ "$(shasum -a 256 "$1" | awk '{print $1}')" = "$2" ]; }

letolt_es_kicsomagol() {  # <arch-nev> <fajl> <sha>
  local arch="$1" fajl="$2" sha="$3" cel="$CACHE/$2"
  if [ -f "$cel" ] && ! sha_ok "$cel" "$sha"; then mond "a gyorsítótár-fájl sha256-ja nem stimmel, újratöltöm: $fajl"; rm -f "$cel"; fi
  if [ ! -f "$cel" ]; then
    mond "letöltés: $fajl"
    curl -fL --retry 2 --max-time 600 -o "$cel.resz" "$(url_a "$fajl")" || { rm -f "$cel.resz"; hiba "a letöltés nem sikerült: $fajl"; }
    mv "$cel.resz" "$cel"
  fi
  sha_ok "$cel" "$sha" || { rm -f "$cel"; hiba "sha256-eltérés ($fajl) — a letöltött fájl nem az, amit rögzítettünk; eldobtam"; }
  mkdir -p "$MUNKA/$arch"
  tar -xzf "$cel" -C "$MUNKA/$arch" || hiba "a kicsomagolás nem sikerült: $fajl"
  [ -x "$MUNKA/$arch/python/bin/python3" ] || hiba "a kicsomagolt fában nincs python/bin/python3 ($arch)"
  # fölösleg ki: a futtatáshoz nem kell, az app méretét viszi
  local lib="$MUNKA/$arch/python/lib"
  for d in "$lib"/python3.*; do
    [ -d "$d" ] || continue
    rm -rf "$d/test" "$d/idlelib" "$d/tkinter" "$d/ensurepip" "$d/turtledemo"
  done
  find "$MUNKA/$arch/python" -name __pycache__ -type d -prune -exec rm -rf {} +
  mond "$arch: $(du -sh "$MUNKA/$arch/python" | awk '{print $1}')"
}

letolt_es_kicsomagol arm64 "$FAJL_ARM64" "$SHA_ARM64"
letolt_es_kicsomagol x86_64 "$FAJL_X86_64" "$SHA_X86_64"

mond "app építése (universal, önálló)…"
"$EPIT" --onallo --universal --port-felhasznalonkent --python "$MUNKA/arm64/python" --python "$MUNKA/x86_64/python" --ki "$MUNKA/app" \
  || hiba "az epit.sh hibára futott (lásd fent)"
APP="$MUNKA/app/Strings.app"
[ -d "$APP" ] || hiba "az építés nem hagyott bundle-t"

mond "szivárgás-ellenőrzés a bundle Resources/app tartalmán"
[ -d "$APP/Contents/Resources/app" ] || hiba "nincs Resources/app a bundle-ben — az ellenőrzés nem futhat"
python3 "$ELLENOR" "$APP/Contents/Resources/app" || hiba "a szivárgás-ellenőrző leletet talált a bundle-ben — a zip NEM készül el"

# a Release szövege (cím + jegyzet): a verzióból generált, rövid, HU+EN; a nyilvános szöveg is átmegy a gáton (fail-closed)
JEGYZET="$DIST/RELEASE-NOTES.md"
mkdir -p "$DIST"; rm -f "$JEGYZET"
cat > "$JEGYZET.resz" <<'JEGYZET_VEGE'
# Strings @@VERZIO@@

## Magyarul

A Strings egy helyi macOS-alkalmazás gondolatok, jegyzetek, képek és hivatkozások összekötésére: végtelen tábla, piros fonal. A táblád a gépeden marad, nincs fiók és nincs felhő. Kivétel: ha használod a »Kutasd ki«-t (alapból be van kapcsolva, a Beállításokban kikapcsolható), a kártya címe és alpontjai (legfeljebb 600 karakter) a Claude Code-on át a Claude-hoz kerülnek; a link-előnézetek a hálózatról töltenek, és az app naponta egyszer megnézi a GitHubon, van-e új verzió (kikapcsolható).

Telepítés (Terminal):

```
curl --proto '=https' --tlsv1.2 -fsSL https://github.com/nagytam94/strings/releases/latest/download/bootstrap.sh | bash
```

Apple Silicon Macen tesztelt. Intel Mac: elvileg támogatott (universal csomag), de még nem tesztelt. A csomag ad-hoc aláírású (az eredetet nem igazolja); a letöltés ellenőrző összegei a SHA256SUMS fájlban vannak.

## English

Strings is a local macOS app for connecting thoughts, notes, images and links on an endless board with a red thread. Your board stays on your machine: no account, no cloud. Exception: if you use "Research it" (it is on by default and can be switched off in Settings), the card title and its sub-points (at most 600 characters) are sent to Claude through Claude Code; link previews are fetched from the network, and once a day the app checks GitHub for a new version (can be switched off).

Install (Terminal):

```
curl --proto '=https' --tlsv1.2 -fsSL https://github.com/nagytam94/strings/releases/latest/download/bootstrap.sh | bash
```

Tested on Apple Silicon. Intel Macs: supported in principle (universal build), not tested yet. The package is ad-hoc signed (this does not prove who built it); the checksums are in SHA256SUMS.
JEGYZET_VEGE
sed "s/@@VERZIO@@/$VERZIO/g" "$JEGYZET.resz" > "$JEGYZET.uj" && rm -f "$JEGYZET.resz" || hiba "a RELEASE-NOTES.md nem készült el"
if [ "${RS_BUILD_TESZT:-0}" = 1 ] && [ -n "${RS_JEGYZET_PLUSZ:-}" ]; then printf '%s\n' "$RS_JEGYZET_PLUSZ" >> "$JEGYZET.uj"; fi   # csak a gát próbájához
JEGYZET_FA="$(mktemp -d "${TMPDIR:-/tmp}/rs-jegyzet.XXXXXX")" || hiba "nincs ideiglenes mappa a jegyzet ellenőrzéséhez"
cp "$JEGYZET.uj" "$JEGYZET_FA/RELEASE-NOTES.md"
if ! python3 "$ELLENOR" "$JEGYZET_FA"; then
  rm -rf "$JEGYZET_FA" "$JEGYZET.uj"
  hiba "a szivárgás-ellenőrző leletet talált a RELEASE-NOTES.md-ben — a kiadás szövege NEM készül el"
fi
# a belső gát (név-minták: személy, belső rendszer, belső nevek) csak a belső repóból futtatva érhető el; a publikus klónban kimarad
BELSO_GAT=""
SZULO_NEV="$(basename "$(cd "$REPO/.." && pwd -P)")"
for g in "$REPO/kiadas/szivargas_gat.py" "$([ "$SZULO_NEV" = kiadas ] && echo "$REPO/../szivargas_gat.py")" \
         "$([ "${RS_BUILD_TESZT:-0}" = 1 ] && echo "${RS_BELSO_GAT:-}")"; do
  [ -n "$g" ] && [ -f "$g" ] && { BELSO_GAT="$g"; break; }
done
if [ -n "$BELSO_GAT" ]; then
  mond "belső szivárgás-gát a RELEASE-NOTES.md-n: $BELSO_GAT"
  if ! python3 "$BELSO_GAT" "$JEGYZET_FA"; then
    rm -rf "$JEGYZET_FA" "$JEGYZET.uj"
    hiba "a belső szivárgás-gát leletet talált a RELEASE-NOTES.md-ben — a kiadás szövege NEM készül el"
  fi
else
  mond "a belső szivárgás-gát nem elérhető (publikus klón): a jegyzeten csak az általános ellenőrző futott"
fi
rm -rf "$JEGYZET_FA"
mv "$JEGYZET.uj" "$JEGYZET" || hiba "a RELEASE-NOTES.md nem helyezhető el"

mond "aláírás (ad-hoc, --deep)"
codesign --force --deep -s - "$APP" || hiba "a codesign hibára futott"
codesign --verify --deep --strict "$APP" || hiba "a codesign --verify --deep --strict hibára futott — a csomag nem adható ki"

# a licencek a bundle-ben (Resources/) és a zip gyökerében is: a hiányuk megállítja a kiadást (fail-closed)
for f in LICENSE THIRD-PARTY-NOTICES.txt uninstall.sh bootstrap.sh; do      # a bootstrap.sh az app saját frissítője (Beállítások → Frissítés)
  [ -s "$APP/Contents/Resources/$f" ] || hiba "hiányzik a bundle-ből: Contents/Resources/$f — a csomag nem adható ki (app/licencek/README.md)"
done

# minimum macOS: az Info.plist LSMinimumSystemVersion és a bináris minos-a (MINDKÉT architektúrán) egyezzen — a LaunchServices a
# plistből dönt, a dyld a binárisból: az eltérés (0.4.3.8: plist 13.3, bináris 13.0) vagy kizár egy támogatott gépet, vagy elhasal rajta
min_norm() { printf '%s' "$1" | awk -F. '{ printf "%d.%d.%d", $1, $2, $3 }'; }
PLIST_MIN="$(/usr/libexec/PlistBuddy -c 'Print :LSMinimumSystemVersion' "$APP/Contents/Info.plist" 2>/dev/null)" || PLIST_MIN=""
[ -n "$PLIST_MIN" ] || hiba "az Info.plist-ben nincs LSMinimumSystemVersion — a csomag nem adható ki"
BIN="$APP/Contents/MacOS/Strings"
[ -f "$BIN" ] || hiba "nincs bináris: Contents/MacOS/Strings"
ARCHOK="$(lipo -archs "$BIN" 2>/dev/null)" || ARCHOK=""
for kell in arm64 x86_64; do
  case " $ARCHOK " in *" $kell "*) ;; *) hiba "a bináris nem universal (nincs $kell szelet; van: ${ARCHOK:-semmi}) — a csomag nem adható ki" ;; esac
done
for a in $ARCHOK; do
  BIN_MIN="$(vtool -arch "$a" -show-build "$BIN" 2>/dev/null | awk '$1 == "minos" { print $2; exit }')"
  [ -n "$BIN_MIN" ] || hiba "a bináris minos-a nem olvasható ($a, vtool -show-build) — a csomag nem adható ki"
  [ "$(min_norm "$BIN_MIN")" = "$(min_norm "$PLIST_MIN")" ] ||
    hiba "minimum macOS eltérés: az Info.plist LSMinimumSystemVersion=$PLIST_MIN, a bináris minos ($a) = $BIN_MIN — a csomag nem adható ki (egy forrás kell: app/epit.sh MIN_MACOS)"
done
mond "minimum macOS: $PLIST_MIN (az Info.plist és a bináris minos-a egyezik: $(printf '%s' "$ARCHOK" | tr ' ' '+'))"

# a zip: AppleDouble (._*) és kiterjesztett attribútumok nélkül; a gyökérben Strings.app + LICENSE + THIRD-PARTY-NOTICES.txt + uninstall.sh
mkdir -p "$DIST"; rm -f "$ZIP"
ZIPFA="$MUNKA/zipfa"; mkdir -p "$ZIPFA"
mv "$APP" "$ZIPFA/Strings.app" || hiba "a bundle nem helyezhető a zip-fába"
cp "$ZIPFA/Strings.app/Contents/Resources/LICENSE" "$ZIPFA/LICENSE"
cp "$ZIPFA/Strings.app/Contents/Resources/THIRD-PARTY-NOTICES.txt" "$ZIPFA/THIRD-PARTY-NOTICES.txt"
cp "$ZIPFA/Strings.app/Contents/Resources/uninstall.sh" "$ZIPFA/uninstall.sh"
xattr -cr "$ZIPFA" 2>/dev/null || true
COPYFILE_DISABLE=1 ditto -c -k --norsrc --noextattr "$ZIPFA" "$ZIP" || hiba "a ditto zip hibára futott"
[ -s "$ZIP" ] || hiba "üres zip"
ZIP_LISTA="$(zipinfo -1 "$ZIP")" || hiba "a zip nem listázható"
if printf '%s\n' "$ZIP_LISTA" | /usr/bin/grep -Eq '(^|/)\._|(^|/)__MACOSX(/|$)'; then
  rm -f "$ZIP"; hiba "a zipben ._* vagy __MACOSX bejegyzés van — a zip nem adható ki"
fi
# a sima unzip utáni bundle is ép (a pecsét nem függ a ditto-tól)
UNZIP_FA="$MUNKA/unzip-proba"; mkdir -p "$UNZIP_FA"
unzip -q "$ZIP" -d "$UNZIP_FA" || { rm -f "$ZIP"; hiba "az unzip nem sikerült"; }
codesign --verify --deep --strict "$UNZIP_FA/Strings.app" || { rm -f "$ZIP"; hiba "sima unzip után a codesign --verify elbukott — a zip nem adható ki"; }
cp "$BOOTSTRAP" "$DIST/bootstrap.sh" && chmod 755 "$DIST/bootstrap.sh" || hiba "a bootstrap.sh nem másolható a dist/-be"
( cd "$DIST" && shasum -a 256 "$(basename "$ZIP")" bootstrap.sh > SHA256SUMS ) || hiba "a SHA256SUMS nem készült el"
[ "$(wc -l < "$DIST/SHA256SUMS" | tr -d ' ')" = 2 ] || hiba "a SHA256SUMS nem két soros"
mond "kész: $ZIP ($(du -h "$ZIP" | awk '{print $1}'))"
mond "sha256: $(shasum -a 256 "$ZIP" | awk '{print $1}')"
mond "mellé: $DIST/bootstrap.sh · $DIST/SHA256SUMS · $DIST/RELEASE-NOTES.md"
