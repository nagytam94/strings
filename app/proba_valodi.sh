#!/bin/bash
# proba_valodi.sh — a megépített app a VALÓDI szerverrel és a VALÓDI felülettel (az app/proba.sh hamis szerverrel méri
# az életciklust; ez azt méri, hogy a kész egész együtt működik). Rejtve fut (ablak nem jelenik meg), ideiglenes
# adatmappán és szabad porton; a valódi ~/RedString-hez és a 8896-os porthoz nem nyúl.
#
# Mérések: (1) az app elindítja a valódi szervert; (2) az alap tábla létrejön az adatmappában; (3) a felület a
# webnézetben TÉNYLEG lefut: a szerver kérésnaplójában ott a JS-modulok letöltése ÉS a tábla lekérése (ezt csak a
# lefutó JavaScript kéri); (4) futó app mellett a `redstring kartya` ír, és a kártya megmarad; (5) kilépés után
# nem marad folyamat és a port szabad; (6) a valódi adatmappa és a valódi szerver-napló (mérete + módosítási ideje)
# érintetlen — a próba alatt a napló ideiglenes mappába megy (REDSTRING_NAPLOMAPPA).
# Használat: app/proba_valodi.sh [--app <a "Strings.app" útja>]     (alap: <repó>/build/Strings.app)
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
APP="$REPO/build/Strings.app"
while [ $# -gt 0 ]; do
  case "$1" in
    --app) [ $# -ge 2 ] || { echo "proba_valodi: --app után út kell" >&2; exit 64; }; APP="$2"; shift 2 ;;
    *) echo "proba_valodi: ismeretlen kapcsoló: $1" >&2; exit 64 ;;
  esac
done
BIN="$APP/Contents/MacOS/Strings"
PY=/opt/homebrew/bin/python3; [ -x "$PY" ] || PY=python3
VALODI="$HOME/RedString"
OK=0; HIBA=0
jo()   { OK=$((OK + 1)); printf 'OK   %s\n' "$*"; }
rossz(){ HIBA=$((HIBA + 1)); printf 'HIBA %s\n' "$*"; }
mer()  { if eval "$2"; then jo "$1"; else rossz "$1${3:+ — $3}"; fi; }
VALODI_NAPLO="$HOME/Library/Logs/RedString/szerver.log"
naplo_allapot() { if [ -e "$VALODI_NAPLO" ]; then stat -f '%z bájt, módosítva %m' "$VALODI_NAPLO"; else echo "nincs"; fi; }
ujjlenyomat() { if [ -d "$VALODI/tablak" ]; then (cd "$VALODI/tablak" && /usr/bin/shasum -a 256 -- * 2>/dev/null | /usr/bin/shasum -a 256 | cut -c1-16); else echo "nincs"; fi; }

[ -x "$BIN" ] || { echo "HIBA nincs megépítve: $BIN (előbb: app/epit.sh)"; exit 1; }
if [ "$APP" = "$REPO/build/Strings.app" ] && [ "$REPO/app/RedString.swift" -nt "$BIN" ]; then
  echo "HIBA a megépített bundle régebbi a forrásnál (app/RedString.swift): a próba a régi appot mérné — előbb: app/epit.sh"; exit 1
fi

TMP="$(mktemp -d "${TMPDIR:-/tmp}/redstring-valodi.XXXXXX")"
APP_PID=""
takarit() {
  if [ -n "$APP_PID" ] && kill -0 "$APP_PID" 2>/dev/null; then
    kill -TERM "$APP_PID" 2>/dev/null || true
    for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do kill -0 "$APP_PID" 2>/dev/null || break; sleep 0.5; done
    kill -0 "$APP_PID" 2>/dev/null && kill -KILL "$APP_PID" 2>/dev/null || true
  fi
  rm -rf "$TMP"
}
trap takarit EXIT

PORT="$("$PY" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()')"
ALAP="http://127.0.0.1:$PORT"
ELOTTE="$(ujjlenyomat)"
NAPLO_ELOTTE="$(naplo_allapot)"
el() { curl -s -m 2 -o /dev/null -w '%{http_code}' "$ALAP/api/egeszseg" 2>/dev/null || true; }

mer "indítás előtt a port néma (pozitív kontroll)" '[ "$(el)" != "200" ]'

REDSTRING_PORT="$PORT" REDSTRING_MAPPA="$TMP/adat" REDSTRING_NAPLO="$TMP/keresek.log" REDSTRING_NAPLOMAPPA="$TMP/naplo" "$BIN" --rejtve >"$TMP/app.log" 2>&1 &
APP_PID=$!

