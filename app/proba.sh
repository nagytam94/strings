#!/bin/bash
# Strings — app-próba (gépi mérés). Előfeltétel: megépített bundle (app/epit.sh).
# Használat: app/proba.sh [--app <a "Strings.app" útja>]     (alap: <repó>/build/Strings.app)
#
# A bináris KÖZVETLENÜL indul --rejtve kapcsolóval (nem jelenik meg ablak), a szerver helyén a próbaszerver áll.
# Minden mérés OK / HIBA sort ad; a végén összesítés, kilépőkód 0 (minden OK) vagy 1.
# Biztonság: teljes időkorlát 240 mp · a próba csak a saját indította PID-eket állítja le · szabad portot
# kér a rendszertől (a 8896-ot nem használja) · ideiglenes HOME / REDSTRING_MAPPA · a valódi ~/RedString
# és az app-hoz tartozó ~/Library-mappák a mérés végén ellenőrzötten érintetlenek.
set -euo pipefail

SZKRIPT_MAPPA="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$SZKRIPT_MAPPA/.." && pwd)"
APP="$REPO/build/Strings.app"
while [ $# -gt 0 ]; do
  case "$1" in
    --app) [ $# -ge 2 ] || { echo "proba: --app után út kell" >&2; exit 64; }; APP="$2"; shift 2 ;;
    -h|--help) sed -n '2,9p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "proba: ismeretlen kapcsoló: $1" >&2; exit 64 ;;
  esac
done
BIN="$APP/Contents/MacOS/Strings"
# az épített bundle azonosítója az Info.plist-ből (a Library-mappák ezt a nevet viselik; nincs beégetve)
AZON="$(plutil -extract CFBundleIdentifier raw -o - "$APP/Contents/Info.plist" 2>/dev/null || true)"
[ -n "$AZON" ] || AZON="ismeretlen.azonosito"
IDOKORLAT=240
SWIFTC="${SWIFTC:-/usr/bin/swiftc}"

OK_DB=0
HIBA_DB=0
INDITOTT=""          # a próba által indított PID-ek (csak ezeket állítjuk le)
TMP=""
FIGYELO_PID=""
APP_PID=""
SZERVER_PID=""
KEZI_PID=""
PORT=""
KEZDET_MS=0

ok()   { OK_DB=$((OK_DB + 1));     printf 'OK    %s\n' "$*"; }
hiba() { HIBA_DB=$((HIBA_DB + 1)); printf 'HIBA  %s\n' "$*"; }
info() { printf '      %s\n' "$*"; }
ms()   { perl -MTime::HiRes=time -e 'printf "%d", time()*1000'; }

eletben() {   # él-e a PID (a zombi nem él)
  local s
  s="$(ps -o stat= -p "$1" 2>/dev/null || true)"
  [ -n "$s" ] && [ "${s#Z}" = "$s" ]
}

megolj_pid() {   # csak PID szerint: SIGTERM, legfeljebb 2 mp, aztán SIGKILL
  local pid="$1" i=0
  eletben "$pid" || return 0
  kill -TERM "$pid" 2>/dev/null || true
  while [ $i -lt 20 ]; do
    eletben "$pid" || return 0
    sleep 0.1
    i=$((i + 1))
  done
  kill -KILL "$pid" 2>/dev/null || true
  return 0
}

takarit() {
  local rc=$?
  trap - EXIT TERM INT
  if [ -n "$FIGYELO_PID" ]; then kill "$FIGYELO_PID" 2>/dev/null || true; fi
  local p
  for p in $INDITOTT; do megolj_pid "$p"; done
  if [ -n "$TMP" ]; then rm -rf "$TMP"; fi
  exit "$rc"
}
idotullepes() {
  echo "HIBA  a próba túllépte a ${IDOKORLAT} mp-es időkorlátot" >&2
  exit 1
}
trap takarit EXIT
trap idotullepes TERM
trap 'exit 1' INT

# Időkorlát-őr: a szülő PID-jét figyeli, lejáratkor TERM-et küld (→ takarit).
SZULO=$$
( i=0
  while [ $i -lt $IDOKORLAT ]; do
    sleep 1
    kill -0 "$SZULO" 2>/dev/null || exit 0
    i=$((i + 1))
  done
  kill -TERM "$SZULO" 2>/dev/null ) >/dev/null 2>&1 &
FIGYELO_PID=$!
disown "$FIGYELO_PID" 2>/dev/null || true

TMP="$(mktemp -d "${TMPDIR:-/tmp}/redstring-proba.XXXXXX")"
MAPPA="$TMP/adat"            # REDSTRING_MAPPA
HAZI="$TMP/home"             # az app HOME-ja (a napló ide kerül, nem a valódiba)
NAPLOMAPPA="$TMP/naplo"      # REDSTRING_NAPLOMAPPA: a szerver naplója ide megy (nem a ~/Library/Logs/RedString-be)
NAPLO="$NAPLOMAPPA/szerver.log"
MAKACS_ERTEK=0               # 1: a szerver makacs (lásd probaszerver.py, PROBA_MAKACS)
MENTES_ERTEK=ok              # ok | lassu | false: mit ad az oldal azonnalMent-je (lásd probaszerver.py, PROBA_MENTES)
FAJLOK_ERTEK=""              # nem üres: REDSTRING_PROBA_FAJLOK (a híd fájlválasztójának „válasza”)
EJTES_ERTEK=""               # nem üres: REDSTRING_PROBA_EJTES (próba-ejtés az oldal betöltése után)
MK_HOOK=""                   # nem üres: REDSTRING_PROBA_MINDKIJELOL (a ⌘A menü-akció próbája: 1 | szerkeszt)
MK_OLDAL=nincs               # a hamis oldal mindKijelol-ja: igaz | hamis | hiba | nincs (PROBA_MINDKIJELOL)
mkdir -p "$MAPPA" "$HAZI"

# --- segédek ------------------------------------------------------------------

szabad_port() {
  local p
  while :; do
    p="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')"
    [ "$p" != "8896" ] && { echo "$p"; return 0; }
  done
}

