#!/bin/bash
# bootstrap.sh — a kész Strings.app egysoros telepítője (macOS):
#
#   curl -fsSL <cím>/bootstrap.sh | bash
#   curl -fsSL <cím>/bootstrap.sh | bash -s -- --parancs
#
# Kapcsolók:
#   --parancs          a `redstring` parancs bekötése is (~/.local/bin/redstring)
#   --cel <mappa>      a telepítés helye (alap: /Applications, ha írható, különben ~/Applications)
#   --nem-indit        telepít, de nem indítja el az appot
#   --helyi [<mappa>]  helyi kézbesítés: a mappában SHA256SUMS és a Strings-<verzió>-macos.zip (alap: a szkript mappája)
#   --var-kilepesre <pid>  a futó-példány kapu ELŐTT legfeljebb 60 mp-ig várja, hogy a <pid> folyamat kilépjen (az app saját
#                      frissítése: az app kilép, a csere utána megy); ha nem lép ki, HIBA, és semmi nem változik
#   STRINGS_ALAP_URL=<cím>   az alap-URL felülírása (próbához)
#   STRINGS_VAR_MP=<mp>      a --var-kilepesre várakozási korlátja (alap: 60; csak próbához)
#
# Mit csinál: a SHA256SUMS-t és a zipet ideiglenes mappába tölti, ellenőrzi a sha256-ot, kicsomagolja, ellenőrzi az
# aláírás épségét és az azonosítót, megáll, ha a Strings fut, a régi példányt két átnevezéssel cseréli az újra (a régit csak a
# végső ellenőrzés (azonosító + aláírás) után törli), és elindítja. A telepítés helyét feljegyzi (telepites.json), az eltávolító innen olvassa. Az ad-hoc aláírás az eredetet nem igazolja; a hitelesség alapja a https-címről
# jövő SHA256SUMS. Az https-címről a letöltés csak https + TLS 1.2 fölött megy (--proto '=https' --tlsv1.2).
# Az adatmappához (~/RedString) nem nyúl. Python, Command Line Tools, Homebrew nem kell.
# Kimondott korlát: ha a letöltés a közepén megszakad, a bash 0-val is kiléphet. A siker egyetlen jele
# a záró  ✅  sor — ha az nincs ott, a telepítés nem készült el.
# Kilépés: 0 rendben · 1 hiba (az ok kiírva) · 2 használati hiba · 66 helyi mappa hibás · 75 letöltés · 70 ellenőrzés.
set -euo pipefail

# A súgó a szkriptbe égetett szöveg (nem a fájl fejléce): `curl … | bash -s -- --help` esetén nincs fájl, amit olvasni lehetne.
sugo() {
  cat <<'SUGO_VEGE'
bootstrap.sh — a kész Strings.app egysoros telepítője (macOS)

  curl --proto '=https' --tlsv1.2 -fsSL <cím>/bootstrap.sh | bash
  curl --proto '=https' --tlsv1.2 -fsSL <cím>/bootstrap.sh | bash -s -- --parancs

Kapcsolók:
  --parancs          a `redstring` parancs bekötése is (~/.local/bin/redstring)
  --cel <mappa>      a telepítés helye (alap: /Applications, ha írható, különben ~/Applications)
  --nem-indit        telepít, de nem indítja el az appot
  --helyi [<mappa>]  helyi kézbesítés: a mappában SHA256SUMS és a Strings-<verzió>-macos.zip
  --var-kilepesre <pid>  a futó-példány kapu előtt legfeljebb 60 mp-ig várja, hogy a <pid> folyamat kilépjen; ha nem lép ki, hiba,
                     és semmi nem változik (az app saját frissítéséhez: az app kilép, a csere utána megy)
  -h, --help         ez a súgó
  STRINGS_ALAP_URL=<cím>   az alap-URL felülírása (próbához)

A SHA256SUMS-t és a zipet ideiglenes mappába tölti, ellenőrzi a sha256-ot, kicsomagolja, ellenőrzi az aláírás épségét és az
azonosítót, megáll, ha a Strings fut, a régi példányt két átnevezéssel cseréli az újra (a régit csak a végső ellenőrzés után
törli), és elindítja. Az adatmappához (~/RedString) nem nyúl. A siker egyetlen jele a záró ✅ sor.
SUGO_VEGE
}