FENT=0
for _ in $(seq 1 40); do [ "$(el)" = "200" ] && { FENT=1; break; }; sleep 0.25; done
mer "az app elindította a valódi szervert (≤ 10 mp)" '[ "$FENT" = 1 ]' "$(tail -3 "$TMP/app.log" 2>/dev/null | tr '\n' ' ')"
mer "az egészség-végpont a Strings szerveré" 'curl -s -m 2 "$ALAP/api/egeszseg" | grep -q "\"red-string\""'
mer "az alap tábla létrejött az adatmappában" '[ -f "$TMP/adat/tablak/fo.json" ]'

# a felület betöltése a webnézetben: várunk a tábla lekérésére (ezt a main.js → mentő kéri)
BETOLT=0
for _ in $(seq 1 40); do grep -q '^GET /api/tabla/fo 200' "$TMP/keresek.log" 2>/dev/null && { BETOLT=1; break; }; sleep 0.25; done
mer "a webnézet letöltötte a felület moduljait (main.js, kezeles.js, api.js)" \
    'grep -q "^GET /js/main.js 200" "$TMP/keresek.log" && grep -q "^GET /js/kezeles.js 200" "$TMP/keresek.log" && grep -q "^GET /js/api.js 200" "$TMP/keresek.log"' \
    "$(cut -c1-60 "$TMP/keresek.log" 2>/dev/null | head -5 | tr '\n' ';')"
mer "a felület JavaScriptje lefutott a webnézetben: lekérte a táblát (≤ 10 mp)" '[ "$BETOLT" = 1 ]'
mer "a felület minden kérése sikeres volt (nincs 4xx / 5xx a naplóban)" '! grep -q -E " [45][0-9][0-9]$" "$TMP/keresek.log"' "$(grep -E ' [45][0-9][0-9]$' "$TMP/keresek.log" | head -3 | tr '\n' ';')"

# ügynök-írás futó app mellett
KI="$("$REPO/bin/redstring" --mappa "$TMP/adat" kartya "Próba az app mellett" --pont "egy" --forras proba 2>&1)" && IRT=1 || IRT=0
mer "futó app mellett a parancs kártyát tesz fel" '[ "$IRT" = 1 ]' "$KI"
sleep 4
mer "a feltett kártya megmarad (az app nem írja felül)" '"$REPO/bin/redstring" --mappa "$TMP/adat" olvas | grep -q "Próba az app mellett"'

# kilépés
SZERVER_PID="$(lsof -nP -t -iTCP:"$PORT" -sTCP:LISTEN 2>/dev/null | head -1 || true)"
mer "a szerver az app gyereke" '[ -n "$SZERVER_PID" ] && [ "$(ps -o ppid= -p "$SZERVER_PID" | tr -d " ")" = "$APP_PID" ]' "szerver PID: ${SZERVER_PID:-nincs}"
kill -TERM "$APP_PID"
LEALLT=0
for _ in $(seq 1 24); do
  if ! kill -0 "$APP_PID" 2>/dev/null && { [ -z "$SZERVER_PID" ] || ! kill -0 "$SZERVER_PID" 2>/dev/null; }; then LEALLT=1; break; fi
  sleep 0.25
done
mer "kilépés után sem az app, sem a szerver nem fut (≤ 6 mp)" '[ "$LEALLT" = 1 ]'
mer "kilépés után a port szabad" '[ -z "$(lsof -nP -t -iTCP:"$PORT" -sTCP:LISTEN 2>/dev/null)" ]'
mer "a tábla kilépés után is olvasható és megvan benne a kártya" '"$REPO/bin/redstring" --mappa "$TMP/adat" olvas | grep -q "Próba az app mellett"'

# bezár → újranyit → ugyanaz: a második indítás a mentésből tölt, és a tábla tartalma nem változik
KILEPES_UTAN="$("$REPO/bin/redstring" --mappa "$TMP/adat" olvas --json | /usr/bin/shasum -a 256 | cut -c1-16)"
: > "$TMP/keresek.log"
REDSTRING_PORT="$PORT" REDSTRING_MAPPA="$TMP/adat" REDSTRING_NAPLO="$TMP/keresek.log" REDSTRING_NAPLOMAPPA="$TMP/naplo" "$BIN" --rejtve >>"$TMP/app.log" 2>&1 &
APP_PID=$!
UJRA=0
for _ in $(seq 1 60); do grep -q '^GET /api/tabla/fo 200' "$TMP/keresek.log" 2>/dev/null && { UJRA=1; break; }; sleep 0.25; done
mer "újranyitás: a felület megint a mentett táblát tölti be (≤ 15 mp)" '[ "$UJRA" = 1 ]'
sleep 2
kill -TERM "$APP_PID"
for _ in $(seq 1 24); do kill -0 "$APP_PID" 2>/dev/null || break; sleep 0.25; done
mer "újranyitás és kilépés után a tábla ugyanaz (bezár → újranyit → ugyanaz)" \
    '[ "$("$REPO/bin/redstring" --mappa "$TMP/adat" olvas --json | /usr/bin/shasum -a 256 | cut -c1-16)" = "$KILEPES_UTAN" ]'