port_nyitva()  { nc -z -w 1 127.0.0.1 "$PORT" >/dev/null 2>&1; }
egeszseg_kod() { curl -s -m 1 -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/api/egeszseg" 2>/dev/null || true; }
egeszseg_ok()  { [ "$(egeszseg_kod)" = "200" ]; }
fajl_van()     { [ -f "$1" ]; }

varj() {   # varj <mp> <parancs…>: addig próbálja, amíg sikerül (0), vagy lejár (1)
  local n=$(( $1 * 10 )) i=0
  shift
  while [ $i -lt $n ]; do
    if "$@" >/dev/null 2>&1; then return 0; fi
    sleep 0.1
    i=$((i + 1))
  done
  return 1
}

mindketto_halott() { ! eletben "$APP_PID" && ! eletben "$SZERVER_PID"; }
szerver_halott()   { ! eletben "$SZERVER_PID"; }
app_halott()       { ! eletben "$APP_PID"; }
port_szabad()      { ! port_nyitva; }

app_indit() {   # az app közvetlenül, --rejtve; beállítja az APP_PID-et
  ( export HOME="$HAZI" REDSTRING_PORT="$PORT" REDSTRING_REPO="$REPO" REDSTRING_MAPPA="$MAPPA" REDSTRING_NAPLOMAPPA="$NAPLOMAPPA" \
           REDSTRING_SZERVER="$SZKRIPT_MAPPA/probaszerver.py" PROBA_MAKACS="$MAKACS_ERTEK" PROBA_MENTES="$MENTES_ERTEK" PROBA_MINDKIJELOL="$MK_OLDAL"
    if [ -n "$MK_HOOK" ]; then export REDSTRING_PROBA_MINDKIJELOL="$MK_HOOK"; fi
    if [ -n "$FAJLOK_ERTEK" ]; then export REDSTRING_PROBA_FAJLOK="$FAJLOK_ERTEK"; fi
    if [ -n "$EJTES_ERTEK" ]; then export REDSTRING_PROBA_EJTES="$EJTES_ERTEK"; fi
    exec "$BIN" --rejtve ) >>"$TMP/app.out" 2>&1 &
  APP_PID=$!
  disown "$APP_PID" 2>/dev/null || true
  INDITOTT="$INDITOTT $APP_PID"
}

app_db() {   # hány sor tartalmazza a mintát az app kimenetén (stderr; nincs találat → 0)
  grep -c -- "$1" "$TMP/app.out" 2>/dev/null || true
}

naplo_db() {   # hány sor tartalmazza a mintát a szerver.log-ban (nincs találat → 0)
  grep -c -- "$1" "$NAPLO" 2>/dev/null || true
}

gyerek_pid() {   # az app gyerek-folyamatainak PID-jei (egy sor / PID)
  pgrep -P "$APP_PID" 2>/dev/null || true
}

kornyezet_digest() {   # a VALÓDI környezet, amit az app/próba nem érinthet
  local p
  for p in "$HOME/RedString" \
           "$HOME/Library/Logs/RedString" \
           "$HOME/Library/WebKit/$AZON" \
           "$HOME/Library/Caches/$AZON" \
           "$HOME/Library/HTTPStorages/$AZON" \
           "$HOME/Library/Application Support/$AZON" \
           "$HOME/Library/Preferences/$AZON.plist" \
           "$HOME/Library/Saved Application State/$AZON.savedState"; do
    if [ -e "$p" ]; then
      echo "$p: $(find "$p" -exec stat -f '%N %m %z' {} + 2>/dev/null | shasum | cut -c1-12)"
    else
      echo "$p: nincs"
    fi
  done
}

kornyezet_digest > "$TMP/elotte.txt"

# Az "ablak a képernyőn" mérő: PID-enkénti képernyőn lévő ablakszám (CoreGraphics).
cat > "$TMP/ablakszam.swift" <<'SW'
import CoreGraphics
import Foundation
let pid = CommandLine.arguments.count > 1 ? (Int(CommandLine.arguments[1]) ?? -1) : -1
guard let lista = CGWindowListCopyWindowInfo([.optionOnScreenOnly], kCGNullWindowID) as? [[String: Any]] else {
    print("hiba"); exit(1)
}
var sajat = 0
var tulajdonosok = Set<Int>()
for a in lista {
    if let p = a[kCGWindowOwnerPID as String] as? Int {
        tulajdonosok.insert(p)
        if p == pid { sajat += 1 }
    }
}
print("\(sajat) \(tulajdonosok.count)")
SW
ABLAKSZAM_OK=0
if "$SWIFTC" -O -sdk "$(xcrun --sdk macosx --show-sdk-path)" "$TMP/ablakszam.swift" -o "$TMP/ablakszam" >"$TMP/ablakszam.log" 2>&1; then
  ABLAKSZAM_OK=1
fi

ablak_ellenorzes() {   # ablak_ellenorzes <app PID> <címke>
  local kim sajat tulaj
  if [ "$ABLAKSZAM_OK" != "1" ]; then hiba "$2: az ablak-mérő nem fordult le"; return; fi
  kim="$("$TMP/ablakszam" "$1" 2>/dev/null || true)"
  sajat="${kim%% *}"; tulaj="${kim##* }"
  if [ -z "$kim" ] || [ "$kim" = "hiba" ]; then hiba "$2: az ablak-mérő nem adott választ"; return; fi
  # pozitív kontroll: a mérő a képernyőn lévő ablakokat PID-enként látja (van ablakos folyamat)
  if [ "$tulaj" -gt 0 ] 2>/dev/null; then
    if [ "$sajat" = "0" ]; then
      ok "$2: az app (pid $1) egyetlen ablakot sem tett a képernyőre (kontroll: $tulaj ablakos folyamat látszik)"
    else
      hiba "$2: az app $sajat ablakot tett a képernyőre"
    fi
  else
    hiba "$2: a mérő nem lát egyetlen ablakos folyamatot sem (nincs grafikus munkamenet?) — az ablak-mérés érvénytelen"
  fi
}

# --- 1. építés ------------------------------------------------------------------
mero1() {
  echo "--- 1. az építés eredménye"
  if [ -d "$APP" ] && [ -x "$BIN" ]; then
    ok "a bundle megvan: $APP"
  else
    hiba "nincs megépített bundle: $APP (előbb: app/epit.sh)"
    return 0
  fi
  # elavult építés: a próba a RÉGI appot mérné (hamis zöld vagy hamis piros) — 2026-11-17-én így futott 9 hamis hiba
  if [ "$APP" = "$REPO/build/Strings.app" ] && [ "$REPO/app/RedString.swift" -nt "$BIN" ]; then
    hiba "a megépített bundle régebbi a forrásnál (app/RedString.swift): a próba a régi appot mérné — előbb: app/epit.sh"
  else
    ok "a bundle nem régebbi a forrásnál"
  fi
  if codesign --verify --deep --strict "$APP" >/dev/null 2>&1; then ok "codesign --verify --deep --strict rc=0"; else hiba "codesign --verify --deep --strict hibára futott"; fi
  local icns="$APP/Contents/Resources/RedString.icns" meret
  meret="$(stat -f %z "$icns" 2>/dev/null || echo 0)"
  if [ "$meret" -gt 10240 ]; then ok "az .icns megvan, $meret bájt (> 10 kB)"; else hiba "az .icns hiányzik vagy túl kicsi ($meret bájt)"; fi
  if plutil -lint "$APP/Contents/Info.plist" >/dev/null 2>&1; then ok "az Info.plist érvényes"; else hiba "az Info.plist nem érvényes"; fi
  if python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d["port"]==8896 and d["repo"] and d["python"] and d["szerver"]' \
       "$APP/Contents/Resources/beallitas.json" 2>/dev/null; then
    ok "a beallitas.json érvényes (repo, port 8896, python, szerver)"
  else
    hiba "a beallitas.json hibás vagy hiányos"
  fi
  local arch
  arch="$(lipo -archs "$BIN" 2>/dev/null || true)"
  case "$arch" in
    arm64|"arm64 x86_64"|"x86_64 arm64") ok "a bináris architektúrája: $arch" ;;
    *) hiba "a bináris architektúrája nem arm64 (sem universal): '$arch'" ;;
  esac
}

# --- 2. indulás -------------------------------------------------------------------
mero2() {
  echo "--- 2. indulás"
  if port_nyitva; then hiba "a $PORT port az indítás ELŐTT is foglalt — a próba nem folytatható"; return 1; fi
  if [ "$(egeszseg_kod)" != "200" ]; then
    ok "kontroll: indítás előtt a $PORT port nem válaszol (kód $(egeszseg_kod))"
  else
    hiba "indítás előtt már válaszol valami a $PORT porton"; return 1
  fi
  local t0 t1
  t0="$(ms)"
  app_indit
  if varj 10 egeszseg_ok; then
    t1="$(ms)"
    ok "az egészség-végpont 200 az indítás után $((t1 - t0)) ms-mal (határ: 10 mp)"
  else
    hiba "az egészség-végpont 10 mp-en belül sem válaszolt; az app kimenete: $(tail -c 400 "$TMP/app.out" 2>/dev/null || true)"
    return 1
  fi
  local test
  test="$(curl -s -m 2 "http://127.0.0.1:$PORT/api/egeszseg" 2>/dev/null || true)"
  case "$test" in *'"red-string"'*) ok "a válasz app-mezője red-string";; *) hiba "váratlan egészség-válasz: $test";; esac
  if varj 10 fajl_van "$MAPPA/betoltve.jelzo"; then
    ok "a webnézet betöltötte az oldalt a http://127.0.0.1:$PORT/ címről"
  else
    hiba "a webnézet nem töltötte be az oldalt 10 mp alatt (a betoltve jelzőfájl nincs meg)"
  fi
  sleep 0.5
  ablak_ellenorzes "$APP_PID" "--rejtve"
}

# --- híd-segédek: a hamis oldal jelentései (jelentes-<név>.json a REDSTRING_MAPPA-ban) ----------------
jelentes_van() { [ -s "$MAPPA/jelentes-$1.json" ]; }
jelentes_py() {   # jelentes_py <név> <python-kifejezés a j változóval>: igaz (0), ha a kifejezés igaz
  python3 -I - "$MAPPA/jelentes-$1.json" "$2" <<'PY' 2>/dev/null
import json, sys
j = json.load(open(sys.argv[1], encoding="utf-8"))
sys.exit(0 if eval(sys.argv[2]) else 1)
PY
}
app_tisztan_leall() {   # SIGTERM az appnak, megvárja az app és a gyereke halálát (csak a saját PID-ek)
  SZERVER_PID="$(gyerek_pid | head -n 1)"
  [ -n "$SZERVER_PID" ] && INDITOTT="$INDITOTT $SZERVER_PID"
  kill -TERM "$APP_PID" 2>/dev/null || true
  varj 12 mindketto_halott || true
}

# --- 2b. a híd az alapindításon: nincs REDSTRING_PROBA_FAJLOK, ismeretlen tett, alkeret ---------------
mero2b() {
  echo "--- 2b. a híd (felület → app): nincs REDSTRING_PROBA_FAJLOK · ismeretlen tett · rossz üzenet · alkeret"
  if ! varj 10 jelentes_van utana || ! varj 10 jelentes_van alkeret_azonos || ! varj 10 jelentes_van alkeret_masik; then
    hiba "a hamis oldal híd-jelentései 10 mp alatt nem érkeztek meg ($(ls "$MAPPA" 2>/dev/null | tr '\n' ' '))"
    return 0
  fi
  if jelentes_py valasz 'j == {"ok": []}'; then ok "(b) változó nélkül a fájlválasztó válasza üres tömb: $(cat "$MAPPA/jelentes-valasz.json")"; else hiba "(b) változó nélkül nem üres tömb a válasz: $(cat "$MAPPA/jelentes-valasz.json")"; fi
  if jelentes_py ismeretlen '"ok" not in j and "ismeretlen tett" in j.get("hiba", "")'; then
    ok "(c) ismeretlen tett → hiba-válasz: $(cat "$MAPPA/jelentes-ismeretlen.json")"
  else
    hiba "(c) ismeretlen tett nem hiba-választ adott: $(cat "$MAPPA/jelentes-ismeretlen.json")"
  fi
  if jelentes_py rossz '"ok" not in j and j.get("hiba")'; then ok "(c) nem objektum-üzenet → hiba-válasz: $(cat "$MAPPA/jelentes-rossz.json")"; else hiba "(c) a rossz üzenet nem hiba-választ adott: $(cat "$MAPPA/jelentes-rossz.json")"; fi
  if jelentes_py utana 'j == {"ok": []}' && eletben "$APP_PID"; then ok "(c) a hibás hívások után a híd él, az app nem omlott össze"; else hiba "(c) a hibás hívások után a híd/az app nem működik: $(cat "$MAPPA/jelentes-utana.json" 2>/dev/null)"; fi
  local k
  for k in alkeret_azonos alkeret_masik; do
    if jelentes_py "$k" '"ok" not in j and "nem engedélyezett" in j.get("hiba", "")'; then
      ok "az alkeret üzenetét elutasítja ($k): $(cat "$MAPPA/jelentes-$k.json")"
    else
      hiba "az alkeret üzenete nem lett elutasítva ($k): $(cat "$MAPPA/jelentes-$k.json")"
    fi
  done
  rm -f "$MAPPA"/jelentes-*.json
}