AZONOSITO="app.stringsboard.Strings"
ALAP_URL_ALAP='https://github.com/nagytam94/strings/releases/latest/download'
TMP=""

mond() { printf '%s\n' "$*"; }
hiba() { printf '%s\n' "[HIBA] $*" >&2; exit "${2:-1}"; }

takarit() {
  local rc=$?
  trap - EXIT
  if [ -n "$TMP" ]; then rm -rf "$TMP"; fi
  return "$rc"
}

hoz() {  # hoz <forrás> <cél>: URL → curl; abszolút út (helyi kézbesítés) → másolás
  case "$1" in
    /*) [ -f "$1" ] && cp -- "$1" "$2" ;;
    https://*) curl --proto '=https' --tlsv1.2 -fsSL --retry 2 --connect-timeout 20 --max-time 900 -o "$2" "$1" </dev/null ;;
    *) curl -fsSL --retry 2 --connect-timeout 20 --max-time 900 -o "$2" "$1" </dev/null ;;     # http: csak a helyi próba (STRINGS_ALAP_URL)
  esac
}

telepites_feljegyez() {  # telepites_feljegyez <app-út>: ~/Library/Application Support/Strings/telepites.json (hiba nem végzetes)
  local mappa="$HOME/Library/Application Support/Strings"
  case "$1" in *'"'*|*'\\'*) mond "figyelmeztetés: a telepítés helye nem jegyezhető fel (idézőjel / visszaper az útban)"; return 0 ;; esac
  { mkdir -p "$mappa" && printf '{"app": "%s"}\n' "$1" > "$mappa/telepites.json.$$" && mv -f "$mappa/telepites.json.$$" "$mappa/telepites.json"; } 2>/dev/null ||
    { rm -f "$mappa/telepites.json.$$" 2>/dev/null; mond "figyelmeztetés: a telepítés helye nem jegyezhető fel ($mappa)"; }
}

azonosito_olvas() { /usr/libexec/PlistBuddy -c "Print :CFBundleIdentifier" "$1/Contents/Info.plist" 2>/dev/null || true; }

# fut-e a Strings a célpéldányból? NEM az argv szövegén múlik (a `ps` a relatívan indított `./Strings`-et `./Strings`-ként mutatja):
#  (1) `lsof -a -d txt` a cél futtatható fájlját (inode alapján, bármilyen néven / úton indították) használó SAJÁT-fiókú folyamatokat adja;
#  (2) a `ps`-ben látott minden, `/Strings.app/Contents/MacOS/Strings`-re végződő abszolút utat (kis-nagybetűtől függetlenül,
#      bármely fiókét) `stat` eszköz- és inode-szám alapján hasonlít a cél futtatható fájljához (szimlinken / más írásmódon át is
#      ugyanaz a fájl felismerhető) — SZÖVEGET nem hasonlít; ha egy ilyen út nem stat-olható, nem eldönthető;
#  (3) egy MÁS fiók relatív `Strings` nevű folyamata nem azonosítható → nem eldönthető.
# FAIL-CLOSED: ha az észlelés nem fut le tisztán (a `ps` hibás / üres, hiányzik az `lsof`, az `lsof` rc>=2, vagy rc=1 mellett bármi
# stderr-diagnosztikát ír), NEM cserélünk. Az `lsof` csak az rc=1 ÉS üres stderr esetén jelent „nem fut”-ot.
# Kilépés: 0 fut · 1 nem fut · 2 nem eldönthető (az ok a FUT_OK változóban). A kimeneteket előbb elmentjük: pipefail + grep -q
# együtt SIGPIPE-ra hamisat adna.
FUT_OK=""
# a `/Strings.app/Contents/MacOS/Strings` végződés kis-nagybetű-független case-mintája (bash 3.2: nincs `${var,,}`)
betu_minta() {
  local s="$1" i c kimenet=""
  for ((i = 0; i < ${#s}; i++)); do
    c="${s:i:1}"
    case "$c" in
      [A-Za-z]) kimenet+="[$(printf '%s' "$c" | tr '[:lower:]' '[:upper:]')$(printf '%s' "$c" | tr '[:upper:]' '[:lower:]')]" ;;
      *) kimenet+="$c" ;;
    esac
  done
  printf '%s' "$kimenet"
}
APP_VEG_MINTA="*$(betu_minta /Strings.app/Contents/MacOS/Strings)"

azonos_fajl() {  # azonos_fajl <út> -> "eszköz:inode" (a stat követi a szimlinket), hiba esetén üres + rc 1
  local ki
  ki="$(/usr/bin/stat -L -f '%d:%i' -- "$1" 2>/dev/null)" && [ -n "$ki" ] || return 1
  printf '%s' "$ki"
}

fut_e() {  # fut_e <cél-app>
  local exe="$1/Contents/MacOS/Strings" lista pid uid comm en bizonytalan=0 rc=0 cel_id="" ps_id lerr
  FUT_OK=""
  lista="$(ps -axo pid=,uid=,comm= 2>/dev/null)" || { FUT_OK="a folyamatlista (ps) nem olvasható"; return 2; }
  [ -n "$lista" ] || { FUT_OK="a folyamatlista (ps) üres"; return 2; }
  en="$(id -u 2>/dev/null)" && [ -n "$en" ] || { FUT_OK="a saját felhasználó azonosítója (id) nem olvasható"; return 2; }
  if [ -e "$exe" ]; then
    cel_id="$(azonos_fajl "$exe")" || { FUT_OK="a cél futtatható fájlja nem vizsgálható (stat)"; return 2; }
  fi
  while read -r pid uid comm; do
    [ -n "${comm:-}" ] || continue
    case "$comm" in
      /*)
        # csak a `…/Strings.app/Contents/MacOS/Strings` végű utak lehetnek a Strings bundle futtatható fájljai
        case "$comm" in
          $APP_VEG_MINTA)
            [ -n "$cel_id" ] || continue                              # nincs telepített cél-példány: nincs mivel összevetni
            ps_id="$(azonos_fajl "$comm")" || { FUT_OK="egy futó Strings-folyamat útja nem vizsgálható (stat): $comm"; return 2; }
            [ "$ps_id" = "$cel_id" ] && return 0                      # ugyanaz a fájl (eszköz + inode), bármilyen úton / írásmóddal
            ;;
        esac ;;
      *)
        if [ "${comm##*/}" = Strings ]; then
          [ "$uid" = "$en" ] || bizonytalan=1                         # más fiók relatív Stringsje: nem azonosítható
        fi ;;
    esac
  done <<< "$lista"
  if [ -e "$exe" ]; then
    command -v lsof >/dev/null 2>&1 || { FUT_OK="nincs lsof (a futtatható fájlt használó folyamatok nem kereshetők)"; return 2; }
    lerr="$(lsof -nP -t -a -d txt -- "$exe" 2>&1 >/dev/null)" || rc=$?     # az stdout nem kell (az rc dönt), a stderr a diagnosztika
    case "$rc" in
      0) return 0 ;;                                                  # van folyamat, amelyik ezt a futtatható fájlt hajtja végre
      1) if [ -n "$lerr" ]; then                                      # rc=1 + diagnosztika: nem „nincs találat”, hanem hiba
           FUT_OK="az lsof diagnosztikát írt (kilépőkód 1): $(printf '%s' "$lerr" | head -n 1 | cut -c1-160)"
           return 2
         fi ;;                                                        # rc=1 és üres stderr: nincs ilyen folyamat
      *) FUT_OK="az lsof hibázott (kilépőkód $rc)"; return 2 ;;
    esac
  fi
  if [ "$bizonytalan" = 1 ]; then
    FUT_OK="egy másik fiók relatív úton indított \`Strings\` nevű folyamata fut, amelynek a programja nem azonosítható"
    return 2
  fi
  return 1
}

