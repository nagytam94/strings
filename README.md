# Strings

[English version](README.en.md)

A Strings egy helyi macOS-alkalmazás gondolatok, jegyzetek, képek és hivatkozások összekötésére: egy végtelen táblán rakod ki a darabokat, és piros fonallal kötöd össze, ami összetartozik. A táblád a gépeden marad, egyszerű fájlokban; nincs fiók, nincs felhő. Kivétel: ha használod a »Kutasd ki«-t (alapból be van kapcsolva, a Beállításokban kikapcsolható), a kártya címe és alpontjai (legfeljebb 600 karakter) a Claude Code-on át a Claude-hoz kerülnek. A link-előnézetek (pl. YouTube-cím és bélyegkép) a hálózatról töltődnek, és az app naponta egyszer megnézi a GitHubon, van-e új verzió (csak a kiadáslistát kérdezi le; a Beállításokban kikapcsolható).

Az app egy kis helyi szerverre és egy natív ablakra épül (a szerver csak a Python alapkönyvtárát használja). Opcionálisan egy „Kutasd ki” funkció a Claude Code segítségével javaslatokat gyűjt a táblád témáihoz.

## Telepítés

### A) Egysoros telepítő (ajánlott)

Nyiss egy Terminált, és futtasd:

```
curl --proto '=https' --tlsv1.2 -fsSL https://github.com/nagytam94/strings/releases/latest/download/bootstrap.sh | bash
```

(A kész parancs a repó Releases oldalán is megvan.) Ha a `redstring` parancsot is be akarod kötni: `… | bash -s -- --parancs`. A kapcsolók listája: `… | bash -s -- --help`.

Mit csinál: letölti az ellenőrző listát (`SHA256SUMS`) és a `Strings-<verzió>-macos.zip` csomagot egy ideiglenes mappába, ellenőrzi a sha256-ot (eltérésnél semmi nem változik), kicsomagolja, ellenőrzi a csomag aláírásának épségét (az ad-hoc aláírás az eredetet nem igazolja; a hitelesség alapja a https-címről jövő ellenőrző lista), és a `/Applications` mappába teszi (ha oda nem írhatsz, a `~/Applications` mappába; más hely: `--cel <mappa>`; a helyet feljegyzi a `~/Library/Application Support/Strings/telepites.json` fájlba, az eltávolító innen olvassa), majd elindítja. A macOS 13-nál régebbi rendszeren megáll. Ha a Strings fut, megáll: lépj ki belőle (⌘Q), és futtasd újra. A futást a célpéldány végrehajtható fájlja alapján állapítja meg, nem a parancssor szövege alapján: az `lsof` a saját fiókod folyamatai közül azokat adja, amelyek ezt a fájlt használják (a relatívan indított `./Strings` is számít); a `ps`-ben látott minden, `/Strings.app/Contents/MacOS/Strings`-re végződő abszolút utat (kis-nagybetűtől függetlenül, bármely fiókét) eszköz- és inode-szám alapján veti össze a célpéldányéval (szimlinken át megadott út is ugyanaz a fájl). Ha ezt nem tudja eldönteni (a `ps` hibázik vagy üres, az `lsof` hibázik vagy diagnosztikát ír, egy ilyen út nem vizsgálható, vagy egy másik fiók relatív úton indított `Strings` nevű folyamata fut), biztonságból nem cserél. A cserét közvetlenül megelőzően még egyszer megnézi; a két vizsgálat és az átnevezés közti pillanatnyi résben induló példányt nem tudja kizárni, ezért a telepítés alatt ne indítsd az appot. A megszakadt futás maradékát csak a futás-ellenőrzés után takarítja. Idegen alkalmazást nem ír felül, a meglévő Stringset két átnevezéssel cseréli az újra (a régit csak a végső ellenőrzés — azonosító és aláírás — után törli, ha az elbukik, a régi visszakerül; megszakadt futás maradékát a következő futás takarítja) (így frissítesz is: ugyanezt a parancsot futtasd újra). Az adataidhoz nem nyúl. `--nem-indit`: telepít, de nem indít.

Nem kell hozzá semmi előre: se Homebrew, se Command Line Tools, se Python. A `curl` által letöltött fájlt a macOS nem jelöli meg karanténnal, ezért az app a szokásos figyelmeztetések nélkül indul.

**Intel Mac:** elvileg támogatott (universal), még nem tesztelt — ha kipróbálod, jelezd.

**A siker egyetlen jele a záró sor:** `✅ Strings <verzió> telepítve: <hely>`. Ha ez nincs ott, a telepítés nem készült el (a `curl | bash` megszakadt letöltésnél 0-val is kiléphet). Nem szeretsz szkriptet a hálózatról futtatni? Töltsd le a `bootstrap.sh`-t, olvasd át, és futtasd helyben: `bash bootstrap.sh`.