# --- 3. a gyerekfolyamat ----------------------------------------------------------
mero3() {
  echo "--- 3. a gyerekfolyamat"
  local gyerekek db parancs szulo figyelo munka kornyezet
  gyerekek="$(gyerek_pid)"
  db="$(printf '%s\n' "$gyerekek" | grep -c . || true)"
  if [ "$db" != "1" ]; then hiba "az appnak pontosan 1 gyereke kellene legyen, van: $db ($gyerekek)"; return 0; fi
  SZERVER_PID="$gyerekek"
  INDITOTT="$INDITOTT $SZERVER_PID"
  ok "a szerver PID-je megvan: $SZERVER_PID"
  szulo="$(ps -o ppid= -p "$SZERVER_PID" 2>/dev/null | tr -d ' ' || true)"
  if [ "$szulo" = "$APP_PID" ]; then ok "a szerver szülője az app ($APP_PID)"; else hiba "a szerver szülője $szulo, nem az app ($APP_PID)"; fi
  parancs="$(ps -o command= -p "$SZERVER_PID" 2>/dev/null || true)"
  case "$parancs" in
    *"--szulo-pid $APP_PID"*"--port $PORT"*|*"--port $PORT"*"--szulo-pid $APP_PID"*)
      ok "a parancssorban: --port $PORT --szulo-pid $APP_PID" ;;
    *) hiba "a szerver parancssora nem a várt: $parancs" ;;
  esac
  figyelo="$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | sort -u | tr '\n' ' ' | sed 's/ $//' || true)"
  if [ "$figyelo" = "$SZERVER_PID" ]; then ok "a porton a gyerek figyel (lsof)"; else hiba "a porton más figyel: '$figyelo' (a gyerek: $SZERVER_PID)"; fi
  munka="$(lsof -nP -a -p "$SZERVER_PID" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' || true)"
  if [ "$munka" = "$REPO" ]; then ok "a gyerek munkakönyvtára a repó"; else hiba "a gyerek munkakönyvtára '$munka', nem '$REPO'"; fi
  kornyezet="$(ps eww -p "$SZERVER_PID" 2>/dev/null || true)"
  case "$kornyezet" in *"PYTHONPATH=$REPO"*) ok "a gyerek környezetében PYTHONPATH=<repó>";; *) hiba "a gyerek környezetében nincs PYTHONPATH=$REPO";; esac
  case "$kornyezet" in *"REDSTRING_MAPPA=$MAPPA"*) ok "a REDSTRING_MAPPA öröklődött a gyerekre";; *) hiba "a REDSTRING_MAPPA nem öröklődött";; esac
  if [ -f "$NAPLO" ] && grep -q 'probaszerver: figyel' "$NAPLO"; then
    ok "a gyerek kimenete a szerver.log-ba kerül (hozzáfűzve, a mappa létrejött)"
  else
    hiba "a gyerek kimenete nem látszik a $NAPLO fájlban"
  fi
}

# --- 4. rendes kilépés --------------------------------------------------------------
mero4() {
  echo "--- 4. rendes kilépés (SIGTERM az appnak)"
  if [ -z "$SZERVER_PID" ] || ! eletben "$SZERVER_PID" || ! eletben "$APP_PID"; then
    hiba "a kilépés-mérés előfeltétele hiányzik (az app vagy a szerver nem él)"; return 0
  fi
  if [ ! -f "$MAPPA/mentve.jelzo" ]; then
    ok "kontroll: a kilépés előtt még nincs mentve-jelzőfájl"
  else
    hiba "a mentve-jelzőfájl már a kilépés előtt megvan — a mérés érvénytelen"
  fi
  local t0 t1 term_elotte
  term_elotte="$(naplo_db 'SIGTERM, leállok')"
  t0="$(ms)"
  kill -TERM "$APP_PID"
  if varj 6 mindketto_halott; then
    t1="$(ms)"
    ok "az app és a szerver PID-je sem él $((t1 - t0)) ms után (határ: 6 mp)"
  else
    hiba "6 mp után valamelyik még él (app: $(eletben "$APP_PID" && echo él || echo halott), szerver: $(eletben "$SZERVER_PID" && echo él || echo halott))"
  fi
  if port_szabad; then ok "a $PORT port szabad"; else hiba "a $PORT port kilépés után is foglalt"; fi
  if [ "$(naplo_db 'SIGTERM, leállok')" -gt "$term_elotte" ]; then
    ok "a szerver naplója szerint az APP küldött neki SIGTERM-et (nem a szülő-figyelés vitte el)"
  else
    hiba "a szerver naplójában nincs új SIGTERM-sor: az app nem állította le a gyerekét"
  fi
  if [ -f "$MAPPA/mentve.jelzo" ]; then
    ok "a mentve-jelzőfájl létrejött: az oldal mentést kapott kilépés előtt"
  else
    hiba "nincs mentve-jelzőfájl: az oldal nem kapott mentést kilépés előtt"
  fi
}

# --- 5. összeomlás ---------------------------------------------------------------------
mero5() {
  echo "--- 5. összeomlás (SIGKILL az appnak → árva-védelem)"
  rm -f "$MAPPA/mentve.jelzo" "$MAPPA/betoltve.jelzo"
  app_indit
  if ! varj 10 egeszseg_ok; then hiba "az újraindított app nem állt fel 10 mp alatt"; return 0; fi
  local gyerekek
  gyerekek="$(gyerek_pid)"
  if [ "$(printf '%s\n' "$gyerekek" | grep -c . || true)" != "1" ]; then hiba "az újraindított appnak nem pontosan 1 gyereke van: $gyerekek"; return 0; fi
  SZERVER_PID="$gyerekek"
  INDITOTT="$INDITOTT $SZERVER_PID"
  if eletben "$SZERVER_PID" && port_nyitva; then ok "kontroll: a kill előtt a szerver él és a port nyitva"; else hiba "a kill előtt a szerver nem él"; return 0; fi
  local t0 t1 szulo_elotte
  szulo_elotte="$(naplo_db 'a szülő megszűnt')"
  t0="$(ms)"
  kill -KILL "$APP_PID"
  if varj 2 app_halott; then ok "az app a SIGKILL után meghalt"; else hiba "az app nem halt meg a SIGKILL-re"; fi
  if varj 5 szerver_halott; then
    t1="$(ms)"
    ok "a szerver magától kilépett $((t1 - t0)) ms után (határ: 5 mp)"
  else
    hiba "a szerver 5 mp után is él (árva)"
  fi
  if varj 2 port_szabad; then ok "a $PORT port szabad"; else hiba "a $PORT port az összeomlás után foglalt"; fi
  if [ "$(naplo_db 'a szülő megszűnt')" -gt "$szulo_elotte" ]; then
    ok "a szerver naplója szerint a szülő megszűnése miatt lépett ki (árva-védelem), nem jelzésre"
  else
    hiba "a szerver naplójában nincs 'a szülő megszűnt' sor: nem az árva-védelem vitte el"
  fi
  if [ ! -f "$MAPPA/mentve.jelzo" ]; then
    ok "a mentve-jelzőfájl NINCS meg: összeomlásnál nincs mentés-út (a 4. mérés jelzője tehát a rendes kilépésé volt)"
  else
    hiba "mentve-jelzőfájl keletkezett összeomlásnál is — a 4. mérés jelzője nem bizonyít"
  fi
}

# --- 6. már futó szerver -----------------------------------------------------------------
mero6() {
  echo "--- 6. már futó szerver (az app nem indít másodikat, és nem állítja le)"
  rm -f "$MAPPA/mentve.jelzo" "$MAPPA/betoltve.jelzo"
  ( export REDSTRING_MAPPA="$MAPPA"; exec python3 "$SZKRIPT_MAPPA/probaszerver.py" --port "$PORT" --idle 60 ) >"$TMP/kezi.log" 2>&1 &
  KEZI_PID=$!
  disown "$KEZI_PID" 2>/dev/null || true
  INDITOTT="$INDITOTT $KEZI_PID"
  if ! varj 5 egeszseg_ok; then hiba "a kézzel indított próbaszerver nem állt fel (kimenet: $(tail -c 300 "$TMP/kezi.log" 2>/dev/null || true))"; return 0; fi
  ok "a kézzel indított próbaszerver fut (pid $KEZI_PID, szülő-PID nélkül)"
  app_indit
  if varj 10 fajl_van "$MAPPA/betoltve.jelzo"; then ok "az app a meglévő szerverről betöltötte az oldalt"; else hiba "az app nem töltötte be az oldalt a meglévő szerverről"; fi
  sleep 0.5
  local gy figyelo
  gy="$(gyerek_pid)"
  if [ -z "$gy" ]; then ok "az app NEM indított gyerekfolyamatot (kontroll: a 3. mérésben a gyerekkereső talált egyet)"; else hiba "az app gyereket indított a már futó szerver mellé: $gy"; fi
  figyelo="$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | sort -u | tr '\n' ' ' | sed 's/ $//' || true)"
  if [ "$figyelo" = "$KEZI_PID" ]; then ok "a porton egyetlen figyelő van: a kézi szerver"; else hiba "a porton más is figyel: '$figyelo' (kézi: $KEZI_PID)"; fi
  ablak_ellenorzes "$APP_PID" "--rejtve (kézi szerver mellett)"
  kill -TERM "$APP_PID"
  if varj 6 app_halott; then ok "az app SIGTERM után kilépett"; else hiba "az app 6 mp alatt nem lépett ki"; fi
  if eletben "$KEZI_PID" && egeszseg_ok; then
    ok "a kézzel indított szerver TOVÁBB fut és válaszol az app kilépése után"
  else
    hiba "az app kilépése leállította a kézzel indított szervert"
  fi
  if [ -f "$MAPPA/mentve.jelzo" ]; then ok "a kilépés ilyenkor is mentést kért az oldaltól"; else hiba "külső szervernél nincs mentve-jelzőfájl"; fi
  if grep -q 'SIGTERM\|a szülő megszűnt' "$TMP/kezi.log" 2>/dev/null; then
    hiba "a kézi szerver naplójában leállítási jel látszik: $(grep 'SIGTERM\|a szülő megszűnt' "$TMP/kezi.log" | head -2 | tr '\n' ' ')"
  else
    ok "a kézi szerver naplójában nincs SIGTERM / szülő-megszűnés sor: az app nem nyúlt hozzá"
  fi
  # takarítás: a kézi szervert a próba állítja le, PID szerint
  megolj_pid "$KEZI_PID"
  if varj 3 port_szabad; then ok "a kézi szerver leállítva, a $PORT port szabad"; else hiba "a $PORT port a kézi szerver leállítása után foglalt"; fi
}