futas_kapu() {  # futas_kapu <cél-app> [<törlendő ideiglenes példány>]: kilép (hiba), ha a Strings fut vagy nem eldönthető
  local fut=0
  fut_e "$1" || fut=$?
  case "$fut" in
    0) [ -z "${2:-}" ] || rm -rf "$2"
       hiba "A Strings fut — lépj ki belőle (⌘Q), aztán futtasd újra a parancsot." ;;
    1) ;;
    *) [ -z "${2:-}" ] || rm -rf "$2"
       hiba "Nem tudom megállapítani, hogy a Strings fut-e ($FUT_OK), ezért biztonságból nem cserélem a telepített példányt. Lépj ki a Stringsből (⌘Q), oldd meg a fenti okot, és futtasd újra." ;;
  esac
}

pid_el_e() {  # pid_el_e <pid>: él-e a folyamat (a `kill -0` más fiók folyamatára is hamisat ad: azt a `ps` még látja)
  kill -0 "$1" 2>/dev/null && return 0
  [ -n "$(ps -p "$1" -o pid= 2>/dev/null | tr -d ' ')" ]
}

kilepesre_var() {  # kilepesre_var <pid>: legfeljebb STRINGS_VAR_MP (alap 60) mp-ig vár, hogy a pid kilépjen; különben HIBA
  local pid="$1" korlat="${STRINGS_VAR_MP:-60}" kor=0 max
  case "$korlat" in ''|*[!0-9]*) hiba "a STRINGS_VAR_MP egész szám (másodperc) kell legyen" 2 ;; esac
  [ "$pid" != "$$" ] || hiba "a --var-kilepesre nem várhatja meg saját magát" 2
  max=$((korlat * 5))                                  # 0,2 mp-es lépések (a $SECONDS egész másodperc-határra kerekít: pontatlan lenne)
  if pid_el_e "$pid"; then mond "Várakozás a Strings kilépésére (legfeljebb $korlat mp)..."; fi
  while pid_el_e "$pid"; do
    [ "$kor" -lt "$max" ] ||
      hiba "A Strings ($pid) $korlat mp alatt sem lépett ki, ezért nem frissítek. Semmi nem változott; lépj ki belőle (⌘Q), és próbáld újra."
    sleep 0.2
    kor=$((kor + 1))
  done
}

