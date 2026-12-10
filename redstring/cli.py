"""cli — a `redstring` parancs: emberek, szkriptek és ügynökök innen olvassák a táblát és tesznek fel rá kártyát.

Kilépőkód: 0 rendben · 1 hiba (üzenet a stderr-re) · 2 használati hiba. Globális kapcsoló: `--mappa <út>`
(alap: `REDSTRING_MAPPA` vagy `~/RedString`) — az alparancs előtt és után is megadható. Csak stdlib.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

from . import VERZIO, export, frissites, kutatas, muveletek, szerver, tarolo


SZOVEG_BEMENET_MAX = 256 * 1024          # a `--szoveg -` bemenet felső határa (a hosszhatárok ettől függetlenül érvényesek)


def _hiba(uzenet: str) -> int:
    sys.stderr.write(f"redstring: hiba: {uzenet}\n")
    return 1


def _mappa(args: argparse.Namespace) -> Path:
    if args.mappa:
        return tarolo.kifejezett_mappa(args.mappa)       # ugyanaz a közös ellenőrzés, mint az env / mutató / alap forrásoknál
    return tarolo.alap_mappa()


def _mappa_kiir(args: argparse.Namespace) -> int:
    sys.stdout.write(f"{_mappa(args)}\n")
    kov = tarolo.mutato_kovetkezo()
    if kov and not os.environ.get("REDSTRING_MAPPA"):
        sys.stdout.write(f"következő (az app újraindítása után): {kov if kov != tarolo.KOVETKEZO_ALAP else str(Path.home() / 'RedString')}\n")
    return 0


def _mappa_alap(args: argparse.Namespace) -> int:
    """A mutató törlése (a hiányzó választott mappa miatti hibából kivezető út). Adatmappához nem nyúl; az alapmappát
    ugyanaz a teljes közös ellenőrzés vizsgálja (hibás alapra nem váltunk vissza)."""
    tarolo.mutato_visszaallit()
    sys.stdout.write(f"a választás törölve; a következő indítástól / parancstól: {Path.home() / 'RedString'}\n")
    return 0


def _tabla_olvas(args: argparse.Namespace):
    """(tábla, változat) vagy None — a hibát már kiírta."""
    try:
        return tarolo.olvas(_mappa(args), args.tabla)
    except FileNotFoundError:
        _hiba(f"nincs ilyen tábla: {args.tabla}")
    except tarolo.TablaHiba as exc:
        _hiba(str(exc))
    return None


def _json_ki(adat: object) -> None:
    sys.stdout.write(json.dumps(adat, ensure_ascii=False, indent=1) + "\n")


def _olvas(args: argparse.Namespace) -> int:
    olvasott = _tabla_olvas(args)
    if olvasott is None:
        return 1
    tabla = olvasott[0]
    if args.json:
        sys.stdout.write(tarolo.sorosit(tabla).decode("utf-8"))
        return 0
    torzs = muveletek.kivonat(tabla, _mappa(args) / "csatolmanyok" / args.tabla)
    sys.stdout.write(f"# {' '.join(tabla['cim'].split())}\n" + ("\n" + torzs if torzs else ""))
    return 0


def _jeloltek(args: argparse.Namespace) -> int:
    olvasott = _tabla_olvas(args)
    if olvasott is None:
        return 1
    talalatok = muveletek.jeloltek(olvasott[0], args.jeloles)
    if args.json:
        _json_ki(talalatok)
    elif not talalatok:
        sys.stdout.write("nincs jelölt elem\n")
    else:
        for t in talalatok:
            sys.stdout.write(f"- {t['hol']}\n")
            for k in t["kapcsolatok"]:
                sys.stdout.write(f"  ↔ {k}\n")
    return 0


def _alap_forras() -> str:
    """A parancsból feltett kártya forrása `--forras` nélkül: a `REDSTRING_FORRAS` környezeti változó, ha az sincs: `parancs`."""
    return (os.environ.get("REDSTRING_FORRAS") or "").strip()[:40] or "parancs"


def _kartya(args: argparse.Namespace) -> int:
    mappa = _mappa(args)
    try:
        if args.tabla == tarolo.ALAP_TABLA:
            tarolo.biztosit_alap(mappa)
        leirok = [muveletek.csatolmany_keszit(mappa, args.tabla, ut) for ut in (args.csatol or [])]
        eredmeny = tarolo.modosit(mappa, args.tabla, lambda t: muveletek.kartya_hozzaad(
            t, args.cim, args.pont or [], args.link or [], args.jeloles or [], args.forras or _alap_forras(), leirok))
    except FileNotFoundError:
        return _hiba(f"nincs ilyen tábla: {args.tabla} (a parancs nem hoz létre új táblát)")
    except tarolo.TablaHiba as exc:
        return _hiba(str(exc))
    sys.stdout.write(f"id: {eredmeny['eredmeny']}\nváltozat: {eredmeny['verzio']}\n")
    if eredmeny["tukor_hiba"]:
        sys.stderr.write(f"redstring: figyelmeztetés: a Markdown-tükör nem frissült ({eredmeny['tukor_hiba']})\n")
    return 0


def _felvesz(args: argparse.Namespace) -> int:
    """`redstring felvesz` — telefonról (Telegram) érkező szöveg / link / kép a „Beérkezett” oszlopba."""
    mappa = _mappa(args)
    forras = (args.forras or "telegram").strip()
    nyers = args.szoveg
    if nyers == "-":                                    # a szöveg a szabványos bemenetről (a parancssorba nem kerül)
        try:
            bajtok = sys.stdin.buffer.read(SZOVEG_BEMENET_MAX + 1)
            if len(bajtok) > SZOVEG_BEMENET_MAX:
                return _hiba(f"a bemeneti szöveg túl nagy (> {SZOVEG_BEMENET_MAX} bájt)")
            nyers = bajtok.decode("utf-8")
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            return _hiba(f"a szöveg a bemenetről nem olvasható (UTF-8 kell): {exc}")
    szoveg = nyers if nyers is not None and nyers.strip() else None
    if szoveg is None and not args.link and not args.kep:
        return _hiba("nincs mit felvenni: add meg a --szoveg, --link vagy --kep kapcsolók legalább egyikét")
    valasz: dict = {}

    def felvetel(t: dict) -> tuple:
        uj, kid = muveletek.felvesz(t, szoveg, args.link or [], kepek, forras)
        valasz["cim"] = next(k["cim"] for k in uj["kartyak"] if k["id"] == kid)
        return uj, kid

    try:
        if tarolo.aktualis_verzio(mappa, args.tabla) is None:           # kép másolása előtt: legyen tábla (az alapértelmezett is)
            return _hiba(f"nincs ilyen tábla: {args.tabla} (a parancs nem hoz létre új táblát)")
        kepek = []
        for ut in args.kep or []:
            leiro = muveletek.csatolmany_keszit(mappa, args.tabla, ut)
            if leiro["tipus"] != "kep":
                return _hiba(f"a --kep nem képfájl (PNG / JPEG / GIF / WebP): {ut}")
            kepek.append(leiro)
        eredmeny = tarolo.modosit(mappa, args.tabla, felvetel)
    except FileNotFoundError:
        return _hiba(f"nincs ilyen tábla: {args.tabla} (a parancs nem hoz létre új táblát)")
    except tarolo.TablaHiba as exc:
        return _hiba(str(exc))
    cim = " ".join(valasz["cim"].split()) or "(névtelen kártya)"
    sys.stdout.write(f"felvéve: „{cim}” ({eredmeny['eredmeny']}) → {args.tabla}\n")
    if eredmeny["tukor_hiba"]:
        sys.stderr.write(f"redstring: figyelmeztetés: a Markdown-tükör nem frissült ({eredmeny['tukor_hiba']})\n")
    return 0


def _kutatasok(args: argparse.Namespace) -> int:
    """`redstring kutatasok [--tabla N]` — a kutatás-kérések állapottal (előtte lusta söprés)."""
    mappa = _mappa(args)
    try:
        if args.tabla is not None:
            if not tarolo.nev_rendben(args.tabla):
                raise tarolo.TablaHiba(f"érvénytelen táblanév: {args.tabla!r}")
            tablak = [args.tabla]
        else:
            tablak = sorted({k["tabla"] for k in kutatas._mind(mappa)})
        kimenet = [(n, kutatas.kerelmek(mappa, n)) for n in tablak]
        plafon = kutatas.plafon(mappa)
    except (tarolo.TablaHiba, OSError) as exc:
        return _hiba(str(exc))
    if args.json:
        _json_ki({"keresek": [k for _, v in kimenet for k in v["keresek"]], "plafon": plafon})
        return 0
    van = False
    for nev, v in kimenet:
        for k in v["keresek"]:
            van = True
            sor = f"{k['id']}\t{nev}\t{k['allapot']}\t{k['kerve']}\t„{k['tema'][:60]}”"
            if k.get("eredmeny"):
                sor += f"\t→ {k['eredmeny']}"
            if k.get("hiba"):
                sor += f"\thiba: {k['hiba']}"
            sys.stdout.write(sor + "\n")
    if not van:
        sys.stdout.write("nincs kutatás-kérés\n")
    sys.stdout.write(f"plafon: ma {plafon['ma']}/{plafon['napi']} · várakozó {plafon['sor']}/{plafon['sor_max']}\n")
    return 0


def _kutat_munkas(args: argparse.Namespace) -> int:
    """Rejtett alparancs: a kutatás-munkás (zárral: ha fut már egy, azonnal kilép, rc=0). A szerver indítja."""
    db = kutatas.munkas(_mappa(args))
    sys.stdout.write(f"kutat-munkas: {db} kérés feldolgozva\n")
    return 0


def _csatol(args: argparse.Namespace) -> int:
    mappa = _mappa(args)
    valasz: dict = {}

    def csatolas(t: dict) -> tuple:
        uj, kartya, lk, hozzaadva = muveletek.csatol_kartyara(t, args.kartya, leiro)
        valasz.update(kartya=kartya, link=lk, hozzaadva=hozzaadva)
        return uj, None

    try:
        if tarolo.aktualis_verzio(mappa, args.tabla) is None:           # kép másolása előtt: legyen tábla
            return _hiba(f"nincs ilyen tábla: {args.tabla}")
        leiro = muveletek.csatolmany_keszit(mappa, args.tabla, args.ut)
        eredmeny = tarolo.modosit(mappa, args.tabla, csatolas)
    except FileNotFoundError:
        return _hiba(f"nincs ilyen tábla: {args.tabla}")
    except tarolo.TablaHiba as exc:
        return _hiba(str(exc))
    kartya, lk = valasz["kartya"], valasz["link"]
    cim = " ".join(str(kartya.get("cim") or "").split()) or "(névtelen kártya)"
    elotag = "csatolva" if valasz["hozzaadva"] else "már csatolva volt"
    sor = muveletek.csatolmany_sor(lk, mappa / "csatolmanyok" / args.tabla)[2:]
    sys.stdout.write(f"{elotag}: „{cim}” ({kartya['id']}) ← {sor}\nváltozat: {eredmeny['verzio']}\n")
    if eredmeny["tukor_hiba"]:
        sys.stderr.write(f"redstring: figyelmeztetés: a Markdown-tükör nem frissült ({eredmeny['tukor_hiba']})\n")
    return 0


def _madzag(args: argparse.Namespace) -> int:
    """`redstring madzag <kártya> <kártya>` — madzag két MEGLÉVŐ kártya közé; csak hozzáad, semmit nem töröl / ír át."""
    mappa = _mappa(args)
    valasz: dict = {}

    def kotes(t: dict) -> tuple:
        uj, mid, (a, b) = muveletek.madzag_hozzaad(t, args.kartya_a, args.kartya_b, args.forras or _alap_forras(), args.cimke or "")
        valasz.update(a=a, b=b)
        return uj, mid

    try:
        eredmeny = tarolo.modosit(mappa, args.tabla, kotes)
    except FileNotFoundError:
        return _hiba(f"nincs ilyen tábla: {args.tabla}")
    except tarolo.TablaHiba as exc:
        return _hiba(str(exc))
    nev = lambda k: " ".join(str(k.get("cim") or "").split()) or "(névtelen kártya)"
    sys.stdout.write(f"madzag: „{nev(valasz['a'])}” ({valasz['a']['id']}) — „{nev(valasz['b'])}” ({valasz['b']['id']})\n"
                     f"id: {eredmeny['eredmeny']}\nváltozat: {eredmeny['verzio']}\n")
    if eredmeny["tukor_hiba"]:
        sys.stderr.write(f"redstring: figyelmeztetés: a Markdown-tükör nem frissült ({eredmeny['tukor_hiba']})\n")
    return 0


def _tabla_nev_cimbol(cim: str) -> str:
    """Mint a felület `tablaNevbol`-ja: ékezetek le, kisbetű, a nem [a-z0-9] futamok `-`, ≤ 40."""
    s = unicodedata.normalize("NFD", cim)
    s = "".join(c for c in s if not unicodedata.category(c).startswith("M")).lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40].rstrip("-")


def _uj_tabla(args: argparse.Namespace) -> int:
    """`redstring uj-tabla "<cím>" [--nev ID]` — ÜRES tábla, ugyanazon az úton, mint az app „Új tábla…” gombja
    (`tarolo.ir`, új fájl: `elozo=None`). Csak hozzáad: létező táblát nem ír felül, semmit nem töröl / nevez át."""
    cim = " ".join(args.cim.split())[:60]
    if not cim:
        return _hiba("a tábla címe üres")
    nev = args.nev if args.nev is not None else _tabla_nev_cimbol(cim)
    if not tarolo.nev_rendben(nev):
        return _hiba(f"érvénytelen táblanév: {nev!r} (kisbetű, szám, kötőjel; ≤ 40 — add meg a --nev kapcsolóval)")
    mappa = _mappa(args)
    try:
        if nev == tarolo.ALAP_TABLA:
            tarolo.biztosit_alap(mappa)                 # a „fo” mindig létezzen; ha már van, az alábbi ütközik
        eredmeny = tarolo.ir(mappa, nev, tarolo.ures_tabla(cim), None)
    except tarolo.Utkozes:
        return _hiba(f"már van ilyen nevű tábla: {nev} (nem írom felül)")
    except tarolo.TablaHiba as exc:
        return _hiba(str(exc))
    sys.stdout.write(f"tábla: {nev}\nváltozat: {eredmeny['verzio']}\n")
    if eredmeny["tukor_hiba"]:
        sys.stderr.write(f"redstring: figyelmeztetés: a Markdown-tükör nem frissült ({eredmeny['tukor_hiba']})\n")
    return 0


def _export(args: argparse.Namespace) -> int:
    olvasott = _tabla_olvas(args)
    if olvasott is None:
        return 1
    mappa = _mappa(args)
    if args.ki:
        ut = Path(os.path.expanduser(args.ki))
    else:
        ut = export.alap_ut(mappa, args.tabla)
    try:
        # az alap cél (<adatmappa>/export/<név>.canvas) frissítése természetes; a --ki csak új célra
        kihagyott = export.kiir(ut, olvasott[0], felulir=bool(args.felulir) or not args.ki)
    except export.CelHiba as exc:
        return _hiba(str(exc))
    sys.stdout.write(f"{ut}\n")
    for k in kihagyott:
        sys.stdout.write(f"kihagyva: {k}\n")
    return 0


def _tablak(args: argparse.Namespace) -> int:
    lista = tarolo.lista(_mappa(args))
    if not lista:
        sys.stdout.write("nincs tábla\n")
    for t in lista:
        if "hiba" in t:
            sys.stdout.write(f"{t['nev']}\tHIBA: {t['hiba']}\n")
        else:
            sys.stdout.write(f"{t['nev']}\t{t['cim']}\t{t['kartyak']} kártya, {t['tuk']} tű, {t['madzagok']} madzag\n")
    return 0


def _mentesek(args: argparse.Namespace) -> int:
    try:
        lista = tarolo.mentesek(_mappa(args), args.tabla)
    except tarolo.TablaHiba as exc:
        return _hiba(str(exc))
    if not lista:
        sys.stdout.write("nincs mentés\n")
    for m in lista:
        ido = time.strftime("%Y-%m-%d %H:%M:%SZ", time.gmtime(m["ido"]))
        if "hiba" in m:
            sys.stdout.write(f"{m['id']}\t{ido}\tHIBA: {m['hiba']}\n")
        else:
            sys.stdout.write(f"{m['id']}\t{ido}\t{m['kartyak']} kártya, {m['tuk']} tű, {m['madzagok']} madzag\n")
    return 0


def _parancs_telepites(args: argparse.Namespace) -> int:
    """`redstring parancs-telepites [--cel MAPPA]` — a futó `bin/redstring` (a bundle-beli is) szimlinkje a célba.

    Meglévő célt csak akkor ír felül, ha az ugyanide mutat (idempotens); idegen fájlt / linket nem bánt."""
    forras = Path(__file__).resolve().parent.parent / "bin" / "redstring"
    if not forras.is_file():
        return _hiba(f"nincs burkoló a kódhoz: {forras}")
    cel_mappa = Path(os.path.abspath(os.path.expanduser(args.cel)))
    link = cel_mappa / "redstring"
    if os.path.lexists(link):
        if link.is_symlink() and link.resolve() == forras:
            sys.stdout.write(f"már megvan: {link} → {forras}\n")
        else:
            return _hiba(f"a cél már létezik és nem ide mutat, nem írom felül: {link}")
    else:
        try:
            cel_mappa.mkdir(parents=True, exist_ok=True)
            os.symlink(forras, link)
        except OSError as exc:
            return _hiba(f"a link nem hozható létre ({link}): {exc}")
        sys.stdout.write(f"link: {link} → {forras}\n")
    utak = [os.path.realpath(r) for r in os.environ.get("PATH", "").split(os.pathsep) if r]
    if os.path.realpath(cel_mappa) in utak:
        sys.stdout.write("a mappa rajta van a PATH-on: a `redstring` parancs használható\n")
    else:
        sys.stdout.write(f"a mappa NINCS a PATH-on — add hozzá (pl. a ~/.zshrc-be): export PATH=\"{cel_mappa}:$PATH\"\n")
    _skill_telepit()
    return 0


SKILL_JELZO = ".strings-telepitette"            # a mi telepítésünk jele a skill-mappában (ezt frissíthetjük, mást nem)


def _skill_forras() -> Path | None:
    gyoker = Path(__file__).resolve().parent.parent
    for ut in (gyoker / "skills" / "strings" / "SKILL.md", gyoker / "kiadas" / "publikus" / "skills" / "strings" / "SKILL.md"):
        if ut.is_file():
            return ut
    return None


def _skill_telepit() -> None:
    """A Claude-skill a `~/.claude/skills/strings/` alá, HA van Claude Code a gépen (`~/.claude` létezik). Csak MÁSOL
    (a bundle-be nem ír); meglévő, nem általunk tett skillt nem ír felül (szól), a sajátját frissíti. Hiba nem végzetes."""
    claude = Path.home() / ".claude"
    if not claude.is_dir():
        sys.stdout.write("nincs Claude Code a gépen (~/.claude): a skill telepítése kimarad\n")
        return
    forras = _skill_forras()
    if forras is None:
        sys.stderr.write("redstring: figyelmeztetés: a kódhoz nincs skill-fájl, a skill telepítése kimarad\n")
        return
    mappa = claude / "skills" / "strings"
    cel = mappa / "SKILL.md"
    uj = forras.read_bytes()
    try:
        if mappa.is_symlink() or (mappa.exists() and not mappa.is_dir()):
            ures, sajat = False, False
        elif mappa.is_dir():
            ures = not any(mappa.iterdir())
            sajat = (mappa / SKILL_JELZO).is_file() or (cel.is_file() and cel.read_bytes() == uj)
        else:
            ures, sajat = True, True
        if not (ures or sajat):
            sys.stderr.write(f"redstring: figyelmeztetés: a skill nem a miénk, nem írom felül: {mappa}\n")
            return
        if cel.is_file() and cel.read_bytes() == uj and (mappa / SKILL_JELZO).is_file():
            sys.stdout.write(f"skill már megvan: {cel}\n")
            return
        mappa.mkdir(parents=True, exist_ok=True)
        for nev, tartalom in ((SKILL_JELZO, f"strings {VERZIO}\n".encode()), ("SKILL.md", uj)):
            ideiglenes = mappa / f".{nev}.{os.getpid()}.tmp"
            ideiglenes.write_bytes(tartalom)
            os.replace(ideiglenes, mappa / nev)
    except OSError as exc:
        sys.stderr.write(f"redstring: figyelmeztetés: a skill nem telepíthető ({mappa}): {exc}\n")
        return
    sys.stdout.write(f"skill: {cel}\n")


def strings_fut(app: Path, ps_kimenet: str | None = None) -> bool:
    """Fut-e a `Strings.app` (a megadott telepítésből)? A `ps` minden `…/Strings.app/Contents/MacOS/Strings` végű útját a cél futtatható
    fájljával vetjük össze (eszköz + inode: más írásmód / szimlink is ugyanaz) — SZÖVEGET nem hasonlítunk. A `ps_kimenet` a tesztnek."""
    exe = Path(app) / "Contents" / "MacOS" / "Strings"
    try:
        cel = os.stat(exe)
    except OSError:
        return False                                  # nincs futtatható fájl: nincs mi fusson
    if ps_kimenet is None:
        try:
            ps_kimenet = subprocess.run(["ps", "-axo", "comm="], capture_output=True, text=True, timeout=15,
                                        stdin=subprocess.DEVNULL).stdout
        except (OSError, subprocess.SubprocessError):
            return True                               # nem eldönthető → biztonságból „fut” (a bootstrap kapuja is fail-closed)
    for sor in ps_kimenet.splitlines():
        ut = sor.strip()
        if ut.startswith("/") and ut.lower().endswith("/strings.app/contents/macos/strings"):
            try:
                if os.path.samestat(os.stat(ut), cel):
                    return True
            except OSError:
                return True                           # a futó folyamat útja nem vizsgálható: nem eldönthető → „fut”
    return False


def _frissites(args: argparse.Namespace) -> int:
    """`redstring frissites [--telepit]` — a legfrissebb kiadás keresése (a GitHub SHA256SUMS-ából); `--telepit`: letöltés + sha256,
    és ha a Strings nem fut, a bundle-beli bootstrap.sh-val (`--helyi`) a csere. Belső példányban semmi nem történik."""
    f = frissites.Frissito()
    if not f.elerheto():
        sys.stdout.write("a belső példány a telepit.sh-val frissül (ez a parancs csak a kiadott Strings.app-ban működik)\n")
        return 0
    try:
        a = f.keres()
        sys.stdout.write(f"mostani verzió: {a['verzio']}\n")
        if a["hiba"] or not a["legfrissebb"]:
            return _hiba(a["hiba"] or "a legfrissebb verzió nem állapítható meg")
        sys.stdout.write(f"legfrissebb:    {a['legfrissebb']}\n")
        if not a["uj"]:
            sys.stdout.write("naprakész.\n")
            return 0
        if not args.telepit:
            sys.stdout.write(f"Van újabb verzió. Frissítés: lépj ki a Stringsből, és futtasd: redstring frissites --telepit\n"
                             f"(kiadási jegyzet: {a['jegyzet_url']})\n")
            return 0
        sys.stdout.write("letöltés és ellenőrzés…\n")
        mappa = f.letoltes_mappa() / f.letolt()["verzio"]
    except frissites.FrissitesHiba as exc:
        return _hiba(exc.uzenet)
    sys.stdout.write(f"letöltve, az ellenőrző összeg egyezik: {mappa}\n")
    app = frissites.cel_app()
    bundle = frissites.futo_bundle()
    bootstrap = (bundle / "Contents" / "Resources" / "bootstrap.sh") if bundle is not None else None
    if app is None or bootstrap is None or not bootstrap.is_file():
        return _hiba("a telepített Strings.app nem található ebből a példányból, ezért nem tudom lecserélni; futtasd az egysoros "
                     f"telepítőt: {frissites.PARANCS}")
    if strings_fut(app):
        sys.stdout.write("A Strings fut — lépj ki belőle (⌘Q), aztán futtasd újra: redstring frissites --telepit\n"
                         "(a letöltés megvan és ellenőrzött, a csere a következő futásnál történik)\n")
        return 1
    sys.stdout.flush()
    rc = subprocess.run(["/bin/bash", str(bootstrap), "--helyi", str(mappa), "--cel", str(app.parent), "--nem-indit"],
                        stdin=subprocess.DEVNULL).returncode
    if rc == 0:
        sys.stdout.write("kész. Indítsd el a Stringset.\n")
    return rc


def _szerver(args: argparse.Namespace) -> int:
    # a mappát (és a „következő” mappa érvényesítését) a szerver maga oldja fel, a port lefoglalása UTÁN
    argv = ["--port", str(args.port)] + (["--mappa", str(_mappa(args))] if args.mappa else [])
    if args.idle is not None:
        argv += ["--idle", str(args.idle)]
    if args.szulo_pid is not None:
        argv += ["--szulo-pid", str(args.szulo_pid)]
    if args.web:
        argv += ["--web", args.web]
    return szerver.main(argv)


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="redstring", description="Strings — az ötlettábla olvasása és bővítése.")
    ap.add_argument("--mappa", default=None, metavar="ÚT", help="adatmappa (alap: REDSTRING_MAPPA vagy ~/RedString); rejtett (`.`-os) útkomponens nem fogadható el, és az író parancsok (kartya, madzag, uj-tabla, csatol, felvesz) kifejezett --mappával csak MÁR LÉTEZŐ adatmappába írnak (van `tablak/` érvényes táblával)")
    ap.add_argument("--version", action="version", version=f"redstring {VERZIO}")
    sub = ap.add_subparsers(dest="parancs", metavar="PARANCS", required=True)

    def alparancs(nev: str, fn, leiras: str) -> argparse.ArgumentParser:
        p = sub.add_parser(nev, help=leiras, description=leiras)
        p.add_argument("--mappa", default=argparse.SUPPRESS, metavar="ÚT", help="adatmappa (mint a globális kapcsoló)")
        p.set_defaults(fn=fn)
        return p

    def tabla_kapcsolo(p: argparse.ArgumentParser) -> None:
        p.add_argument("--tabla", default=tarolo.ALAP_TABLA, metavar="NÉV", help="a tábla neve (alap: fo)")

    p = alparancs("olvas", _olvas, "a tábla kivonata (Markdown), vagy a nyers JSON")
    tabla_kapcsolo(p)
    p.add_argument("--json", action="store_true", help="a nyers tábla-JSON")

    p = alparancs("jeloltek", _jeloltek, "a jelölt elemek a kapcsolataikkal")
    tabla_kapcsolo(p)
    p.add_argument("--jeloles", default="kutatas", metavar="ID", help="a jelölés azonosítója (alap: kutatas)")
    p.add_argument("--json", action="store_true", help="JSON-kimenet")

    p = alparancs("kartya", _kartya, "új kártya feltétele a táblára")
    p.add_argument("cim", help="a kártya címe")
    p.add_argument("--pont", action="append", metavar="SZÖVEG", help="alpont (többször is megadható)")
    p.add_argument("--link", action="append", metavar="URL", help="link (többször is megadható)")
    p.add_argument("--csatol", action="append", metavar="ÚT", help="csatolmány: helyi fájl · kép (másolat a képtárba) · "
                   "mappa · URL (többször is megadható)")
    p.add_argument("--jeloles", action="append", metavar="ID", help="jelölés azonosítója (többször is)")
    p.add_argument("--forras", default=None, metavar="NÉV",
                   help="ki teszi fel (alap: a REDSTRING_FORRAS környezeti változó, ha az sincs: `parancs`); a kártya `uj` jelölést kap")
    tabla_kapcsolo(p)

    p = alparancs("csatol", _csatol, "csatolmány egy meglévő kártyára: helyi fájl, kép (másolat a képtárba), mappa vagy URL")
    p.add_argument("kartya", help="a kártya azonosítója, vagy a PONTOS címe (több egyező cím: hiba, a találatokkal)")
    p.add_argument("ut", metavar="ÚT|URL", help="helyi út (fájl / kép / mappa) vagy URL (Pinterest, YouTube, web…)")
    tabla_kapcsolo(p)

    p = alparancs("madzag", _madzag, "madzag két MEGLÉVŐ kártya közé (csak hozzáad; az új madzag „ÚJ · forrás” jelet kap)")
    p.add_argument("kartya_a", metavar="KÁRTYA", help="az első kártya azonosítója, vagy a PONTOS címe (több egyező cím: hiba)")
    p.add_argument("kartya_b", metavar="KÁRTYA", help="a második kártya (azonosító vagy pontos cím)")
    p.add_argument("--cimke", default=None, metavar="SZÖVEG", help="a madzag címkéje: miért függ össze a kettő (≤ 200)")
    p.add_argument("--forras", default=None, metavar="NÉV",
                   help="ki köti (alap: a REDSTRING_FORRAS környezeti változó, ha az sincs: `parancs`)")
    tabla_kapcsolo(p)

    p = alparancs("uj-tabla", _uj_tabla, "új, ÜRES tábla (csak hozzáad; létezőt nem ír felül) — kimenet: a tábla azonosítója")
    p.add_argument("cim", help="a tábla címe (≤ 60)")
    p.add_argument("--nev", default=None, metavar="ID", help="a tábla azonosítója (alap: a címből; `[a-z0-9-]`, ≤ 40)")
    p.add_argument("--forras", default=None, metavar="NÉV", help="ki kéri (elfogadott a többi alparancs mintájára; a táblában nem tárolódik)")

    p = alparancs("felvesz", _felvesz, "telefonról érkező szöveg / link / kép felvétele a „Beérkezett” oszlopba")
    p.add_argument("--szoveg", default=None, metavar="SZÖVEG",
                   help="az első sor a kártya címe (≤ 80), a többi sor alpont (≤ 10 × 400); `-` = a szöveg a "
                        "szabványos bemenetről jön (UTF-8) — a gazda szövegét a parancssorba NEM szabad idézni")
    p.add_argument("--link", action="append", metavar="URL", help="http(s) link (többször is megadható)")
    p.add_argument("--kep", action="append", metavar="ÚT", help="képfájl (másolat a képtárba; többször is megadható)")
    p.add_argument("--forras", default=None, metavar="NÉV", help="a forrás jelzése (alap: telegram)")
    tabla_kapcsolo(p)

    p = alparancs("kutatasok", _kutatasok, "a „Kutasd ki” kérések állapottal (alap: az összes tábla)")
    p.add_argument("--tabla", default=None, metavar="NÉV", help="csak ennek a táblának a kérései")
    p.add_argument("--json", action="store_true", help="JSON-kimenet")

    p = sub.add_parser("kutat-munkas", description="a kutatás-munkás (a szerver indítja; zárral, egyszerre egy fut)")
    p.add_argument("--mappa", default=argparse.SUPPRESS, metavar="ÚT", help="adatmappa")
    p.set_defaults(fn=_kutat_munkas)

    p = alparancs("export", _export, "JSON Canvas export (Obsidian)")
    tabla_kapcsolo(p)
    p.add_argument("--ki", default=None, metavar="ÚT", help="célfájl: .canvas / .md / .json, csak NEM létező (alap: <adatmappa>/export/<név>.canvas)")
    p.add_argument("--felulir", action="store_true", help="a --ki cél felülírása, ha már létezik")

    alparancs("tablak", _tablak, "a táblák listája")

    p = alparancs("mentesek", _mentesek, "a tábla előzményei (legújabb elöl)")
    tabla_kapcsolo(p)

    alparancs("mappa", _mappa_kiir, "a most használt adatmappa útja (és a Beállításokban kért következő mappa, ha van)")
    alparancs("mappa-alap", _mappa_alap, "a választott adatmappa elfelejtése: újra a ~/RedString (CSAK a választást törli, adatot nem)")

    p = alparancs("parancs-telepites", _parancs_telepites, "a `redstring` parancs bekötése (szimlink a PATH-os mappába)")
    p.add_argument("--cel", default="~/.local/bin", metavar="MAPPA", help="a link mappája (alap: ~/.local/bin)")

    p = alparancs("frissites", _frissites, "frissítés keresése a GitHub-kiadásban (a kiadott Strings.app-ban); --telepit: letöltés, ellenőrzés, csere")
    p.add_argument("--telepit", action="store_true", help="a legfrissebb verzió letöltése + sha256-ellenőrzése, és ha a Strings nem fut, a csere "
                   "(a bundle-beli bootstrap.sh --helyi); ha fut, kiírja, hogy lépj ki belőle")

    p = alparancs("szerver", _szerver, "a HTTP-szerver előtérben")
    p.add_argument("--port", type=int, default=szerver.ALAP_PORT, help=f"port (alap: {szerver.ALAP_PORT})")
    p.add_argument("--idle", type=float, default=None, metavar="MP", help="ennyi másodperc kérés nélkül leáll")
    p.add_argument("--szulo-pid", type=int, default=None, metavar="N", help="az N folyamat megszűnésekor leáll")
    p.add_argument("--web", default=None, metavar="ÚT", help="a felület mappája (alap: a repó web/ mappája)")
    return ap


IRO_ALPARANCSOK = ("kartya", "madzag", "uj-tabla", "csatol", "felvesz")      # adatot írnak: kifejezett --mappa csak meglévő adatmappa


def _mappa_kapcsolo_ellenoriz(args: argparse.Namespace) -> int | None:
    """A KIFEJEZETT `--mappa` (globális vagy alparancs-szintű) védelme; hibakód, ha elutasítandó, különben None.
    (a) rejtett útkomponens (`.claude`, `.config` …) sehol nem adatmappa; (b) író alparancs nem hoz létre új adatfát: csak már
    létező, érvényes adatmappába ír (van `tablak/` érvényes táblával). Az aktív / alap mappa (env, mutató, ~/RedString) változatlan."""
    kert = getattr(args, "mappa", None)
    if not kert:
        return None
    try:
        tarolo.kifejezett_mappa(kert)                    # a közös ellenőrző (rejtett komponens, szimlinkes saját alfa): minden alparancsnál
    except (tarolo.TablaHiba, tarolo.MappaHiba) as exc:
        return _hiba(f"a --mappa nem fogadható el; semmit nem írtam. {exc}")
    if getattr(args, "parancs", None) in IRO_ALPARANCSOK:
        ok = tarolo.adatmappa_hiba(tarolo.kifejezett_mappa(kert))
        if ok:
            return _hiba(f"a --mappa nem létező / érvénytelen Strings-adatmappa ({kert}: {ok}); író parancs kifejezett "
                         "--mappával nem hoz létre új adatmappát, semmit nem írtam. Az alapmappához hagyd el a --mappa-t.")
    return None


def main(argv: list | None = None) -> int:
    """A parancs belépési pontja → kilépőkód."""
    args = _parser().parse_args(argv)
    elutasitas = _mappa_kapcsolo_ellenoriz(args)
    if elutasitas is not None:
        return elutasitas
    try:
        return args.fn(args)
    except tarolo.TablaHiba as exc:
        return _hiba(str(exc))
    except tarolo.MappaHiba as exc:
        return _hiba(str(exc))
    except OSError as exc:
        return _hiba(f"fájlrendszer-hiba: {exc}")


def _utf8() -> None:
    """A szabványos kimenet UTF-8 legyen akkor is, ha a környezet nyelvi beállítása ASCII."""
    for folyam in (sys.stdout, sys.stderr):
        try:
            folyam.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


if __name__ == "__main__":
    _utf8()
    sys.exit(main())