# --- 7. foglalt port ----------------------------------------------------------------------
mero7() {
  echo "--- 7. a port foglalt, de nem a Strings szervere válaszol rajta (hibaoldal, gyerek nélkül)"
  rm -f "$MAPPA/mentve.jelzo" "$MAPPA/betoltve.jelzo"
  ( export REDSTRING_MAPPA="$MAPPA" PROBA_IDEGEN=1; exec python3 "$SZKRIPT_MAPPA/probaszerver.py" --port "$PORT" --idle 60 ) >"$TMP/idegen.log" 2>&1 &
  KEZI_PID=$!
  disown "$KEZI_PID" 2>/dev/null || true
  INDITOTT="$INDITOTT $KEZI_PID"
  if ! varj 5 port_nyitva; then hiba "az idegen szerver nem állt fel (kimenet: $(tail -c 300 "$TMP/idegen.log" 2>/dev/null || true))"; return 0; fi
  case "$(curl -s -m 2 "http://127.0.0.1:$PORT/api/egeszseg" 2>/dev/null || true)" in
    *'"valami-mas"'*) ok "kontroll: a porton idegen szerver válaszol (app: valami-mas)";;
    *) hiba "az idegen szerver nem a várt választ adja"; return 0;;
  esac
  app_indit
  sleep 2     # ennyi idő bőven elég lenne egy (téves) gyerek elindításához és a betöltéshez
  if eletben "$APP_PID"; then ok "az app fut (a hibaoldalt mutatja)"; else hiba "az app idegen szerver mellett kilépett"; fi
  local gy
  gy="$(gyerek_pid)"
  if [ -z "$gy" ]; then ok "az app NEM indított gyerekfolyamatot a foglalt port mellett"; else hiba "az app gyereket indított foglalt portra: $gy"; fi
  if [ ! -f "$MAPPA/betoltve.jelzo" ]; then ok "az app NEM töltötte be az idegen szerver oldalát"; else hiba "az app betöltötte az idegen szerver oldalát"; fi
  kill -TERM "$APP_PID"
  if varj 6 app_halott; then ok "az app SIGTERM után kilépett"; else hiba "az app 6 mp alatt nem lépett ki"; fi
  if eletben "$KEZI_PID" && port_nyitva; then ok "az idegen szerver TOVÁBB fut (az app nem nyúlt hozzá)"; else hiba "az app kilépése leállította az idegen szervert"; fi
  megolj_pid "$KEZI_PID"
  if varj 3 port_szabad; then ok "az idegen szerver leállítva, a $PORT port szabad"; else hiba "a $PORT port az idegen szerver leállítása után foglalt"; fi
}

# --- 8. kilépés makacs szerverrel és lefagyott oldallal --------------------------------------
mero8() {
  echo "--- 8. kilépés makacs szerverrel és soha nem válaszoló mentéssel (időkorlátos út)"
  rm -f "$MAPPA/mentve.jelzo" "$MAPPA/betoltve.jelzo"
  MAKACS_ERTEK=1
  app_indit
  MAKACS_ERTEK=0
  if ! varj 10 egeszseg_ok; then hiba "a makacs szerverrel indított app nem állt fel 10 mp alatt"; return 0; fi
  if ! varj 10 fajl_van "$MAPPA/betoltve.jelzo"; then hiba "a webnézet nem töltött be makacs szerverrel"; return 0; fi
  local gyerekek
  gyerekek="$(gyerek_pid)"
  if [ "$(printf '%s\n' "$gyerekek" | grep -c . || true)" != "1" ]; then hiba "a makacs mérésben az appnak nem pontosan 1 gyereke van: $gyerekek"; return 0; fi
  SZERVER_PID="$gyerekek"
  INDITOTT="$INDITOTT $SZERVER_PID"
  local makacs_elotte t0 t1 eltelt sikertelen_elotte
  sikertelen_elotte="$(app_db 'kilépés: a mentés nem sikerült')"
  makacs_elotte="$(naplo_db 'makacs vagyok')"
  t0="$(ms)"
  kill -TERM "$APP_PID"
  if varj 12 mindketto_halott; then
    t1="$(ms)"
    eltelt=$((t1 - t0))
    ok "az app és a szerver PID-je sem él $eltelt ms után (határ: 12 mp)"
    # alsó korlát = pozitív kontroll: a két várakozás (5 mp oldal-mentés + 2 mp SIGTERM-türelem) tényleg lefutott
    if [ "$eltelt" -ge 6800 ]; then
      ok "a kilépés ≥ 6,8 mp: a mentés-időkorlát (5 mp) és a SIGTERM-türelem (2 mp) valóban lejárt, nem kerülte meg semmi"
    else
      hiba "a kilépés csak $eltelt ms: a makacs út nem futott végig (a mérés nem bizonyít)"
    fi
  else
    hiba "12 mp után valamelyik még él (app: $(eletben "$APP_PID" && echo él || echo halott), szerver: $(eletben "$SZERVER_PID" && echo él || echo halott))"
  fi
  if [ "$(naplo_db 'makacs vagyok')" -gt "$makacs_elotte" ]; then
    ok "a makacs szerver megkapta a SIGTERM-et és figyelmen kívül hagyta — tehát a SIGKILL vitte el"
  else
    hiba "a makacs szerver naplójában nincs 'makacs vagyok' sor: nem kapott SIGTERM-et"
  fi
  if [ ! -f "$MAPPA/mentve.jelzo" ]; then
    ok "kontroll: a mentés nem fejeződött be (nincs jelzőfájl), a kilépés mégis lezajlott"
  else
    hiba "a mentve-jelzőfájl megvan: a mentés mégis válaszolt — a lefagyott oldal nincs mérve"
  fi
  if varj 2 port_szabad; then ok "a $PORT port szabad"; else hiba "a $PORT port a makacs kilépés után foglalt"; fi
  if [ "$(app_db 'kilépés: a mentés nem sikerült')" -gt "$sikertelen_elotte" ]; then
    ok "az időtúllépett mentés (soha nem válaszoló oldal) naplósort kapott: nem lépett ki némán"
  else
    hiba "az időtúllépett mentés után nincs 'kilépés: a mentés nem sikerült' sor az app kimenetén"
  fi
}

# --- 8b. lassú mentés: az app megvárja -------------------------------------------------------
mero8b() {
  echo "--- 8b. az oldal mentése 2,5 mp-ig tart, aztán true (az app megvárja, csak utána állítja le a szervert)"
  rm -f "$MAPPA/mentve.jelzo" "$MAPPA/betoltve.jelzo" "$MAPPA/sigterm.jelzo"
  MENTES_ERTEK=lassu
  app_indit
  MENTES_ERTEK=ok
  if ! varj 10 fajl_van "$MAPPA/betoltve.jelzo"; then hiba "a lassú-mentéses app nem töltötte be az oldalt"; return 0; fi
  local gyerekek t0 t1 eltelt sikertelen_elotte
  gyerekek="$(gyerek_pid)"
  if [ "$(printf '%s\n' "$gyerekek" | grep -c . || true)" != "1" ]; then hiba "a lassú-mentéses appnak nem pontosan 1 gyereke van: $gyerekek"; return 0; fi
  SZERVER_PID="$gyerekek"
  INDITOTT="$INDITOTT $SZERVER_PID"
  sikertelen_elotte="$(app_db 'kilépés: a mentés nem sikerült')"
  t0="$(ms)"
  kill -TERM "$APP_PID"
  if varj 12 mindketto_halott; then
    t1="$(ms)"; eltelt=$((t1 - t0))
    ok "az app és a szerver PID-je sem él $eltelt ms után (határ: 12 mp)"
    if [ "$eltelt" -ge 2400 ]; then
      ok "a kilépés ≥ 2,4 mp: az app valóban megvárta a lassú mentést (pozitív kontroll)"
    else
      hiba "a kilépés csak $eltelt ms: a lassú mentés nem futott végig (a mérés nem bizonyít)"
    fi
  else
    hiba "12 mp után valamelyik még él (app: $(eletben "$APP_PID" && echo él || echo halott), szerver: $(eletben "$SZERVER_PID" && echo él || echo halott))"
  fi
  if [ -f "$MAPPA/mentve.jelzo" ] && [ -f "$MAPPA/sigterm.jelzo" ]; then
    if awk -v a="$(cat "$MAPPA/mentve.jelzo")" -v b="$(cat "$MAPPA/sigterm.jelzo")" 'BEGIN { exit !(a < b) }'; then
      ok "a mentés jele (mentve.jelzo) a szerver leállítása (SIGTERM) ELŐTT megvolt"
    else
      hiba "a mentés jele nem előzte meg a szerver leállítását (mentve $(cat "$MAPPA/mentve.jelzo"), sigterm $(cat "$MAPPA/sigterm.jelzo"))"
    fi
  else
    hiba "hiányzik a mentve.jelzo ($( [ -f "$MAPPA/mentve.jelzo" ] && echo van || echo nincs )) vagy a sigterm.jelzo ($( [ -f "$MAPPA/sigterm.jelzo" ] && echo van || echo nincs )): a lassú mentést az app nem várta meg"
  fi
  if [ "$(app_db 'kilépés: a mentés nem sikerült')" -eq "$sikertelen_elotte" ]; then
    ok "sikeres mentésnél nincs 'a mentés nem sikerült' sor"
  else
    hiba "sikeres (lassú) mentésnél is megjelent a 'a mentés nem sikerült' sor"
  fi
  if varj 2 port_szabad; then ok "a $PORT port szabad"; else hiba "a $PORT port a lassú kilépés után foglalt"; fi
}