main() {
  local alap="" cel_mappa="" nem_indit=0 parancs=0 helyi=0 helyi_mappa="" var_pid=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --parancs) parancs=1; shift ;;
      --nem-indit) nem_indit=1; shift ;;
      --cel) [ -n "${2:-}" ] || hiba "a --cel mappát vár" 2; cel_mappa="$2"; shift 2 ;;
      --helyi)
        helyi=1; shift
        if [ -n "${1:-}" ] && [ "${1#-}" = "$1" ]; then helyi_mappa="$1"; shift; fi ;;
      --var-kilepesre)
        case "${2:-}" in ''|*[!0-9]*|0*) hiba "a --var-kilepesre pozitív folyamatszámot (pid) vár" 2 ;; esac
        var_pid="$2"; shift 2 ;;
      -h|--help) sugo; return 0 ;;
      *) hiba "ismeretlen kapcsoló: $1 (használat: bootstrap.sh [--parancs] [--cel <mappa>] [--nem-indit] [--helyi [<mappa>]] [--var-kilepesre <pid>])" 2 ;;
    esac
  done

  alap="${STRINGS_ALAP_URL:-$ALAP_URL_ALAP}"
  if [ "$helyi" = 1 ]; then
    alap="${helyi_mappa:-$(dirname "${BASH_SOURCE[0]:-$0}")}"
    if ! alap="$(cd "$alap" 2>/dev/null && pwd -P)" || [ ! -f "$alap/SHA256SUMS" ]; then
      hiba "A helyi mappában nincs SHA256SUMS: ${helyi_mappa:-?}" 66
    fi
  fi

  # 1. előfeltételek (csak rendszer-eszközök)
  [ "$(uname -s)" = Darwin ] || hiba "ez az app csak macOS-en fut"
  local t
  for t in curl shasum ditto codesign xattr; do command -v "$t" >/dev/null 2>&1 || hiba "nincs $t — ez nem egy szokásos macOS?"; done
  [ -x /usr/libexec/PlistBuddy ] || hiba "nincs PlistBuddy"
  local mv1
  IFS=. read -r mv1 _ <<< "$(sw_vers -productVersion 2>/dev/null || echo 0)"
  [ "${mv1:-0}" -ge 13 ] 2>/dev/null ||
    hiba "macOS 13 vagy újabb kell (ez: $(sw_vers -productVersion 2>/dev/null || echo ismeretlen))"

  TMP="$(mktemp -d "${TMPDIR:-/tmp}/strings-bootstrap.XXXXXX")" || exit 70
  trap takarit EXIT
  trap 'exit 130' INT TERM

  # 2. letöltés + sha256 (eltérésnél semmi nem változik)
  mond "Strings telepítő: letöltés..."
  hoz "$alap/SHA256SUMS" "$TMP/SHA256SUMS" ||
    hiba "Nem sikerült letölteni az ellenőrző listát. Nézd meg az internetet, és futtasd újra." 75
  local zipnev varhato kapott
  zipnev="$(awk '$2 ~ /^Strings-[0-9][0-9A-Za-z.+_-]*-macos\.zip$/ { print $2 }' "$TMP/SHA256SUMS")"
  [ -n "$zipnev" ] && [ "$(printf '%s\n' "$zipnev" | wc -l | tr -d ' ')" = 1 ] ||
    hiba "A SHA256SUMS-ban nincs pontosan egy Strings-<verzió>-macos.zip sor." 70
  local verzio="${zipnev#Strings-}"; verzio="${verzio%-macos.zip}"
  hoz "$alap/$zipnev" "$TMP/$zipnev" ||
    hiba "Nem sikerült letölteni a $zipnev fájlt. Nézd meg az internetet, és futtasd újra." 75
  varhato="$(awk -v n="$zipnev" '$2 == n { print $1 }' "$TMP/SHA256SUMS")"
  kapott="$(shasum -a 256 "$TMP/$zipnev" | cut -d' ' -f1)"
  if [ -z "$varhato" ] || [ "$varhato" != "$kapott" ]; then
    hiba "A letöltött csomag ellenőrző összege nem egyezik, ezért nem telepítem. Semmi nem változott." 70
  fi

  # 3. célhely
  if [ -z "$cel_mappa" ]; then
    if [ -d /Applications ] && [ -w /Applications ]; then cel_mappa=/Applications; else cel_mappa="$HOME/Applications"; fi
  fi
  mkdir -p "$cel_mappa" || hiba "A célmappa nem hozható létre: $cel_mappa"
  cel_mappa="$(cd "$cel_mappa" && pwd -P)"
  [ -w "$cel_mappa" ] || hiba "A célmappa nem írható: $cel_mappa (próbáld a --cel <mappa> kapcsolóval)"
  local cel="$cel_mappa/Strings.app"

  # 4. idegen bundle védelme + futó példány (még semmi nem változott)
  if [ -e "$cel" ]; then
    local regi; regi="$(azonosito_olvas "$cel")"
    [ "$regi" = "$AZONOSITO" ] ||
      hiba "A célhelyen már van egy másik app ($cel, azonosító: '${regi:-ismeretlen}') — nem írom felül; töröld vagy nevezd át, ha ez tényleg a tiéd."
  fi
  [ -z "$var_pid" ] || kilepesre_var "$var_pid"       # a futó-példány kapu ELŐTT: az app (a hívó) kilépése után mehet tovább
  futas_kapu "$cel"

  # a korábbi, megszakadt futás maradéka a célmappában (CSAK a futó-példány ellenőrzés UTÁN: ha a Strings fut / nem eldönthető, semmit nem törlünk): csak a SAJÁT `.Strings.uj.<pid>` / `.Strings.regi.<pid>` mintájú, a SAJÁT
  # felhasználónk tulajdonában álló könyvtár, és csak ha a pid-hez nem tartozik élő folyamat. Más fiók könyvtárához vagy folyamatához
  # (közös /Applications) nem nyúlunk. Ha a csere két átnevezése között szakadt meg (nincs Strings.app, de van régi), a régi csak akkor
  # kerül vissza, ha Strings-azonosítójú.
  local m pid minket pid_uid
  minket="$(id -u)"
  for m in "$cel_mappa"/.Strings.regi.* "$cel_mappa"/.Strings.uj.*; do
    [ -d "$m" ] && [ ! -L "$m" ] || continue
    [ "$(stat -f %u "$m" 2>/dev/null || echo -1)" = "$minket" ] || continue
    pid="${m##*.}"
    case "$pid" in ''|*[!0-9]*) continue ;; esac
    pid_uid="$(ps -p "$pid" -o uid= 2>/dev/null | tr -d ' ' || true)"
    [ -z "$pid_uid" ] || continue                       # él (a miénk) vagy másé: nem nyúlunk hozzá
    case "${m##*/}" in
      .Strings.regi.*)
        if [ ! -e "$cel" ] && [ "$(azonosito_olvas "$m")" = "$AZONOSITO" ]; then mv "$m" "$cel" 2>/dev/null || true
        elif [ -e "$cel" ]; then rm -rf "$m"; fi ;;
      *) rm -rf "$m" ;;
    esac
  done


  # 5. kicsomagolás ideiglenes mappába, ellenőrzés (az átnevezéshez a példány a 6. lépésben a célmappa mellé másolódik)
  local stage="$TMP/stage"
  mkdir -p "$stage"
  ditto -x -k "$TMP/$zipnev" "$stage" || hiba "A kicsomagolás nem sikerült."
  local uj="$stage/Strings.app"
  [ -d "$uj" ] || hiba "A csomagban nincs Strings.app." 70
  [ "$(azonosito_olvas "$uj")" = "$AZONOSITO" ] || hiba "A csomag azonosítója nem a Strings-é, ezért nem telepítem." 70
  # a hálózatról (curl) érkezett fájlra a macOS nem tesz karantént; ha mégis van (böngészős letöltés), levesszük
  xattr -dr com.apple.quarantine "$uj" 2>/dev/null || true
  codesign --verify --deep --strict "$uj" 2>/dev/null || hiba "Az aláírás-ellenőrzés elbukott (codesign --verify --deep --strict), ezért nem telepítem." 70

  # 6. csere: az új a cél mellé, aztán átnevezés (a régi csak az új helyre kerülése után törlődik)
  local mellett="$cel_mappa/.Strings.uj.$$" regi_mellett="$cel_mappa/.Strings.regi.$$"
  rm -rf "$mellett" "$regi_mellett"
  ditto "$uj" "$mellett" || { rm -rf "$mellett"; hiba "A másolás a célmappába nem sikerült."; }
  futas_kapu "$cel" "$mellett"                          # közvetlenül a csere előtt újra: a kicsomagolás / másolás alatt induló példány is megállít
  local volt_regi=0
  if [ -e "$cel" ]; then
    volt_regi=1
    mv "$cel" "$regi_mellett" || { rm -rf "$mellett"; hiba "A régi példány nem helyezhető át."; }
  fi
  if ! mv "$mellett" "$cel"; then
    if [ "$volt_regi" = 1 ]; then mv "$regi_mellett" "$cel" 2>/dev/null || true; fi
    rm -rf "$mellett"
    hiba "Az új példány nem került a helyére$([ "$volt_regi" = 1 ] && echo '; a régi visszakerült')."
  fi
  xattr -dr com.apple.quarantine "$cel" 2>/dev/null || true
  # végső ellenőrzés a helyén (azonosító + aláírás): csak ha ez rendben, törlődik a régi; különben a régi visszakerül
  if [ "$(azonosito_olvas "$cel")" != "$AZONOSITO" ] || ! codesign --verify --deep --strict "$cel" 2>/dev/null; then
    rm -rf "$cel"
    if [ "$volt_regi" = 1 ]; then
      mv "$regi_mellett" "$cel" 2>/dev/null || true
      hiba "A telepített példány ellenőrzése elbukott (azonosító / aláírás); a régi visszakerült: $cel" 70
    fi
    hiba "A telepített példány ellenőrzése elbukott (azonosító / aláírás), ezért eltávolítottam." 70
  fi
  [ "$volt_regi" = 0 ] || rm -rf "$regi_mellett"
  telepites_feljegyez "$cel"

  # 7. parancs, indítás
  if [ "$parancs" = 1 ]; then
    "$cel/Contents/Resources/app/bin/redstring" parancs-telepites </dev/null ||
      hiba "A Strings telepítve ($cel), de a redstring parancs bekötése nem sikerült."
  fi
  if [ "$nem_indit" = 0 ]; then
    open "$cel" || hiba "A Strings telepítve ($cel), de az indítás nem sikerült — nyisd meg kézzel."
  fi
  mond "✅ Strings $verzio telepítve: $cel"
}

main "$@"
