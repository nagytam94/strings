#!/bin/bash
# uninstall.sh — a Strings app, a `redstring` parancs-link és a Strings saját Claude-skillje eltávolítása. A felhasználó ADATÁT
# (~/RedString) alapból NEM törli. Leveszi az app saját állapotát is: a hitelesítő kulcsot és a választott adatmappa jelölőjét
# és a frissítő maradékát (~/Library/Application Support/Strings/kulcs, mappa.json, frissites.json, frissites/).
#
#   ./uninstall.sh                  a feljegyzett (telepites.json), a ~/Applications és a /Applications alatti Strings.app
#   ./uninstall.sh --cel <mappa>    az ott lévő Strings.app is (ha a telepítés `--cel`-lel ment)
#   ./uninstall.sh --szaraz         csak kiírja, mit tenne
#   ./uninstall.sh --adat-torol     + az alap adatmappa (~/RedString) törlése — előbb rákérdez (--igen: kérdés nélkül)
#
# A kész appból is futtatható: <Strings.app>/Contents/Resources/uninstall.sh (a zip gyökerében is van egy példány).
# Csak a SAJÁT dolgait viszi: a Strings-azonosítójú bundle-t, a pontosan a bundle-re mutató parancs-linket, és azt a skillt, amelyen
# ott a `.strings-telepitette` jelző. Más (idegen) bundle-hez, linkhez, skillhez nem nyúl.
# Kilépés: 0 rendben · 1 hiba (pl. fut az app) · 2 használati hiba.
set -euo pipefail

AZONOSITO="app.stringsboard.Strings"
SZARAZ=0; ADAT=0; IGEN=0; CELOK=()
while [ $# -gt 0 ]; do
  case "$1" in
    --szaraz) SZARAZ=1; shift ;;
    --adat-torol) ADAT=1; shift ;;
    --igen) IGEN=1; shift ;;
    --cel) [ -n "${2:-}" ] || { echo "használat: --cel <mappa>" >&2; exit 2; }; CELOK+=("$2"); shift 2 ;;
    -h|--help) sed -n '2,14p' "${BASH_SOURCE[0]:-$0}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "használat: $0 [--cel <mappa>] [--szaraz] [--adat-torol [--igen]]" >&2; exit 2 ;;
  esac
done

# fut-e a példány? (a ps kimenetét előbb elmentjük: pipefail + grep -q együtt SIGPIPE-ra hamisat adna)
fut_e() { local lista; lista="$(ps -axo comm= 2>/dev/null || true)"; /usr/bin/grep -Fqx "$1/Contents/MacOS/Strings" <<< "$lista"; }
mond() { printf 'uninstall: %s\n' "$*"; }
torol() {  # torol <út> — száraz módban csak kiírja
  if [ "$SZARAZ" = 1 ]; then mond "(száraz) törlöm: $1"; else rm -rf "$1"; mond "törölve: $1"; fi
}