# --- 8c. sikertelen mentés (false): naplósor, kilépés, nincs árva -----------------------------------
mero8c() {
  echo "--- 8c. az oldal mentése false-t ad (rejtett módban: naplósor + kilépés, nem marad folyamat)"
  rm -f "$MAPPA/mentve.jelzo" "$MAPPA/betoltve.jelzo" "$MAPPA/sigterm.jelzo"
  MENTES_ERTEK=false
  app_indit
  MENTES_ERTEK=ok
  if ! varj 10 fajl_van "$MAPPA/betoltve.jelzo"; then hiba "a false-mentéses app nem töltötte be az oldalt"; return 0; fi
  local gyerekek t0 t1 sikertelen_elotte
  gyerekek="$(gyerek_pid)"
  if [ "$(printf '%s\n' "$gyerekek" | grep -c . || true)" != "1" ]; then hiba "a false-mentéses appnak nem pontosan 1 gyereke van: $gyerekek"; return 0; fi
  SZERVER_PID="$gyerekek"
  INDITOTT="$INDITOTT $SZERVER_PID"
  sikertelen_elotte="$(app_db 'kilépés: a mentés nem sikerült')"
  t0="$(ms)"
  kill -TERM "$APP_PID"
  if varj 12 mindketto_halott; then
    t1="$(ms)"
    ok "az app és a szerver PID-je sem él $((t1 - t0)) ms után (határ: 12 mp): nincs árva folyamat"
  else
    hiba "12 mp után valamelyik még él (app: $(eletben "$APP_PID" && echo él || echo halott), szerver: $(eletben "$SZERVER_PID" && echo él || echo halott))"
  fi
  if [ "$(app_db 'kilépés: a mentés nem sikerült')" -gt "$sikertelen_elotte" ]; then
    ok "az app kimenetén megjelent: 'kilépés: a mentés nem sikerült'"
  else
    hiba "nincs 'kilépés: a mentés nem sikerült' sor az app kimenetén (az app némán lépett ki)"
  fi
  if [ ! -f "$MAPPA/mentve.jelzo" ]; then ok "kontroll: a mentés tényleg nem történt meg (nincs mentve.jelzo)"; else hiba "a mentve.jelzo megvan: a false-mentés mégis mentett"; fi
  if varj 2 port_szabad; then ok "a $PORT port szabad"; else hiba "a $PORT port a sikertelen mentésű kilépés után foglalt"; fi
}

# --- 8d. a híd valódi útja: fájlválasztó-válasz és próba-ejtés ---------------------------------------
mero8d() {
  echo "--- 8d. híd: REDSTRING_PROBA_FAJLOK két úttal · próba-ejtés (a valódi performDragOperation, hamis húzás-információval)"
  rm -f "$MAPPA"/jelentes-*.json "$MAPPA/betoltve.jelzo"
  local gyoker fa fb
  gyoker="$(printf '%s' "$TMP" | sed 's#//*#/#g')/ejtés minta"   # a TMPDIR záró „/” miatti dupla perjel nélkül (a vágólap normalizálja)
  mkdir -p "$gyoker/mappa"
  fa="$gyoker/á b.txt"; fb="$gyoker/mappa"
  : > "$fa"
  FAJLOK_ERTEK="$fa:$fb"
  EJTES_ERTEK="100,50:$fa:$fb"
  local ejtes_elotte
  ejtes_elotte="$(app_db 'próba-ejtés: performDragOperation → true')"
  app_indit
  FAJLOK_ERTEK=""; EJTES_ERTEK=""
  if ! varj 10 fajl_van "$MAPPA/betoltve.jelzo" || ! varj 10 jelentes_van utana || ! varj 10 jelentes_van ejtes; then
    hiba "a híd-jelentések 10 mp alatt nem érkeztek meg ($(ls "$MAPPA" 2>/dev/null | tr '\n' ' ')) · app kimenet: $(tail -c 300 "$TMP/app.out")"
    app_tisztan_leall
    return 0
  fi
  if python3 -I - "$MAPPA/jelentes-valasz.json" "$fa" "$fb" <<'PY'
import json, sys
j = json.load(open(sys.argv[1], encoding="utf-8"))
sys.exit(0 if j == {"ok": [sys.argv[2], sys.argv[3]]} else 1)
PY
  then ok "(a) REDSTRING_PROBA_FAJLOK két úttal → az oldal pontosan ezt a két utat kapta vissza (szóköz és ékezet is épen)"
  else hiba "(a) az oldal nem a két várt utat kapta: $(cat "$MAPPA/jelentes-valasz.json")"; fi
  if python3 -I - "$MAPPA/jelentes-egy.json" "$fa" <<'PY'
import json, sys
j = json.load(open(sys.argv[1], encoding="utf-8"))
sys.exit(0 if j == {"ok": [sys.argv[2]]} else 1)
PY
  then ok "tobb:false → legfeljebb egy út jön vissza"
  else hiba "tobb:false mellett nem egy út jött: $(cat "$MAPPA/jelentes-egy.json")"; fi
  if python3 -I - "$MAPPA/jelentes-utana.json" "$fa" "$fb" <<'PY'
import json, sys
j = json.load(open(sys.argv[1], encoding="utf-8"))
sys.exit(0 if j == {"ok": [sys.argv[2], sys.argv[3]]} else 1)
PY
  then ok "az ismeretlen tett és a rossz üzenet után a híd ugyanazt adja (az app nem omlott össze)"
  else hiba "a hibás hívások után a híd válasza megváltozott: $(cat "$MAPPA/jelentes-utana.json")"; fi
  if [ "$(app_db 'próba-ejtés: performDragOperation → true')" -gt "$ejtes_elotte" ]; then
    ok "próba-ejtés: a performDragOperation true-t adott (az app átvette az ejtést)"
  else
    hiba "próba-ejtés: nincs 'performDragOperation → true' sor az app kimenetén"
  fi
  if python3 -I - "$MAPPA/jelentes-ejtes.json" "$fa" "$fb" <<'PY'
import json, sys
j = json.load(open(sys.argv[1], encoding="utf-8"))
sys.exit(0 if j["utak"] == [sys.argv[2], sys.argv[3]] else 1)
PY
  then ok "ejtés: a window.redstring.ejtes pontosan a két ejtett utat kapta (fájl + mappa)"
  else hiba "ejtés: az oldal nem a két ejtett utat kapta: $(cat "$MAPPA/jelentes-ejtes.json")"; fi
  if jelentes_py ejtes 'abs(j["x"] - 100) < 0.5 and abs(j["y"] - 50) < 0.5'; then
    ok "ejtés: x=100, y=50 — a webnézet bal FELSŐ sarkától (a húzás ablak-koordinátában 100, magasság-50 volt: a tengely megfordítva)"
  else
    hiba "ejtés: rossz koordináta: $(cat "$MAPPA/jelentes-ejtes.json") (várt: x=100, y=50)"
  fi
  app_tisztan_leall
  if mindketto_halott; then ok "a híd-próba appja és szervere leállt"; else hiba "a híd-próba appja vagy szervere nem állt le"; fi

  # nem fájl-húzás (link / szöveg): a webé marad
  rm -f "$MAPPA/betoltve.jelzo"
  EJTES_ERTEK="szoveg"
  app_indit
  EJTES_ERTEK=""
  if varj 10 fajl_van "$MAPPA/betoltve.jelzo" && varj 5 grep -q 'próba-ejtés: nem fájl-húzás → fajlUtak = nil' "$TMP/app.out"; then
    ok "nem fájl-húzás (http link + szöveg): a fajlUtak nil → az ejtés a webé marad"
  else
    hiba "a nem fájl-húzás döntése nem látszik az app kimenetén: $(tail -c 300 "$TMP/app.out")"
  fi
  app_tisztan_leall
}