mer "a második kilépés után is szabad a port" '[ -z "$(lsof -nP -t -iTCP:"$PORT" -sTCP:LISTEN 2>/dev/null)" ]'
# a felület és az app kilépési szerződése összeér: a VALÓDI felület `azonnalMent()`-je igazzal nyugtáz, ezért az app
# egyik kilépésnél sem írta ki, hogy a mentés nem sikerült (a sor megjelenését hamis válasznál az app/proba.sh 8c méri)
mer "mindkét kilépésnél a valódi felület nyugtázta a mentést (nincs »a mentés nem sikerült« sor)" '! grep -q "a mentés nem sikerült" "$TMP/app.log"' "$(grep "mentés" "$TMP/app.log" 2>/dev/null | head -2 | tr '\n' ' ')"

# --- a teljes ejtés-lánc a VALÓDI felülettel: az app (hamis húzással, a valódi ejtés-kezelőn át) fájlt és képet ad át,
#     a felület a fájlt hivatkozásként, a képet a képtárba másolva teszi egy új kártyára, és a bélyegképet le is kéri
mkdir -p "$TMP/anyag"
printf '# Ejtett jegyzet\n\n- pont\n' > "$TMP/anyag/ejtett-jegyzet.md"
"$PY" - "$TMP/anyag/ejtett-kep.png" <<'PYEOF'
import struct, sys, zlib
def darab(t, a): return struct.pack(">I", len(a)) + t + a + struct.pack(">I", zlib.crc32(t + a) & 0xFFFFFFFF)
sorok = b"".join(b"\x00" + bytes((185, 17, 45)) * 32 for _ in range(24))
open(sys.argv[1], "wb").write(b"\x89PNG\r\n\x1a\n" + darab(b"IHDR", struct.pack(">IIBBBBB", 32, 24, 8, 2, 0, 0, 0)) + darab(b"IDAT", zlib.compress(sorok)) + darab(b"IEND", b""))
PYEOF
: > "$TMP/keresek.log"
REDSTRING_PORT="$PORT" REDSTRING_MAPPA="$TMP/adat" REDSTRING_NAPLO="$TMP/keresek.log" REDSTRING_NAPLOMAPPA="$TMP/naplo" \
  REDSTRING_PROBA_EJTES="420,320:$TMP/anyag/ejtett-jegyzet.md:$TMP/anyag/ejtett-kep.png" "$BIN" --rejtve >>"$TMP/app.log" 2>&1 &
