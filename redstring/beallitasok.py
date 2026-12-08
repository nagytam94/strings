"""beallitasok — a Strings Beállítások-panelének szerver-oldala: a perzisztens beállítások, a Claude / AI-hozzáférés
állapota, az adatmappa adatai és a mappa-csere (MÁSOLÁSSAL).

A felület-beállítások (kinézet, mód, a Kutasd ki kapcsolója) az adatmappa `beallitasok.json` fájljában élnek. Az adatmappa
MAGA nem lehet ott: a választott mappa útját egy kis mutató-fájl őrzi a felhasználó könyvtárában (`tarolo.mutato_ut`),
amit a `tarolo.alap_mappa` olvas (a `REDSTRING_MAPPA` környezeti változó erősebb). A mappa-csere sosem mozgat és sosem töröl:
a táblákat, mentéseket, csatolt képeket és exportokat átmásolja az új mappába (ott meglévő fájlt nem ír felül), a régi
mappa érintetlen marad, a váltás az app újraindításakor lép életbe. Csak stdlib, Python 3.9-kompatibilis.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from . import tarolo

KINEZETEK = ("papir", "lime", "tegla", "zsalya", "riport")
MODOK = ("vilagos", "sotet", "rendszer")
ALAP = {"kinezet": "papir", "mod": "rendszer", "kutatas": True}
FAJL = "beallitasok.json"
MAX_FAJL = 20_000
# a mappa-csere ezeket másolja (a `kutatas/` a várakozó kérések és a munkás állapota: nem adat, nem visszük át)
MASOLT = ("tablak", "mentesek", "csatolmanyok", "export", FAJL)
SKILL_NEV = "strings"          # ~/.claude/skills/strings
PARANCS_CEL = "~/.local/bin"   # a `redstring parancs-telepites` alapcélja


class BeallitasHiba(ValueError):
    """Érvénytelen kérés (→ 400); a `kod` felülírható (409: a környezeti változó rögzíti a mappát)."""

    def __init__(self, uzenet: str, kod: int = 400) -> None:
        super().__init__(uzenet)
        self.kod = kod


# --------------------------------------------------------------------------------------- a beállítások fájlja

def _ut(mappa: Path) -> Path:
    return Path(mappa) / FAJL


def betolt(mappa: Path) -> tuple:
    """(beállítások, hiba): a fájl hiánya rendben (az alap érvényes); a SÉRÜLT / olvashatatlan / túl nagy / nem objektum /
    rossz típusú `kutatas` fájl `hiba` szöveget ad, és ilyenkor a kutatás KI van (fail-closed: egy sérült fájl nem kapcsolhatja
    vissza a korábban függő kérések futását). A kinézet / mód hibája csak kozmetikai: az alapra esik, nem kapcsolja ki a kutatást."""
    kimenet = dict(ALAP)
    hiba = None
    try:
        bajtok = tarolo._biztos_olvas(_ut(mappa))
        if bajtok is not None and len(bajtok) > MAX_FAJL:
            raise ValueError("túl nagy")
        obj = json.loads(bajtok.decode("utf-8")) if bajtok is not None else {}      # a 0 bájtos / csak szóköz fájl SÉRÜLT (json hiba), nem hiányzó
        if not isinstance(obj, dict):
            raise ValueError("nem objektum")
        if "kutatas" in obj and not isinstance(obj["kutatas"], bool):
            raise ValueError("a kutatas nem igaz / hamis")
    except (OSError, ValueError, UnicodeDecodeError, tarolo.TablaHiba, RecursionError) as exc:
        obj = {}
        hiba = f"a beállításfájl ({FAJL}) sérült vagy nem olvasható ({type(exc).__name__}) — a Kutasd ki addig ki van kapcsolva"
        kimenet["kutatas"] = False
    if obj.get("kinezet") in KINEZETEK:
        kimenet["kinezet"] = obj["kinezet"]
    if obj.get("mod") in MODOK:
        kimenet["mod"] = obj["mod"]
    if isinstance(obj.get("kutatas"), bool):
        kimenet["kutatas"] = obj["kutatas"]
    return kimenet, hiba


def olvas(mappa: Path) -> dict:
    """A beállítások (hiányzó fájl / ismeretlen kinezet → az alap; sérült fájl → az alap, DE `kutatas: false` — lásd `betolt`)."""
    return betolt(mappa)[0]


def fajl_hiba(mappa: Path) -> str | None:
    """A beállításfájl hibájának szövege (None: rendben vagy hiányzik) — a panel / egészség jelzi."""
    return betolt(mappa)[1]


def ir(mappa: Path, valtozas: object) -> dict:
    """Beállítás(ok) írása: csak az ismert kulcsok, csak érvényes értékekkel (különben `BeallitasHiba`). Az új állapotot adja."""
    if not isinstance(valtozas, dict) or not valtozas:
        raise BeallitasHiba("a törzs: {\"kinezet\"?: …, \"mod\"?: …, \"kutatas\"?: true|false}")
    ismeretlen = [k for k in valtozas if k not in ALAP]
    if ismeretlen:
        raise BeallitasHiba(f"ismeretlen beállítás: {', '.join(sorted(str(k)[:30] for k in ismeretlen))}")
    if "kinezet" in valtozas and valtozas["kinezet"] not in KINEZETEK:
        raise BeallitasHiba(f"a kinezet ezek egyike lehet: {', '.join(KINEZETEK)}")
    if "mod" in valtozas and valtozas["mod"] not in MODOK:
        raise BeallitasHiba(f"a mod ezek egyike lehet: {', '.join(MODOK)}")
    if "kutatas" in valtozas and not isinstance(valtozas["kutatas"], bool):
        raise BeallitasHiba("a kutatas igaz / hamis kell legyen")
    mappa = Path(mappa)
    tarolo.mkdir_0700(mappa)
    with tarolo._zar(mappa):
        uj = olvas(mappa)
        uj.update(valtozas)
        tarolo._atomi_ir(_ut(mappa), (json.dumps(uj, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    return uj


def kutatas_ki(mappa: Path) -> bool:
    """A Kutasd ki ki van-e kapcsolva a beállításokban (a környezeti változót a `kutatas` modul külön kezeli)."""
    return not olvas(mappa)["kutatas"]


# --------------------------------------------------------------------------------------- a Claude állapota

_claude_tar: dict = {"info": None, "fut": False}
_claude_zar = threading.Lock()


def _claude_felderit() -> dict:
    """A `claude` útja és verziója (lassú lehet: login-shell, `--version`) — háttérszálon hívjuk."""
    from . import kutatas
    ut = kutatas.claude_keres()
    if ut is None:
        return {"ut": None, "verzio": None}
    verzio = None
    try:
        p = subprocess.run([ut, "--version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           text=True, timeout=8, env=kutatas.kutato_kornyezet())
        sor = (p.stdout or "").strip().splitlines()
        if p.returncode == 0 and sor:
            verzio = sor[0][:80]
    except (OSError, subprocess.SubprocessError):
        verzio = None
    return {"ut": ut, "verzio": verzio}


def _claude_hatter() -> None:
    try:
        info = _claude_felderit()
    except Exception as exc:  # noqa: BLE001 — a háttérszál nem halhat meg csendben
        sys.stderr.write(f"[redstring] a claude-keresés hibára futott: {type(exc).__name__}: {str(exc)[:200]}\n")
        info = {"ut": None, "verzio": None}
    with _claude_zar:
        _claude_tar.update(info=info, fut=False)


def claude_info(frissit: bool = False):
    """A tárolt `{"ut", "verzio"}` (None, amíg a háttér-keresés nem végzett). `frissit`: törli a tárat és újraindítja a keresést.
    SOSEM VÁRAKOZIK."""
    with _claude_zar:
        if frissit:
            _claude_tar["info"] = None
        if _claude_tar["info"] is None and not _claude_tar["fut"]:
            _claude_tar["fut"] = True
            threading.Thread(target=_claude_hatter, daemon=True, name="claude-felderites").start()
        return _claude_tar["info"]


# ----------------------------------------------------------------------------------------- AI-hozzáférés

def _parancs_forras() -> Path:
    return Path(__file__).resolve().parent.parent / "bin" / "redstring"


def parancs_allapot() -> dict:
    """A `~/.local/bin/redstring` link: be van-e kötve (a MOSTANI telepítés burkolójára mutat) és a Claude-skill megvan-e."""
    link = Path(os.path.expanduser(PARANCS_CEL)) / "redstring"
    be = False
    try:
        be = link.is_symlink() and link.resolve() == _parancs_forras().resolve()
    except OSError:
        be = False
    skill = (Path.home() / ".claude" / "skills" / SKILL_NEV / "SKILL.md").is_file()
    return {"parancs": {"be": be, "ut": str(link), "ismeretlen_van": os.path.lexists(link) and not be},
            "skill": {"be": skill, "ut": str(Path.home() / ".claude" / "skills" / SKILL_NEV)}}


def parancs_bekot() -> dict:
    """A meglévő `redstring parancs-telepites` logika futtatása (a burkolón át: ami ott van, az a bekötés — a skill-ág is)."""
    forras = _parancs_forras()
    if not forras.is_file():
        raise BeallitasHiba("nincs burkoló a kódhoz — a parancs innen nem köthető be", 500)
    try:
        p = subprocess.run(["/bin/sh", str(forras), "parancs-telepites"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        raise BeallitasHiba("a parancs bekötése nem sikerült", 500) from None
    szoveg = ((p.stdout or "") + (p.stderr or "")).strip()
    return {"ok": p.returncode == 0, "uzenet": szoveg[:600], **parancs_allapot()}


# ------------------------------------------------------------------------------------------- az adatmappa

def _meret(mappa: Path) -> tuple:
    """(táblák száma, a másolt részek összmérete bájtban); szimlinket nem követ, 50 000 fájl fölött abbahagyja."""
    tablak = 0
    meret = 0
    db = 0
    mappa = Path(mappa)
    tabla_mappa = mappa / "tablak"
    if tabla_mappa.is_dir() and not tabla_mappa.is_symlink():
        try:
            tablak = sum(1 for f in tabla_mappa.glob("*.json") if tarolo.nev_rendben(f.name[:-5]) and not f.is_symlink())
        except OSError:
            tablak = 0
    for resz in MASOLT:
        ut = mappa / resz
        if ut.is_symlink() or not os.path.lexists(ut):
            continue
        if ut.is_file():
            meret += ut.lstat().st_size
            continue
        for gyoker, almappak, fajlok in os.walk(ut):
            almappak[:] = [d for d in almappak if not os.path.islink(os.path.join(gyoker, d))]
            for nev in fajlok:
                try:
                    st = os.lstat(os.path.join(gyoker, nev))
                except OSError:
                    continue
                if stat.S_ISREG(st.st_mode):
                    meret += st.st_size
                    db += 1
                    if db > 50_000:
                        return tablak, meret
    return tablak, meret


def adat_allapot(mappa: Path) -> dict:
    """A panel adat-képe. `kovetkezo`: a kért, de még nem érvényes mappa (az app újraindításakor lép életbe); `kovetkezo_alap`:
    a kérés az alapmappához való visszatérés; `valasztott`: van-e aktív választott mappa (van mit visszaállítani)."""
    tablak, meret = _meret(mappa)
    try:
        kov = tarolo.mutato_kovetkezo()
        valasztott = bool(tarolo.mutato_olvas())
    except tarolo.MappaHiba:                # sérült mutató: a panel nem dől el, a kérés-ágon a hiba hangos marad
        kov, valasztott = None, False
    kornyezeti = bool(os.environ.get("REDSTRING_MAPPA"))
    alap_ut = str(Path.home() / "RedString")
    if kov == tarolo.KOVETKEZO_ALAP:
        kov = alap_ut
    van_kovetkezo = bool(kov) and os.path.abspath(kov) != os.path.abspath(str(mappa)) and not kornyezeti
    return {"mappa": str(mappa), "tablak": tablak, "meret": meret, "kornyezeti": kornyezeti,
            "kovetkezo": kov if van_kovetkezo else None,
            "kovetkezo_alap": bool(van_kovetkezo and kov == alap_ut),
            "valasztott": valasztott and not kornyezeti}


# ---------------------------------------------------------------------------------------------- mappa-csere

def cel_ellenoriz(nyers: object, mostani: Path) -> Path:
    """A felhasználó által választott új mappa: létező, SAJÁT (uid), írható, nem symlink, a saját könyvtáron belül (a külső
    kötet — /Volumes — ebben a kiadásban nem választható), nem a Library-ben, nem a mostani mappa és nem fekszik vele egymásban. Különben `BeallitasHiba`."""
    if not isinstance(nyers, str) or not nyers or "\x00" in nyers or len(nyers) > 1000:
        raise BeallitasHiba("a törzs: {\"ut\": \"<abszolút mappa-út>\"}")
    ut = os.path.expanduser(nyers) if nyers.startswith("~") else nyers
    if not os.path.isabs(ut):
        raise BeallitasHiba("abszolút út kell")
    if os.path.islink(ut):
        raise BeallitasHiba("szimlinket nem fogadok el: válassz közvetlenül egy mappát")
    if not os.path.isdir(ut):
        raise BeallitasHiba("nincs ilyen mappa")
    try:
        feloldott = tarolo.adatmappa_ellenoriz(Path(ut))  # a közös ellenőrző (mint a CLI --mappa és az env / mutató): rejtett komponens, szimlinkes saját alfa
    except (tarolo.TablaHiba, tarolo.MappaHiba) as exc:
        raise BeallitasHiba(str(exc)) from None
    valodi = str(feloldott)                           # az ellenőrzés és minden további lépés ugyanazon a feloldott úton (nem normpath: az `alias/..`-t félrevinné)
    otthon = os.path.realpath(str(Path.home()))
    if not valodi.startswith(otthon + os.sep):
        if valodi.startswith("/Volumes" + os.sep):
            raise BeallitasHiba("külső meghajtón lévő mappa ebben a kiadásban még nem választható: válassz a saját mappádon belülit")
        raise BeallitasHiba("csak a saját mappádon belüli mappa választható")
    if valodi == os.path.join(otthon, "Library") or valodi.startswith(os.path.join(otthon, "Library") + os.sep):
        raise BeallitasHiba("a Library mappa nem választható adatmappának")
    try:
        if os.stat(valodi).st_uid != os.getuid():
            raise BeallitasHiba("csak a saját tulajdonú mappa választható")
    except OSError:
        raise BeallitasHiba("a mappa nem vizsgálható") from None
    if not os.access(valodi, os.W_OK | os.X_OK):
        raise BeallitasHiba("a mappába nem írhatsz")
    regi = os.path.realpath(str(mostani))
    if valodi == regi:
        raise BeallitasHiba("ez a mostani adatmappa")
    if valodi.startswith(regi + os.sep) or regi.startswith(valodi + os.sep):
        raise BeallitasHiba("az új mappa nem lehet a mostanin belül, és nem tartalmazhatja azt")
    return Path(valodi)


def _masol_fajl(forras: str, cel: str) -> bool:
    """Átmásol egy fájlt, DE meglévő célt nem ír felül (ideiglenes fájl → `os.link`, ami létező névre elbukik). Igaz, ha másolt."""
    if os.path.lexists(cel):
        return False
    fd, tmp = tempfile.mkstemp(prefix=".", suffix=".atmasol", dir=os.path.dirname(cel))
    os.close(fd)
    try:
        shutil.copyfile(forras, tmp)
        shutil.copystat(forras, tmp)
        try:
            os.link(tmp, cel)
        except FileExistsError:
            return False
        return True
    finally:
        if os.path.lexists(tmp):
            os.unlink(tmp)


def masol(regi: Path, uj: Path) -> dict:
    """A `MASOLT` részek másolása `regi` → `uj`. Soha nem mozgat, nem töröl, meglévő fájlt nem ír felül; szimlinket és nem
    közönséges fájlt kihagy. A forrás mappa zárja alatt fut (a mentések addig várnak). `{masolt, megvolt, kihagyott}`."""
    regi, uj = Path(regi), Path(uj)
    masolt = megvolt = kihagyott = 0
    tarolo.mkdir_0700(uj)
    with tarolo._zar(regi):
        for resz in MASOLT:
            forras = regi / resz
            if forras.is_symlink() or not os.path.lexists(forras):
                continue
            if os.path.islink(uj / resz) and not forras.is_file():
                kihagyott += 1                                          # a cél szimlinkje: nem követjük (a gyökéren kívülre írna)
                continue
            if forras.is_file():
                if _masol_fajl(str(forras), str(uj / resz)):
                    masolt += 1
                else:
                    megvolt += 1
                continue
            for gyoker, almappak, fajlok in os.walk(forras):
                almappak[:] = [d for d in almappak if not os.path.islink(os.path.join(gyoker, d))]
                rel = os.path.relpath(gyoker, regi)
                cel_mappa = uj / rel
                if os.path.islink(cel_mappa) or (os.path.lexists(cel_mappa) and not os.path.isdir(cel_mappa)):
                    kihagyott += 1                                      # a cél meglévő alkönyvtára szimlink / nem mappa: nem lépünk be
                    almappak[:] = []
                    continue
                tarolo.mkdir_0700(cel_mappa)
                for nev in fajlok:
                    if nev.startswith(".") and nev.endswith(".tmp"):
                        continue                                       # a tároló félkész ideiglenes fájlja
                    f = os.path.join(gyoker, nev)
                    try:
                        szabalyos = stat.S_ISREG(os.lstat(f).st_mode)
                    except OSError:
                        szabalyos = False
                    if not szabalyos:
                        kihagyott += 1
                        continue
                    if _masol_fajl(f, str(cel_mappa / nev)):
                        masolt += 1
                    else:
                        megvolt += 1
    return {"masolt": masolt, "megvolt": megvolt, "kihagyott": kihagyott}


def mappa_csere(mostani: Path, nyers_ut: object) -> dict:
    """A mappa-csere: ellenőrzés → másolás → a mutató átírása (a váltás az újraindításkor él). A régi mappa érintetlen."""
    if os.environ.get("REDSTRING_MAPPA"):
        raise BeallitasHiba("a REDSTRING_MAPPA környezeti változó rögzíti az adatmappát — a csere innen nem érhető el", 409)
    uj = cel_ellenoriz(nyers_ut, mostani)
    try:
        eredmeny = masol(mostani, uj)
    except OSError as exc:
        sys.stderr.write(f"[redstring] mappa-csere: {type(exc).__name__}: {str(exc)[:200]}\n")
        raise BeallitasHiba("az átmásolás nem sikerült (a célmappa nem írható, vagy elfogyott a hely); a mostani mappa érintetlen, "
                            "válassz másik mappát", 500) from None
    try:
        tarolo.mutato_ir(uj)
    except tarolo.MappaHiba as exc:
        raise BeallitasHiba(f"az átmásolás kész, de a választást nem tudtam elmenteni: {exc}", 500) from None
    except OSError:
        raise BeallitasHiba("az átmásolás kész, de a választást nem tudtam elmenteni", 500) from None
    return dict(eredmeny, mappa=str(uj), ujrainditas=True)


def mappa_alapra() -> dict:
    """„Vissza az alapmappához”: kétlépcsős, mint a csere (az app újraindításakor él). Csak a mutatót írja, adatot nem töröl."""
    if os.environ.get("REDSTRING_MAPPA"):
        raise BeallitasHiba("a REDSTRING_MAPPA környezeti változó rögzíti az adatmappát — a csere innen nem érhető el", 409)
    try:
        tarolo.mutato_alapra()
    except tarolo.MappaHiba as exc:
        raise BeallitasHiba(str(exc), 500) from None
    except OSError:
        raise BeallitasHiba("a választást nem tudtam elmenteni", 500) from None
    return {"mappa": str(Path.home() / "RedString"), "ujrainditas": True}


def finder_megnyito(ut: str) -> None:
    """Megnyitja a mappát a Finderben (`open`: nem futtat). Shell nélkül, időkorláttal."""
    subprocess.run(["/usr/bin/open", ut], timeout=5, check=True,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