# --- 8e. ⌘A: a menü-akció a felületet kérdezi, és csak ha az nem kezelte, esik vissza a natív selectAll:-ra ----------
mk_sor() { grep 'próba-mindkijelöl: ág=' "$TMP/app.out" 2>/dev/null | tail -1 || true; }   # a legutóbbi eredménysor
mk_kesz() { [ "$(grep -c 'próba-mindkijelöl: ág=' "$TMP/app.out" 2>/dev/null || true)" -gt "$MK_ELOTTE" ]; }
mero8e() {
  echo "--- 8e. ⌘A (Mindet kijelöl): igaz → a felület kezeli · hamis / hiba / nincs függvény → visszaesés a natív selectAll:-ra"
  local mod sor irany
  for mod in igaz hamis hiba nincs; do
    rm -f "$MAPPA"/jelentes-*.json "$MAPPA/betoltve.jelzo"
    MK_ELOTTE="$(grep -c 'próba-mindkijelöl: ág=' "$TMP/app.out" 2>/dev/null || true)"
    MK_HOOK=1; MK_OLDAL="$mod"
    app_indit
    MK_HOOK=""; MK_OLDAL=nincs
    if ! varj 12 mk_kesz; then
      hiba "[$mod] a ⌘A-próba eredménysora 12 mp alatt nem jött meg: $(tail -c 300 "$TMP/app.out")"
      app_tisztan_leall
      continue
    fi
    sor="$(mk_sor)"
    irany="$(printf '%s' "$sor" | sed -E 's/.*ág=([^ ]+).*/\1/')"
    case "$mod" in
      igaz)
        if grep -q 'próba-mindkijelöl: menüpont=Mindet kijelöl akció=mindKijelol:$' "$TMP/app.out"; then
          ok "[igaz] a ⌘A menüpont a saját mindKijelol: akcióra van kötve (nem a natív selectAll:-ra), és a menüpont akciójával futott a mérés"
        else hiba "[igaz] a menüpont bekötése nem a várt: $(grep 'menüpont=' "$TMP/app.out" | tail -1)"; fi
        if [ "$irany" = "felület" ] && varj 3 jelentes_van mindkijelol; then
          ok "[igaz] a felület kezelte: a menü-akció meghívta a window.redstring.mindKijelol()-t, nincs visszaesés"
        else hiba "[igaz] rossz ág ($irany) vagy a híváshoz nincs jelentés: $sor"; fi
        if printf '%s' "$sor" | grep -q '"sz":0'; then ok "[igaz] a natív szöveg-kijelölés nem futott (kijelölt szöveg: 0 karakter)"
        else hiba "[igaz] a natív selectAll: is lefutott: $sor"; fi ;;
      *)
        if [ "$irany" = "visszaesés" ]; then ok "[$mod] a visszaesés ága futott"; else hiba "[$mod] nem esett vissza (ág=$irany): $sor"; fi
        if printf '%s' "$sor" | grep -Eq '"sz":[1-9]'; then ok "[$mod] a natív selectAll: tényleg kijelölte a webnézet szövegét"
        else hiba "[$mod] a visszaesés után nincs kijelölt szöveg: $sor"; fi ;;
    esac
    app_tisztan_leall
  done
}

# --- 8f. ⌘A: ha MÁSIK ablak a kulcsablak, a felület nem kap szót ---------------------------
mero8f() {
  echo "--- 8f. ⌘A, másik ablak / csatolt lap a kulcsablak → a felület nem kérdezett, a selectAll: a kulcsablak mezőjére megy"
  local mod sor
  # (1) a döntő feltétel három (négy) esete közvetlenül
  rm -f "$MAPPA"/jelentes-*.json "$MAPPA/betoltve.jelzo"
  MK_ELOTTE="$(grep -c 'próba-mindkijelöl: ág=' "$TMP/app.out" 2>/dev/null || true)"
  MK_HOOK=dontes; MK_OLDAL=igaz; app_indit; MK_HOOK=""; MK_OLDAL=nincs
  if varj 12 mk_kesz && grep -q 'döntés nincs-kulcs=true fő-kulcs=true másik-kulcs=false fő-lappal=false' "$TMP/app.out"; then
    ok "[döntés] nincs kulcsablak → felület · a fő ablak a kulcs → felület · másik ablak → NEM · a fő ablak csatolt lapja → NEM"
  else hiba "[döntés] a döntő feltétel nem a várt: $(grep 'döntés' "$TMP/app.out" | tail -1)"; fi
  app_tisztan_leall
  # (2) valódi menü-akció, képernyőn kívüli átlátszó segédablak a kulcsablak
  rm -f "$MAPPA"/jelentes-*.json "$MAPPA/betoltve.jelzo"
  MK_ELOTTE="$(grep -c 'próba-mindkijelöl: ág=' "$TMP/app.out" 2>/dev/null || true)"
  MK_HOOK=masik; MK_OLDAL=igaz; app_indit; MK_HOOK=""; MK_OLDAL=nincs
  if ! varj 12 mk_kesz; then
    hiba "[másik ablak] az eredménysor 12 mp alatt nem jött meg: $(tail -c 300 "$TMP/app.out")"
    app_tisztan_leall; return
  fi
  sor="$(mk_sor)"
  if grep -q 'segédablak valódi-kulcs=' "$TMP/app.out"; then ok "[másik ablak] a segédablak a próba kulcsablaka (a valódi kulcsállapot rejtett módban nem állítható elő — jelentve)"
  else hiba "[másik ablak] a segédablak nem lett kulcsablak: $(grep 'segédablak' "$TMP/app.out" | tail -1)"; fi
  if printf '%s' "$sor" | grep -q 'ág=másik ablak'; then ok "[másik ablak] az ág: másik ablak"; else hiba "[másik ablak] rossz ág: $sor"; fi
  if ! varj 1 jelentes_van mindkijelol; then ok "[másik ablak] a felület mindKijelol JS-e meg sem hívódott"
  else hiba "[másik ablak] a felület mégis meghívódott"; fi
  if printf '%s' "$sor" | grep -q '"kk":0' && printf '%s' "$sor" | grep -q '"tk":0' && printf '%s' "$sor" | grep -q '"sz":0'; then
    ok "[másik ablak] a felület kijelölése nem változott (kártya 0, tű 0, szöveg 0)"
  else hiba "[másik ablak] a felület kijelölése változott: $sor"; fi
  if printf '%s' "$sor" | grep -Eq 'mező=[1-9]'; then ok "[másik ablak] a selectAll: a segédablak mezőjére ment (mező-kijelölés > 0)"
  else hiba "[másik ablak] a segédablak mezője nem lett kijelölve: $sor"; fi
  app_tisztan_leall
}

# --- 9. a valódi környezet érintetlen ----------------------------------------------------
mero9() {
  echo "--- 9. a valódi környezet érintetlen (~/RedString, ~/Library/…/$AZON, ~/Library/Logs/RedString)"
  kornyezet_digest > "$TMP/utana.txt"
  if cmp -s "$TMP/elotte.txt" "$TMP/utana.txt"; then
    ok "a vizsgált valódi mappák/fájlok a próba előtt és után azonosak"
  else
    hiba "a valódi környezet megváltozott: $(diff "$TMP/elotte.txt" "$TMP/utana.txt" | tr '\n' ' ')"
  fi
}

# --- 10-12. önálló bundle, @arch, hiányzó Python ------------------------------------------------
# A próba a repóról ideiglenes MÁSOLATOT készít, ebből építi az --onallo bundle-t, a másolatot törli, és csak aztán indít:
# így ami elindul, az a bundle-ból fut (a repó útja nem létezik). Az app NEM kap REDSTRING_REPO / REDSTRING_SZERVER felülírást.
ON_APP=""
onallo_epit() {
  [ -n "$ON_APP" ] && return 0
  local masolat="$TMP/repomasolat" ki="$TMP/onallo-ki"
  mkdir -p "$masolat"
  local x
  for x in redstring web bin app VERSION; do
    [ -e "$REPO/$x" ] && ditto "$REPO/$x" "$masolat/$x"
  done
  # a bundle a skillt, a LICENSE-et és az uninstall.sh-t a repó (vagy a publikus fa) gyökeréből / kiadas/publikus/ alól veszi
  mkdir -p "$masolat/kiadas/publikus"
  for x in skills LICENSE uninstall.sh; do
    [ -e "$REPO/kiadas/publikus/$x" ] && ditto "$REPO/kiadas/publikus/$x" "$masolat/kiadas/publikus/$x"
    [ -e "$REPO/$x" ] && ditto "$REPO/$x" "$masolat/$x"
  done
  find "$masolat" -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
  # PROBA_PYTHON: kicsomagolt python-build-standalone fák (`python/`) ":"-tal elválasztva — a próba-bundle beépített Pythont kap
  local py=() p IFS_MENT="$IFS"
  IFS=:; for p in ${PROBA_PYTHON:-}; do py+=(--python "$p"); done; IFS="$IFS_MENT"
  if "$masolat/app/epit.sh" --repo "$masolat" --onallo --azonosito proba.redstrings.onallo ${py[@]+"${py[@]}"} --ki "$ki" >"$TMP/onallo-epit.log" 2>&1; then
    ON_APP="$ki/Strings.app"
  fi
  rm -rf "$masolat"
  [ ! -e "$masolat" ]
}

onallo_indit() {   # onallo_indit <app> <env-felülírás nélkül>: a REPO-t és a SZERVERT NEM adjuk át
  ( export HOME="$HAZI" REDSTRING_PORT="$PORT" REDSTRING_MAPPA="$MAPPA" REDSTRING_NAPLOMAPPA="$NAPLOMAPPA"
    unset REDSTRING_REPO REDSTRING_SZERVER
    exec "$1/Contents/MacOS/Strings" --rejtve ) >>"$TMP/app.out" 2>&1 &
  APP_PID=$!
  disown "$APP_PID" 2>/dev/null || true
  INDITOTT="$INDITOTT $APP_PID"
}