APP_PID=$!
ejtett() { "$REPO/bin/redstring" --mappa "$TMP/adat" olvas --json 2>/dev/null | "$PY" -c '
import json, sys
t = json.load(sys.stdin)
for k in t["kartyak"]:
    fajtak = sorted(l["tipus"] for l in k.get("linkek", []))
    if fajtak == ["fajl", "kep"]:
        print(next(l["azon"] for l in k["linkek"] if l["tipus"] == "kep"))
        break
'; }
AZON=""
for _ in $(seq 1 80); do AZON="$(ejtett)"; [ -n "$AZON" ] && break; sleep 0.25; done
mer "ejtés a valódi appban: a fájl hivatkozásként, a kép másolatként egy új kártyára került és el is mentődött (≤ 20 mp)" '[ -n "$AZON" ]' "$(tail -3 "$TMP/app.log" 2>/dev/null | tr '\n' ' ') · kérések: $(grep -v '^GET /js/\|\.css \|\.svg ' "$TMP/keresek.log" 2>/dev/null | tail -8 | tr '\n' ';')"
mer "az ejtett kép másolata a képtárban van, bájtra azonos az eredetivel" '[ -n "$AZON" ] && cmp -s "$TMP/adat/csatolmanyok/fo/$AZON" "$TMP/anyag/ejtett-kep.png"'
KEPKERES=0
for _ in $(seq 1 40); do grep -q "^GET /api/tabla/fo/csatolmany/$AZON 200" "$TMP/keresek.log" 2>/dev/null && { KEPKERES=1; break; }; sleep 0.25; done
mer "a webnézet le is kérte a bélyegképet, és megkapta (a saját eredetű kérést a védelem átengedi)" '[ -n "$AZON" ] && [ "$KEPKERES" = 1 ]' "$(grep csatolmany "$TMP/keresek.log" 2>/dev/null | tail -3 | tr '\n' ' ')"
mer "az ejtés alatt a felület egyetlen kérése sem bukott el (nincs 4xx / 5xx)" '! grep -Eq " [45][0-9][0-9]$" "$TMP/keresek.log"' "$(grep -E " [45][0-9][0-9]$" "$TMP/keresek.log" 2>/dev/null | head -3 | tr '\n' ' ')"
kill -TERM "$APP_PID"
for _ in $(seq 1 24); do kill -0 "$APP_PID" 2>/dev/null || break; sleep 0.25; done
mer "az ejtés-próba után sem maradt folyamat, a port szabad" '! kill -0 "$APP_PID" 2>/dev/null && [ -z "$(lsof -nP -t -iTCP:"$PORT" -sTCP:LISTEN 2>/dev/null)" ]'

# --- ⌘A a VALÓDI felülettel: a menüpont akciója a felületet kérdezi (minden kártya kijelölve), szerkesztés közben visszaesik
for n in 1 2; do "$REPO/bin/redstring" --mappa "$TMP/adat" kartya "⌘A-kártya $n" --pont "p" --forras proba >/dev/null 2>&1 || true; done
mk_futtat() {   # mk_futtat <mód: 1|szerkeszt>: az app a megadott móddal indul; az eredménysor a $TMP/mk.out-ba kerül
  : > "$TMP/mk.out"
  REDSTRING_PORT="$PORT" REDSTRING_MAPPA="$TMP/adat" REDSTRING_NAPLO="$TMP/keresek.log" REDSTRING_NAPLOMAPPA="$TMP/naplo" \
    REDSTRING_PROBA_MINDKIJELOL="$1" "$BIN" --rejtve >"$TMP/mk.out" 2>&1 &
  APP_PID=$!
  for _ in $(seq 1 80); do grep -q 'próba-mindkijelöl: ág=.*"sz":' "$TMP/mk.out" 2>/dev/null && break; sleep 0.25; done
  MK_SOR="$(grep 'próba-mindkijelöl: ág=' "$TMP/mk.out" | tail -1 || true)"
  kill -TERM "$APP_PID" 2>/dev/null || true
  for _ in $(seq 1 24); do kill -0 "$APP_PID" 2>/dev/null || break; sleep 0.25; done
}
mk_szam() { printf '%s' "$MK_SOR" | sed -E "s/.*\"$1\":([0-9]+).*/\\1/"; }
mk_futtat 1
mer "⌘A a valódi felületen: a menüpont a felület ágára futott (ág=felület; ≤ 20 mp)" 'printf "%s" "$MK_SOR" | grep -q "ág=felület"' "$MK_SOR"
mer "⌘A a valódi felületen: legalább 3 kártya van, és MINDEN kártya kijelölt" '[ "$(mk_szam k)" -ge 3 ] && [ "$(mk_szam kk)" = "$(mk_szam k)" ]' "$MK_SOR"
mer "⌘A a valódi felületen: a natív szöveg-kijelölés nem futott (0 karakter)" '[ "$(mk_szam sz)" = 0 ]' "$MK_SOR"
mk_futtat szerkeszt
mer "⌘A szerkesztés közben: az előkészítés megvolt, és a visszaesés ága futott" 'printf "%s" "$MK_SOR" | grep -q "ág=visszaesés" && grep -q "előkészítés (szerkeszt) = true" "$TMP/mk.out"' "$MK_SOR"
mer "⌘A szerkesztés közben: a kártyák kijelölése NEM változott (0), a mező szövege kijelölődött" '[ "$(mk_szam kk)" = 0 ] && [ "$(mk_szam sz)" -ge 1 ]' "$MK_SOR"
mer "⌘A-próba után sem maradt folyamat, a port szabad" '! kill -0 "$APP_PID" 2>/dev/null && [ -z "$(lsof -nP -t -iTCP:"$PORT" -sTCP:LISTEN 2>/dev/null)" ]'

mer "a szerver naplója az ideiglenes mappába ment (pozitív kontroll: ott van, és van tartalma)" '[ -s "$TMP/naplo/szerver.log" ]'
mer "a valódi szerver-napló mérete és módosítási ideje a próba előtt és után azonos" '[ "$(naplo_allapot)" = "$NAPLO_ELOTTE" ]' "előtte: $NAPLO_ELOTTE · utána: $(naplo_allapot)"
mer "a valódi adatmappa érintetlen" '[ "$(ujjlenyomat)" = "$ELOTTE" ]' "előtte $ELOTTE, utána $(ujjlenyomat)"

echo "ÖSSZESÍTÉS: $OK OK, $HIBA HIBA"
[ "$HIBA" = 0 ]