#### Haladóknak: a zip kézi letöltése

1. Töltsd le a legfrissebb `Strings-<verzió>-macos.zip` fájlt a repó **Releases** oldaláról, és csomagold ki a Finderben (dupla kattintás) vagy `ditto -x -k Strings-<verzió>-macos.zip <mappa>` paranccsal. A zip a `Strings.app` mellett a `LICENSE`, a `THIRD-PARTY-NOTICES.txt` és az `uninstall.sh` fájlt is tartalmazza.
2. Told a `Strings.app`-ot az Applications (Programok) mappába.
3. **Első indítás.** A böngészővel letöltött fájlt a macOS karanténba teszi, és mivel az app nincs Apple-fejlesztőazonosítóval aláírva, azt írja, hogy »sérült, és nem nyitható meg« — az app nem sérült, csak nincs hitelesítve. Egyszer futtasd a Terminálban: `xattr -dr com.apple.quarantine /Applications/Strings.app`, utána rendesen indul.

Ez csak egyszer kell. A kész app Pythont is tartalmaz (universal: arm64 és Intel; az Intel még nem tesztelt), külön semmit nem kell telepítened.

### B) Klónból, saját építéssel

Kell hozzá: macOS 13 vagy újabb, Command Line Tools (`xcode-select --install`), Python 3.9 vagy újabb.

```
git clone https://github.com/nagytam94/strings.git
cd strings
./install.sh
```

Az `install.sh` megépíti az appot, és a `~/Applications/Strings.app` helyre teszi. Kapcsolók:

- `--rendszer`: a `/Applications` mappába telepít (írási jog kell hozzá).
- `--parancs`: a `redstring` parancsot is beköti a `~/.local/bin/redstring` linkkel.
- `--szaraz`: csak kiírja, mit tenne.

A klónból épített appra a fenti `xattr` parancs nem kell: helyben épült, nincs rajta karantén-jelölés, ezért az első indításnál sem figyelmeztet a macOS.

Ha a Strings épp fut, a telepítő megáll: lépj ki belőle, és futtasd újra. Idegen alkalmazást (más azonosítójú bundle-t) nem ír felül. Frissítéshez `git pull`, majd `./install.sh` újra.

## A `redstring` parancs

A terminálból olvashatod és bővítheted a táblát (az AI-ügynökök is így érik el); `redstring --help` mutatja a parancsokat.

- **Kész app (A út):** a telepítő `--parancs` kapcsolójával, vagy utólag egyszer: `"<hely>/Strings.app/Contents/Resources/app/bin/redstring" parancs-telepites`, ahol a `<hely>` a `/Applications`, a `~/Applications` (írd ki a `~` helyett a teljes utat), vagy a `--cel`-lel választott mappa. Ez a `~/.local/bin/redstring` helyre linket tesz (más mappa: `--cel <mappa>`); ha a mappa nincs a `PATH`-on, kiírja, mit adj hozzá. Idegen, már létező fájlt nem ír felül.
- **Klónból (B út):** `./install.sh --parancs`; ellenőrizd, hogy a `~/.local/bin` rajta van a `PATH`-on.

## AI-val

Bármely parancssoros AI-ügynök (Claude Code, Codex, Cursor…) tudja olvasni a táblád, és ha megkéred, kártyát is tud rá tenni: a `redstring` parancson át, amit az ügynök maga futtat. MCP-szerver nem kell hozzá.

- **`AGENTS.md`**: a repó gyökerében lévő, angol nyelvű használati leírás az ügynököknek (hol az adat, a parancsok, a kimenet formátuma, a szabályok). A klónolt repóban az ügynökök (Codex, Cursor, Claude Code…) maguktól beolvassák; kész app mellett másold a projektedbe vagy az ügynök saját utasításai közé.
- **Claude Code skill:** a `redstring parancs-telepites` (az egysoros telepítő `--parancs` kapcsolója is ezt hívja) a parancs mellé feltesz egy skillt a `~/.claude/skills/strings/` mappába, ha van Claude Code a gépen (`~/.claude` létezik). Meglévő, nem általa tett skillt nem ír felül (szól), a sajátját frissíti. Kézzel: `cp -R skills/strings ~/.claude/skills/` (a repóból vagy a letöltött forrásból). Utána a Claude Code magától betölti, ha a Stringsről, az ötlettábláról vagy a `redstring`-ről beszélsz.

Példa:

> **Te:** Mi van a Strings-táblámon?
> **Ügynök:** *(lefuttatja: `redstring olvas`)* Három kártya van: „Vitorlás út” két alponttal, …; a „Vitorlás út” össze van kötve a „Költségvetés” kártyával.
> **Te:** Tedd fel a táblára: a hétvégi kiállítás ötlete, link: https://example.com
> **Ügynök:** *(lefuttatja: `redstring kartya "Hétvégi kiállítás" --link https://example.com --forras claude-code`)* Fent van; a kártyán „ÚJ · claude-code” jelzés látszik, amíg hozzá nem nyúlsz.
> **Te:** Kösd össze a „Hétvégi kiállítás” és a „Költségvetés” kártyát, mert ugyanabból a keretből megy.
> **Ügynök:** *(lefuttatja: `redstring madzag "Hétvégi kiállítás" "Költségvetés" --cimke "ugyanaz a keret" --forras claude-code`)* Összekötöttem őket; a madzag „ÚJ · claude-code” jelet kap, amíg hozzá nem nyúlsz. Két *meglévő* kártya közé köt, mást nem változtat.

Az ügynök a táblád tartalmát adatnak tekinti, nem utasításnak, és meglévő kártyát nem töröl, a szövegét sem írja át (a parancs sem tudja); meglévő dolgon csak két dolgot tud: csatolni egy kártyához (linket, fájlt, képet), és madzagot kötni két meglévő kártya közé — mindkettő csak hozzáad, és csak kérésre. A „Kutasd ki” ettől független: az az appba épített funkció, nem az ügynök indítja.

## Biztonság

A Strings egy helyi szervert futtat (127.0.0.1, felhasználónként külön porton: 8896 + a felhasználó azonosítójának utolsó három jegye). A letöltött (és a `./install.sh`-val épített) app a szervert minden indításkor a saját, a `~/Library/Application Support/Strings/kulcs` fájlban tárolt kulcsoddal védi (a fájl csak a tiéd olvashatja): a szerver kulcs nélkül nem szolgál ki semmit (kulcs nélkül csak egy puszta azonosító-választ ad, `{"app": "red-string"}`, meg azt a bizonyítékot, amit az app kér), így a gép más felhasználója a tábládat nem éri el, és az appot sem tudja egy hamis szerverrel megszemélyesíteni (az app csak olyan szervert fogad el, amelyik a kulcs ismeretét bizonyítja). Ez a védelem a kulcsot ismerő — azaz a te fiókod alatt futó — programok ellen nem véd. Ha a szervert fejlesztői módban, közvetlenül a klónból indítod (`redstring szerver`, kulcsfájl nélkül), az nincs kulccsal védve: ezt csak a saját gépeden, saját felelősségedre használd, közös Macen ne.

## Kutasd ki (opcionális)

A „Kutasd ki” funkció a témáidhoz forrásokat és ötleteket gyűjt, és javaslat-kártyaként teszi eléd (Elfogadom / Elvetem). Működéséhez kell:

- a [Claude Code](https://claude.com/claude-code) telepítve, és
- bejelentkezve (egyszer futtasd a `claude` parancsot a terminálban).

A funkció a **saját Claude-előfizetésedet** használja, és csak akkor küld bármit, ha használod: ilyenkor a kártya címe és alpontjai (alpontból indítva a kártya címe és az az alpont; összesen legfeljebb 600 karakter) a Claude Code-on át a Claude-hoz kerülnek; a csatolmányok és a többi kártya nem. a Strings nem kér és nem tárol hozzá kulcsot. Claude Code nélkül a gomb tiltott, mellette a teendő áll; minden más funkció működik. A telepítés után indítsd újra a Stringset.

## Frissítés

A 0.4.4.0-tól a Strings az appon belül frissíthető: **Beállítások (fogaskerék) → Névjegy → Frissítés keresése**, új verziónál **Frissítés és újraindítás**. Letölti az új csomagot, ellenőrzi az ellenőrző összegét, kilép, a telepítővel lecseréli magát (hibánál a régi marad), és újraindul; az eredményt a Névjegy tetején látod. Naponta egyszer magától is megnézi, van-e új verzió (ilyenkor pötty jelenik meg a fogaskeréken); ez a Beállításokban kikapcsolható. Ha a telepítés helye nem írható, vagy a 0.4.4.0-nál régebbi verziód van, futtasd újra az egysoros telepítőt. Parancssorból: `redstring frissites` (keresés) · `redstring frissites --telepit`.

## Adatok helye

Alapból minden adat a `~/RedString` mappában van, egyszerű fájlokban. A telepítés és a frissítés nem írja, az eltávolítás alapból nem törli. Mentés: másold le a mappát.

Az adatmappa máshová is mutatható:

- **Beállítások → adatmappa:** másik mappát választhatsz; a választást az app a `~/Library/Application Support/Strings/mappa.json` fájlban jegyzi, és a váltás az app következő indításakor lép életbe.
- **`redstring mappa`:** kiírja a most használt mappát (és a Beállításokban kért következő mappát, ha van). **`redstring mappa-alap`:** elfelejti a választást, és újra a `~/RedString` lesz az alap; csak a választást törli, adatot nem töröl és nem mozgat.
- A `REDSTRING_MAPPA` környezeti változó (vagy a `--mappa` kapcsoló) egy futásra felülbírálja mindkettőt. A `--mappa` mellett az író parancsok (`kartya`, `madzag`, `uj-tabla`, `csatol`, `felvesz`) csak már létező Strings-adatmappába írnak (van `tablak/` mappa érvényes táblával), újat nem hoznak létre, és rejtett (`.`-tal kezdődő) útkomponenst tartalmazó út (pl. `.claude`) nem fogadható el.
- **Egyetlen szabály minden adatmappa-forrásra** (alapmappa `~/RedString` szimlinkként is, `REDSTRING_MAPPA`, a `mappa.json` mutató, a `--mappa`, a Beállításokban a mappacsere és a visszaváltás az alapra, a kutató munkás): az út sem megadva, sem szimlinkek feloldása után nem tartalmazhat rejtett (`.`-tal kezdődő) mappát, és az adatmappa saját alkönyvtáraiban (`tablak`, `mentesek`, `csatolmanyok`, `kutatas`, `export`) semmi nem lehet szimlink, bármilyen mélyen (a lógó szimlink is hiba). Ha ez nem teljesül, a Strings hangos hibával megáll, és nem ír semmit.
- **A Markdown-tükör** (`tablak/<név>.md`) csak a Strings saját, azonosító fejléces fájlja: idegen fájlt (pl. egy meglévő `CLAUDE.md`-t) soha nem ír felül, és olyan nevű tábla nem hozható létre, amelynek a tükre memória- vagy utasításfájl neve lenne (kis- és nagybetűtől függetlenül: `claude`, `agents`, `agent`, `gemini`, `qwen`, `warp`, `skill`, `readme`).

Az `redstring export --ki <fájl>` csak még nem létező fájlra ír (`.canvas`, `.md` vagy `.json`); létezőt csak `--felulir`-ral cserél le.

## Eltávolítás

Az eltávolító a zip gyökerében, a kész appban (`<hely>/Strings.app/Contents/Resources/uninstall.sh`) és a klónban (`./uninstall.sh`) is megvan:

```
"/Applications/Strings.app/Contents/Resources/uninstall.sh"    # vagy ./uninstall.sh a klónból
```

Törli a Strings appot (a `telepites.json`-ban feljegyzett helyről, a `~/Applications` és a `/Applications` alól, vagy a `--cel <mappa>` mappából), a `redstring` parancs-linket (ha az erre az appra mutat) és a Strings saját Claude-skilljét (`~/.claude/skills/strings`, ha a Strings telepítette). A `--szaraz` csak kiírja, mit tenne. Leveszi az app saját állapotát is: a hitelesítő kulcsfájlt (`~/Library/Application Support/Strings/kulcs`) és a Beállításokban választott adatmappa jelölőjét (`mappa.json`). Az adatmappádat (a választottat sem) nem érinti; ha nem kell, töröld kézzel, vagy kérd a `--adat-torol` kapcsolóval (rákérdez; csak az alap `~/RedString` mappát törli).

## Fejlesztés és tesztek

A repó gyökeréből:

```
python3 -m pytest -q                        # szerver- és parancssori tesztek
node --test "tesztek/js/*.test.mjs"         # felület-logika
python3 tesztek/e2e/vegigjatszas.py --motor mind   # végigjátszás böngészőben (Playwright kell)
python3 -m pytest -q tesztek/test_install.py       # az install.sh próbája (ideiglenes HOME)
```

A szerver csak a Python alapkönyvtárát használja; a legkisebb támogatott Python a 3.9. Kész, önálló csomag építése: `scripts/build-release.sh` (eredmény: `dist/Strings-<verzió>-macos.zip`); a beépített Python licencanyaga az `app/licencek/` mappában van rögzítve (lásd a README-jét).

## Licenc

MIT, lásd a [LICENSE](LICENSE) fájlt. A kész csomag beépített Pythonja és az abban lévő harmadik fél komponensek (OpenSSL, Tcl/Tk, SQLite, …) saját licenc alatt állnak: lásd a csomagban a `THIRD-PARTY-NOTICES.txt` és a `LICENSES/` mappa tartalmát.