mero10() {
  echo "--- 10. önálló bundle: a repó nélkül is indul (a repót a próba ideiglenes másolatból építette, a másolat törölve)"
  if ! onallo_epit; then hiba "az --onallo építés elbukott: $(tail -c 300 "$TMP/onallo-epit.log" 2>/dev/null || true)"; return 0; fi
  ok "az --onallo bundle megépült a másolatból, a másolat törölve"
  local r="$ON_APP/Contents/Resources" kep
  if [ -d "$r/app/redstring" ] && [ -d "$r/app/web" ] && [ -f "$r/app/VERSION" ]; then ok "a bundle tartalmazza: app/redstring, app/web, app/VERSION"; else hiba "az önálló bundle-ből hiányzik a redstring/web/VERSION"; fi
  if python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d["repo"]=="@bundle/app"' "$r/beallitas.json" 2>/dev/null; then ok "beallitas.json: repo = @bundle/app"; else hiba "beallitas.json: a repo nem @bundle/app"; fi
  kep="$(plutil -extract CFBundleIdentifier raw -o - "$ON_APP/Contents/Info.plist" 2>/dev/null || true)"
  if [ "$kep" = "proba.redstrings.onallo" ]; then ok "az --azonosito az Info.plist-be került ($kep)"; else hiba "az Info.plist azonosítója: '$kep'"; fi
  if codesign --verify --deep --strict "$ON_APP" >/dev/null 2>&1; then ok "az önálló bundle codesign --verify --deep --strict rc=0"; else hiba "az önálló bundle aláírása nem érvényes"; fi
  rm -f "$MAPPA/betoltve.jelzo"
  if port_nyitva; then hiba "a $PORT port indítás előtt foglalt"; return 0; fi
  onallo_indit "$ON_APP"
  if varj 15 egeszseg_ok; then ok "az önálló bundle elindult, /api/egeszseg 200 (repó nélkül)"; else hiba "az önálló bundle nem indult: $(tail -c 400 "$TMP/app.out" 2>/dev/null || true)"; fi
  local gy
  gy="$(gyerek_pid | head -1)"
  if [ -n "$gy" ] && ps -o command= -p "$gy" 2>/dev/null | grep -q -- "-m redstring.szerver"; then ok "a szervert az app indította (-m redstring.szerver, pid $gy)"; else hiba "nincs app-gyerek szerver-folyamat"; fi
  if [ -n "$gy" ] && lsof -a -p "$gy" -d cwd -Fn 2>/dev/null | grep -q "^n$(cd "$r/app" && pwd -P)\$"; then ok "a szerver munkamappája a bundle app/ mappája"; else hiba "a szerver munkamappája nem a bundle app/ mappája"; fi
  app_tisztan_leall
}

mero13() {
  echo "--- 13. lassú claude (9 s) mellett is indul az app: az /api/egeszseg nem várja meg"
  if [ -z "$ON_APP" ]; then hiba "nincs önálló bundle (a 10. mérés nem épített)"; return 0; fi
  mkdir -p "$HAZI/.local/bin"
  printf '%s\n' '#!/bin/sh' 'sleep 9' 'echo "{\"loggedIn\": true}"' > "$HAZI/.local/bin/claude"
  chmod 755 "$HAZI/.local/bin/claude"
  local elotte; elotte="$(grep -c 'próba-hibaoldal: A szerver nem indult el' "$TMP/app.out" 2>/dev/null || true)"
  rm -f "$MAPPA/betoltve.jelzo"
  if port_nyitva; then hiba "a $PORT port indítás előtt foglalt"; return 0; fi
  onallo_indit "$ON_APP"
  if varj 8 egeszseg_ok; then ok "az app lassú claude mellett is elindult (/api/egeszseg 200, 1 s-os próbával)"; else hiba "lassú claude mellett nem indult: $(tail -c 300 "$TMP/app.out" 2>/dev/null || true)"; fi
  local t; t="$(curl -s -m 3 -o /dev/null -w '%{time_total}' "http://127.0.0.1:$PORT/api/egeszseg" 2>/dev/null || echo 99)"
  if python3 -c 'import sys; sys.exit(0 if float(sys.argv[1]) < 1.0 else 1)' "$t"; then ok "az /api/egeszseg válaszideje $t s (< 1 s) a 9 s-os claude alatt"; else hiba "az /api/egeszseg lassú: $t s"; fi
  if curl -s -m 2 "http://127.0.0.1:$PORT/api/egeszseg" | grep -q '"kutatas_allapot": "ellenorzes"'; then ok "az állapot: ellenorzes (a háttérszál még fut)"; else hiba "nem 'ellenorzes' az állapot"; fi
  local utana; utana="$(grep -c 'próba-hibaoldal: A szerver nem indult el' "$TMP/app.out" 2>/dev/null || true)"
  if [ "$elotte" = "$utana" ]; then ok "nincs hamis „A szerver nem indult el” hibaoldal"; else hiba "hamis hibaoldal jelent meg"; fi
  app_tisztan_leall
  rm -f "$HAZI/.local/bin/claude"
}

# --- 14. másik felhasználó szervere (uid) ------------------------------------------
mero14() {
  echo "--- 14. a porton MÁSIK felhasználó (más uid) Strings-szervere ül: nem a sajátom (hibaoldal, gyerek nélkül)"
  rm -f "$MAPPA/mentve.jelzo" "$MAPPA/betoltve.jelzo"
  ( export REDSTRING_MAPPA="$MAPPA" PROBA_UID_ELTOLAS=1; exec python3 "$SZKRIPT_MAPPA/probaszerver.py" --port "$PORT" --idle 60 ) >"$TMP/masuid.log" 2>&1 &
  KEZI_PID=$!
  disown "$KEZI_PID" 2>/dev/null || true
  INDITOTT="$INDITOTT $KEZI_PID"
  if ! varj 5 port_nyitva; then hiba "a másik-uid szerver nem állt fel (kimenet: $(tail -c 300 "$TMP/masuid.log" 2>/dev/null || true))"; return 0; fi
  if curl -s -m 2 "http://127.0.0.1:$PORT/api/egeszseg" | grep -q "\"uid\": $(( $(id -u) + 1 ))"; then ok "kontroll: a porton red-string app válaszol, de uid=$(( $(id -u) + 1 )) (az enyém: $(id -u))"; else hiba "a másik-uid szerver nem a várt uid-t adja"; return 0; fi
  local elotte; elotte="$(app_db 'MÁSIK felhasználó')"
  app_indit
  sleep 2
  if eletben "$APP_PID"; then ok "az app fut (a hibaoldalt mutatja)"; else hiba "az app másik-uid szerver mellett kilépett"; fi
  if [ "$(app_db 'MÁSIK felhasználó')" -gt "$elotte" ]; then ok "a hibaoldal a másik felhasználó szerverét nevezi meg"; else hiba "nincs „MÁSIK felhasználó” hibaoldal: $(tail -c 300 "$TMP/app.out" 2>/dev/null || true)"; fi
  if [ -z "$(gyerek_pid)" ]; then ok "az app NEM indított gyerekfolyamatot"; else hiba "az app gyereket indított másik felhasználó szervere mellé"; fi
  if [ ! -f "$MAPPA/betoltve.jelzo" ]; then ok "az app NEM töltötte be a másik felhasználó oldalát"; else hiba "az app betöltötte a másik felhasználó szerverének oldalát"; fi
  kill -TERM "$APP_PID" 2>/dev/null || true
  varj 6 app_halott || hiba "az app nem lépett ki"
  megolj_pid "$KEZI_PID"
  varj 3 port_szabad || hiba "a $PORT port foglalt maradt"
}

# --- 15. felhasználónkénti port (a publikus build) ----------------------------------
mero15() {
  echo "--- 15. port_felhasznalonkent: a port 8896 + uid % 1000 (a belső build változatlanul 8896)"
  if [ -z "$ON_APP" ]; then hiba "nincs önálló bundle (a 10. mérés nem épített)"; return 0; fi
  local r="$ON_APP/Contents/Resources" uid; uid="$(id -u)"
  if python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d["port"]==8896 and d["port_felhasznalonkent"] is False' "$r/beallitas.json" 2>/dev/null; then ok "a belső (alap) build beallitas.json: port 8896, port_felhasznalonkent=false — változatlan"; else hiba "a belső build beallitas.json eltér"; fi
  cp "$r/beallitas.json" "$TMP/beallitas.eredeti"
  python3 - "$r/beallitas.json" "$(( PORT - uid % 1000 ))" <<'PY'
import json, sys
p, alap = sys.argv[1], int(sys.argv[2])
d = json.load(open(p)); d["port"] = alap; d["port_felhasznalonkent"] = True
json.dump(d, open(p, "w"))
PY
  rm -f "$MAPPA/betoltve.jelzo"
  if port_nyitva; then hiba "a $PORT port indítás előtt foglalt"; cp "$TMP/beallitas.eredeti" "$r/beallitas.json"; return 0; fi
  ( export HOME="$HAZI" REDSTRING_MAPPA="$MAPPA" REDSTRING_NAPLOMAPPA="$NAPLOMAPPA"
    unset REDSTRING_PORT REDSTRING_REPO REDSTRING_SZERVER
    exec "$ON_APP/Contents/MacOS/Strings" --rejtve ) >>"$TMP/app.out" 2>&1 &
  APP_PID=$!; disown "$APP_PID" 2>/dev/null || true; INDITOTT="$INDITOTT $APP_PID"
  if varj 15 egeszseg_ok; then ok "REDSTRING_PORT nélkül az app a (alap + uid % 1000) = $PORT porton indította a szervert"; else hiba "a felhasználónkénti porton nem indult a szerver: $(tail -c 300 "$TMP/app.out" 2>/dev/null || true)"; fi
  # kulcs nélkül (süti nélkül) csak a minimum; az uid a kulcsból származó sütivel jár
  if curl -s -m 2 "http://127.0.0.1:$PORT/api/egeszseg" | grep -q '^{"app": "red-string"}$'; then ok "süti nélkül az egészség-válasz csak a minimum ({\"app\": \"red-string\"})"; else hiba "süti nélkül az egészség-válasz többet ad a minimumnál"; fi
  KULCS_F="$HAZI/Library/Application Support/Strings/kulcs"
  SUTI="$(printf %s strings-suti-v1 | openssl dgst -sha256 -hmac "$(tr -d '\n\r\t ' < "$KULCS_F" 2>/dev/null)" | sed 's/.*= *//')"
  if curl -s -m 2 -H "Cookie: strings_kulcs=$SUTI" "http://127.0.0.1:$PORT/api/egeszseg" | grep -q "\"uid\": $uid"; then ok "a szerver a saját uid-ját ($uid) jelzi (a kulcsból származó sütivel)"; else hiba "az egészség-válasz uid-ja nem az enyém (sütivel)"; fi
  app_tisztan_leall
  cp "$TMP/beallitas.eredeti" "$r/beallitas.json"
}