main() {
  local tmp_mappa="$HOME/Library/Application Support/Strings" jegyzet app mappa id cel
  local jegyzet_app=""
  if [ -f "$tmp_mappa/telepites.json" ]; then
    jegyzet_app="$(sed -nE 's/.*"app"[[:space:]]*:[[:space:]]*"([^"]*)".*/\1/p' "$tmp_mappa/telepites.json" | head -1)"
  fi
  # a jelöltek: a feljegyzett hely, a --cel helyek, aztán a két szokásos mappa (ismétlés nélkül)
  local jeloltek=() j
  [ -z "$jegyzet_app" ] || jeloltek+=("$jegyzet_app")
  for cel in ${CELOK[@]+"${CELOK[@]}"}; do jeloltek+=("${cel%/}/Strings.app"); done
  jeloltek+=("$HOME/Applications/Strings.app" "/Applications/Strings.app")

  local latott=() utak=() sajat_apok=() kesz
  for app in "${jeloltek[@]}"; do
    [ -d "$app" ] && [ ! -L "$app" ] || continue
    kesz="$(cd "$app" && pwd -P)"
    for j in ${latott[@]+"${latott[@]}"}; do [ "$j" != "$kesz" ] || continue 2; done
    latott+=("$kesz")
    id="$(/usr/libexec/PlistBuddy -c "Print :CFBundleIdentifier" "$app/Contents/Info.plist" 2>/dev/null || true)"
    if [ "$id" != "$AZONOSITO" ]; then mond "kihagyom: $app (azonosító: '${id:-ismeretlen}', nem ez az app)"; continue; fi
    if fut_e "$app" || fut_e "$kesz"; then
      mond "HIBA — fut: $app (lépj ki belőle, és futtasd újra)" >&2; return 1
    fi
    sajat_apok+=("$app" "$kesz")
  done

  # a parancs-link CSAK akkor a miénk, ha pontosan valamelyik (most vizsgált) Strings.app saját parancsára mutat
  local link="$HOME/.local/bin/redstring" cel_link="" a
  if [ -L "$link" ]; then
    cel_link="$(readlink "$link")"
    for a in ${sajat_apok[@]+"${sajat_apok[@]}"}; do
      if [ "$cel_link" = "$a/Contents/Resources/app/bin/redstring" ]; then
        torol "$link"; break
      fi
    done
    [ ! -L "$link" ] || [ "$SZARAZ" = 1 ] || mond "kihagyom: $link (nem a telepített app-ra mutat)"
  fi

  # a saját skill (a jelző a mi telepítésünk jele); a mappát csak akkor vesszük le, ha rajta kívül semmi nincs benne
  local skill="$HOME/.claude/skills/strings"
  if [ -d "$skill" ] && [ ! -L "$skill" ] && [ -f "$skill/.strings-telepitette" ]; then
    if [ "$SZARAZ" = 1 ]; then mond "(száraz) törlöm: $skill (a Strings skillje)"
    else
      rm -f "$skill/SKILL.md" "$skill/.strings-telepitette"
      if rmdir "$skill" 2>/dev/null; then mond "törölve: $skill (a Strings skillje)"
      else mond "a skill-mappában más fájl is van, a mappát meghagytam: $skill"; fi
    fi
  elif [ -e "$skill" ]; then
    mond "kihagyom: $skill (nem a Strings telepítette)"
  fi

  # az app(ok) és a feljegyzés
  for ((i = 0; i < ${#sajat_apok[@]}; i += 2)); do torol "${sajat_apok[$i]}"; done
  if [ -f "$tmp_mappa/telepites.json" ] && { [ "${#sajat_apok[@]}" -gt 0 ] || [ -z "$jegyzet_app" ] || [ ! -e "$jegyzet_app" ]; }; then
    torol "$tmp_mappa/telepites.json"
  fi
  [ "${#sajat_apok[@]}" -gt 0 ] || mond "nem találtam telepített Strings.app-ot (próbáld a --cel <mappa> kapcsolóval)"

  # az adat: alapból érintetlen
  local adat="${REDSTRING_MAPPA:-$HOME/RedString}"
  if [ "$ADAT" = 1 ]; then
    if [ "$adat" != "$HOME/RedString" ]; then
      mond "az adat nem az alap mappában van ($adat) — nem törlöm, ha már nem kell, töröld kézzel"
    elif [ ! -d "$adat" ] || [ -L "$adat" ] || [ ! -d "$adat/tablak" ]; then
      mond "nincs törölhető adatmappa itt: $adat (hiányzik, link, vagy nincs benne tablak/)"
    else
      local valasz="n"
      if [ "$IGEN" = 1 ]; then valasz="igen"
      elif [ "$SZARAZ" = 0 ] && [ -r /dev/tty ]; then
        printf 'A(z) %s mappa MINDEN táblája törlődik, nem visszavonható. Írd be: igen > ' "$adat" > /dev/tty
        read -r valasz < /dev/tty || valasz="n"
      fi
      if [ "$SZARAZ" = 1 ]; then mond "(száraz) törölném: $adat"
      elif [ "$valasz" = igen ]; then rm -rf "$adat"; mond "törölve: $adat"
      else mond "az adat érintetlen maradt: $adat"; fi
    fi
  else
    mond "az adatod érintetlen: $adat — ha már nem kell, töröld kézzel (vagy: --adat-torol)"
  fi
  # a hitelesítő kulcs és a választott adatmappa jelölője az APP állapota, nem az adat: leveszi. Az adatmappát (akár a
  # Beállításokban választottat is) nem érinti — újratelepítés után a Beállításokban újra kiválasztható.
  local f
  for f in "$tmp_mappa/kulcs" "$tmp_mappa/mappa.json"; do
    if [ -f "$f" ] && [ ! -L "$f" ]; then
      if [ "$f" = "$tmp_mappa/mappa.json" ]; then
        local valasztott
        valasztott="$(sed -nE 's/.*"aktiv"[[:space:]]*:[[:space:]]*"([^"]*)".*/\1/p' "$f" | head -1)"
        [ -z "$valasztott" ] || mond "a Beállításokban választott adatmappád ($valasztott) érintetlen; a választás jelölőjét leveszem"
      fi
      torol "$f"
    elif [ -e "$f" ] || [ -L "$f" ]; then
      mond "kihagyom: $f (nem közönséges fájl)"
    fi
  done
  # a frissítő maradéka (letöltött csomag + napló, és a keresés állapota) szintén az app állapota; szimlinket nem követ
  if [ -f "$tmp_mappa/frissites.json" ] && [ ! -L "$tmp_mappa/frissites.json" ]; then torol "$tmp_mappa/frissites.json"
  elif [ -L "$tmp_mappa/frissites.json" ]; then mond "kihagyom: $tmp_mappa/frissites.json (nem közönséges fájl)"; fi
  if [ -d "$tmp_mappa/frissites" ] && [ ! -L "$tmp_mappa/frissites" ]; then torol "$tmp_mappa/frissites"
  elif [ -L "$tmp_mappa/frissites" ]; then mond "kihagyom: $tmp_mappa/frissites (szimlink)"; fi
  [ "$SZARAZ" = 1 ] || rmdir "$tmp_mappa" 2>/dev/null || true      # csak ha üres
}

main
exit $?