# --- 16. Python verzió-ellenőrzés + bytecode-tilalom --------------------------------
beall_python() {   # beall_python <python-út>…: a bundle beallitas.json "python" listája
  local r="$ON_APP/Contents/Resources"
  python3 - "$r/beallitas.json" "$@" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["python"] = sys.argv[2:]
json.dump(d, open(sys.argv[1], "w"))
PY
}

mero16() {
  echo "--- 16. a túl régi Python kimarad (≥ 3.9 kell); minden Pythonnál PYTHONDONTWRITEBYTECODE (nincs __pycache__ a bundle-ben)"
  if [ -z "$ON_APP" ]; then hiba "nincs önálló bundle (a 10. mérés nem épített)"; return 0; fi
  local r="$ON_APP/Contents/Resources" regi="$TMP/regi-python/python3" jelzo="$TMP/regi-hivva" valos
  valos="$(command -v python3)"
  mkdir -p "$TMP/regi-python"; rm -f "$jelzo"
  # hamis „3.8”: a verzió-ellenőrzésre (-c) 1-gyel tér vissza, minden mást jelez és elutasít
  printf '#!/bin/sh\nif [ "$1" = "-c" ]; then exit 1; fi\necho hivva > "%s"\nexit 1\n' "$jelzo" > "$regi"
  chmod 755 "$regi"
  find "$r/app" -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
  # 16a: [régi, valódi] → a valódi indít, a régit szerverként nem hívta
  beall_python "$regi" "$valos"
  rm -f "$MAPPA/betoltve.jelzo"
  if port_nyitva; then hiba "a $PORT port indítás előtt foglalt"; return 0; fi
  onallo_indit "$ON_APP"
  if varj 15 egeszseg_ok; then ok "[régi, valódi] lista: a szerver a valódi Pythonnal elindult"; else hiba "a régi Python mögül nem indult a szerver: $(tail -c 300 "$TMP/app.out" 2>/dev/null || true)"; fi
  if [ ! -f "$jelzo" ]; then ok "a túl régi Pythont szerverként nem indította el"; else hiba "a túl régi Pythont is elindította"; fi
  app_tisztan_leall
  if [ -z "$(find "$r/app" -name __pycache__ 2>/dev/null | head -1)" ]; then ok "nem-beépített Pythonnál sincs __pycache__ a bundle-ben (PYTHONDONTWRITEBYTECODE)"; else hiba "__pycache__ keletkezett a bundle-ben: $(find "$r/app" -name __pycache__ | head -2 | tr '\n' ' ')"; fi
  # 16b: csak a régi → hibaoldal
  beall_python "$regi"
  local elotte; elotte="$(app_db 'próba-hibaoldal: Python kell')"
  onallo_indit "$ON_APP"
  if varj 8 bash -c "[ \"\$(grep -c 'próba-hibaoldal: Python kell' '$TMP/app.out')\" -gt $elotte ]"; then ok "csak túl régi Python: Python-hibaoldal, nem összeomló szerver"; else hiba "nincs Python-hibaoldal a túl régi Pythonnál"; fi
  sleep 0.5
  if eletben "$APP_PID" && [ -z "$(gyerek_pid)" ] && ! port_nyitva; then ok "az app fut a hibaoldallal, szerver-gyerek nincs"; else hiba "az app kilépett, vagy gyereket indított"; fi
  kill -TERM "$APP_PID" 2>/dev/null || true
  varj 6 app_halott || hiba "az app nem lépett ki"
}

mero11() {
  echo "--- 11. @arch feloldás: a lista egyetlen eleme @bundle/python-@arch/bin/python3 (két hamis arch-mappa, csak az egyezőt szabad hívni)"
  if [ -z "$ON_APP" ]; then hiba "nincs önálló bundle (a 10. mérés nem épített)"; return 0; fi
  local r="$ON_APP/Contents/Resources" a gep valos
  gep="$(uname -m)"
  valos="$(command -v python3)"
  rm -f "$MAPPA/betoltve.jelzo" "$TMP/arch-jelzo"
  for a in arm64 x86_64; do
    mkdir -p "$r/python-$a/bin"
    printf '#!/bin/sh\necho "%s" > "%s"\nexec "%s" "$@"\n' "$a" "$TMP/arch-jelzo" "$valos" > "$r/python-$a/bin/python3"
    chmod 755 "$r/python-$a/bin/python3"
  done
  python3 - "$r/beallitas.json" <<'PY'
import json, sys
p = sys.argv[1]
d = json.load(open(p))
d["python"] = ["@bundle/python-@arch/bin/python3"]
json.dump(d, open(p, "w"))
PY
  if port_nyitva; then hiba "a $PORT port indítás előtt foglalt"; return 0; fi
  onallo_indit "$ON_APP"
  if varj 15 egeszseg_ok; then ok "a szerver a @arch-feloldott Pythonnal elindult"; else hiba "a @arch-os Python nem indította a szervert: $(tail -c 300 "$TMP/app.out" 2>/dev/null || true)"; fi
  if [ "$(cat "$TMP/arch-jelzo" 2>/dev/null || true)" = "$gep" ]; then ok "a @arch = $gep (a $gep mappa Pythonját hívta, a másikat nem)"; else hiba "a @arch hibás: jelző='$(cat "$TMP/arch-jelzo" 2>/dev/null || true)', gép=$gep"; fi
  app_tisztan_leall
}

mero12() {
  echo "--- 12. hibaoldal Python nélkül (a lista csak nem létező utakat tartalmaz)"
  if [ -z "$ON_APP" ]; then hiba "nincs önálló bundle (a 10. mérés nem épített)"; return 0; fi
  local r="$ON_APP/Contents/Resources" ELOTTE
  python3 - "$r/beallitas.json" <<'PY'
import json, sys
p = sys.argv[1]
d = json.load(open(p))
d["python"] = ["@bundle/python-@arch/bin/python3", "/nincs/ilyen/python3"]
json.dump(d, open(p, "w"))
PY
  rm -rf "$r"/python-arm64 "$r"/python-x86_64
  ELOTTE="$(app_db 'próba-hibaoldal: Python kell')"
  if port_nyitva; then hiba "a $PORT port indítás előtt foglalt"; return 0; fi
  onallo_indit "$ON_APP"
  if varj 8 grep -q 'próba-hibaoldal: Python kell: telepítsd a Command Line Tools-t (xcode-select --install), vagy töltsd le a kész appot' "$TMP/app.out"; then
    ok "a hibaoldal a Python-hiányt mondja (xcode-select --install / kész app)"
  else
    hiba "nincs Python-hibaoldal az app kimenetén: $(tail -c 300 "$TMP/app.out" 2>/dev/null || true)"
  fi
  sleep 0.5
  if eletben "$APP_PID" && [ -z "$(gyerek_pid)" ] && ! port_nyitva; then ok "az app fut a hibaoldallal, szerver-gyerek nincs, a port zárt"; else hiba "az app kilépett, vagy gyereket indított / a port nyitva"; fi
  kill -TERM "$APP_PID" 2>/dev/null || true
  if varj 6 app_halott; then ok "az app SIGTERM után kilépett"; else hiba "az app nem lépett ki"; fi
}

# --- futtatás ----------------------------------------------------------------------------
KEZDET_MS="$(ms)"
PORT="$(szabad_port)"
echo "Strings app-próba · app: $APP · próba-port: $PORT · ideiglenes mappa: $TMP"

mero1
if [ "$HIBA_DB" -eq 0 ]; then
  if mero2; then
    mero2b
    mero3
    mero4
    mero5
    mero6
    mero7
    mero8
    mero8b
    mero8c
    mero8d
    mero8e
    mero8f
    mero10
    mero13
    mero14
    mero15
    mero16
    mero11
    mero12
  else
    hiba "az indulás-mérés elbukott, a további mérések kimaradtak"
  fi
else
  hiba "az építés-mérés elbukott, a további mérések kimaradtak"
fi
mero9

VEGE_MS="$(ms)"
echo "ÖSSZESÍTÉS: $OK_DB OK, $HIBA_DB HIBA ($(( (VEGE_MS - KEZDET_MS) / 1000 )) mp)"
if [ "$HIBA_DB" -eq 0 ]; then exit 0; else exit 1; fi
