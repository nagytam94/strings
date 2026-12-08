"""muveletek — a táblán végzett műveletek: azonosítók, végpont-nevek, a Markdown-kivonat (a parancs ezt olvassa és a tükör
ezt tartalmazza), a jelölt elemek listája, és az ügynök által feltett kártya.

Minden függvény a már ellenőrzött (`tarolo.ervenyesit`) táblával dolgozik, és a bemenetet nem módosítja helyben.
Csak stdlib, Python 3.9-kompatibilis.
"""
from __future__ import annotations

import copy
import os
import re
import secrets
from pathlib import Path
from urllib import parse

from . import csatolmany as _csatolmany
from . import linkek as _linkek
from . import tarolo

NEVTELEN_KARTYA = "(névtelen kártya)"
NEVTELEN_TU = "(névtelen)"
NEVTELEN_KERET = "(névtelen keret)"
JELLEG_JELZO = {"felteves": "feltevés", "ellentmond": "ellentmond"}
PONT_NEV_HOSSZ = 60
_ABC = "abcdefghijklmnopqrstuvwxyz0123456789"


def uj_azonosito(elotag: str) -> str:
    """`<elotag>-` + 10 véletlen karakter [a-z0-9] (pl. `k-a1b2c3d4e5`)."""
    return elotag.rstrip("-") + "-" + "".join(secrets.choice(_ABC) for _ in range(10))


def _tiszta(szoveg: object) -> str:
    """Egy soros alak: a szóköz-futamok és újsorok egyetlen szóközzé (a Markdown-lista szerkezete így nem törik)."""
    return " ".join(str(szoveg if szoveg is not None else "").split())


def _kartya_cim(kartya: dict) -> str:
    return _tiszta(kartya.get("cim")) or NEVTELEN_KARTYA


def _pont_hely(kartya: dict, pont: dict) -> str:
    szoveg = _tiszta(pont.get("szoveg"))
    if len(szoveg) > PONT_NEV_HOSSZ:
        szoveg = szoveg[:PONT_NEV_HOSSZ] + "…"
    return f"{_kartya_cim(kartya)} › {szoveg}"


def _kartyak_azon(tabla: dict) -> dict:
    return {k["id"]: k for k in tabla.get("kartyak", [])}


def _hely(kartyak: dict, vegpont: dict) -> str:
    """Egy kártya- vagy pont-végpont idézőjel nélküli neve (a „Jelölt” szakaszhoz és a `hol` mezőhöz)."""
    kartya = kartyak.get(vegpont.get("kartya"))
    if kartya is None:
        return "(hiányzó elem)"
    if "pont" in vegpont:
        pont = next((p for p in kartya.get("pontok", []) if p["id"] == vegpont["pont"]), None)
        return _pont_hely(kartya, pont) if pont else "(hiányzó elem)"
    return _kartya_cim(kartya)


def vegpont_neve(tabla: dict, vegpont: dict) -> str:
    """Emberi név egy madzag-végpontnak: „Cím” · „Cím › pontszöveg” · tű „címke”."""
    kartyak = _kartyak_azon(tabla)
    tuk = {t["id"]: t for t in tabla.get("tuk", [])}
    if "tu" in vegpont:
        tu = tuk.get(vegpont["tu"])
        return f"tű „{_tiszta(tu.get('cimke')) or NEVTELEN_TU}”" if tu else "„(hiányzó elem)”"
    return f"„{_hely(kartyak, vegpont)}”"


def _jelolesek_szoveg(azonositok: list, nevek: dict) -> str:
    return "".join(f"  [{nevek.get(j, j)}]" if i == 0 else f" [{nevek.get(j, j)}]" for i, j in enumerate(azonositok))


def csatolmany_sor(lk: dict, kep_alap: Path | None) -> str:
    """Egy link kivonat-sora. A csatolmányok az ügynök által megnyitható ÚTVONALLAL jelennek meg:
    `- fájl: <név> — <út>` · `- kép: <cím vagy „kép”> — <út a képtárban>` · a többi `- link [<típus>]: …`."""
    tipus = lk["tipus"]
    cim = _tiszta(lk.get("cim"))
    if tipus == "fajl":
        nev = cim or _tiszta(os.path.basename(lk["url"].rstrip("/"))) or _tiszta(lk["url"])
        return f"- fájl: {nev} — {_tiszta(lk['url'])}"
    if tipus == "kep":
        ut = str(Path(kep_alap) / lk["azon"]) if kep_alap is not None else lk["url"]
        return f"- kép: {cim or 'kép'} — {_tiszta(ut)}"
    return f"- link [{tipus}]: " + (f"{cim} — " if cim else "") + lk["url"]


def _keretben(keret: dict, px: float, py: float) -> bool:
    return keret["x"] <= px <= keret["x"] + keret["sz"] and keret["y"] <= py <= keret["y"] + keret["m"]


def keret_tagok(tabla: dict) -> dict:
    """A keretek tagsága (LEVEZETETT, nem tárolt): `{keret-id: {"kartyak": [id…], "tuk": [id…]}}`.

    Egy kártya akkor tagja a keretnek, ha a felső élének közepe (`x + szel/2`, `y`) a keret téglalapjában van (a szélek
    BENNE vannak: `x ≤ px ≤ x+sz`, `y ≤ py ≤ y+m`); egy tű akkor, ha a pontja (`x`, `y`) benne van. Több egymást fedő
    keretnél a `keretek[]` sorrendjében az ELSŐ találat számít (egy elem legfeljebb egy keret tagja). A kártya
    magassága nem kell hozzá. A tagok a tábla sorrendjében jönnek; minden keret szerepel (üres listával is)."""
    keretek = tabla.get("keretek") or []
    kimenet: dict = {c["id"]: {"kartyak": [], "tuk": []} for c in keretek}
    for k in tabla.get("kartyak", []):
        px, py = k["x"] + k.get("szel", 260) / 2, k["y"]
        c = next((c for c in keretek if _keretben(c, px, py)), None)
        if c is not None:
            kimenet[c["id"]]["kartyak"].append(k["id"])
    for t in tabla.get("tuk", []):
        c = next((c for c in keretek if _keretben(c, t["x"], t["y"])), None)
        if c is not None:
            kimenet[c["id"]]["tuk"].append(t["id"])
    return kimenet


def tu_szin(t: dict) -> str:
    """A tű színének kulcsa (hiánya = `piros`)."""
    return t.get("szin") if t.get("szin") in tarolo.SZINEK else "piros"


def madzag_szin(tabla: dict, m: dict) -> str:
    """A szabad madzag TÉNYLEGES színének kulcsa: a saját `szin` > az `a` vég tűje > a `b` vég tűje > `piros`."""
    if m.get("szin") in tarolo.SZINEK:
        return m["szin"]
    tuk = {t["id"]: t for t in tabla.get("tuk", [])}
    for vegpont in (m.get("a") or {}, m.get("b") or {}):
        if vegpont.get("tu") in tuk:
            return tu_szin(tuk[vegpont["tu"]])
    return "piros"


def _tu_sor(t: dict) -> str:
    cimke = _tiszta(t.get("cimke")) or NEVTELEN_TU
    szin = tu_szin(t)
    jelek = (["fő téma"] if t.get("meret") == "fo" else []) + ([tarolo.SZINEK[szin]] if szin != "piros" else [])
    if not jelek:
        return f"- {cimke}  ({t['id']})"
    return f"- tű „{cimke}” ({', '.join(jelek)})  ({t['id']})"


def kivonat(tabla: dict, kep_alap: Path | None = None) -> str:
    """A tábla Markdown-kivonata (szakasz csak akkor, ha van eleme; a kártyák a tábla sorrendjében; minden
    elem sora végén az azonosító zárójelben). Üres tábla → üres szöveg.

    `kep_alap`: a tábla képtára (`<adatmappa>/csatolmanyok/<tábla>`); ha megvan, a `kép` sorok abszolút útvonalat
    mutatnak (különben a `csatolmany/<azon>` relatív alakot). A fő tű (`meret: "fo"`) „(fő téma)” jelzést kap."""
    kartyak = tabla.get("kartyak", [])
    tuk = tabla.get("tuk", [])
    madzagok = tabla.get("madzagok", [])
    nevek = {j["id"]: j["nev"] for j in tabla.get("jelolesek", [])}
    kartya_azon = _kartyak_azon(tabla)
    ag_szulo: dict = {}           # gyerek-kártya → a szülő pont végpontja
    ag_gyerek: dict = {}          # (szülő-kártya, pont) → gyerek-kártya
    for m in madzagok:
        if m.get("fajta") == "ag":
            ag_szulo[m["b"]["kartya"]] = m["a"]
            ag_gyerek[(m["a"]["kartya"], m["a"]["pont"])] = m["b"]["kartya"]

    sorok: list = []
    if kartyak:
        sorok += ["## Kártyák", ""]
        for k in kartyak:
            fej = f"### {_kartya_cim(k)}" + (" (javaslat)" if k.get("javaslat") else "") \
                + _jelolesek_szoveg(k.get("jelolesek", []), nevek)
            if k.get("forras"):
                fej += f"  {{forrás: {_tiszta(k['forras'])}}}"
            fej += f"  ({k['id']})"
            if k["id"] in ag_szulo:
                fej += f"  ← szülő: {vegpont_neve(tabla, ag_szulo[k['id']])}"
            sorok.append(fej)
            for p in k.get("pontok", []):
                sor = "  " * p.get("szint", 0) + f"- {_tiszta(p.get('szoveg'))}"
                sor += _jelolesek_szoveg(p.get("jelolesek", []), nevek)
                gyerek = kartya_azon.get(ag_gyerek.get((k["id"], p["id"])))
                if gyerek is not None:
                    sor += f"  → gyerek-kártya: „{_kartya_cim(gyerek)}” ({gyerek['id']})"
                sorok.append(sor + f"  ({p['id']})")
            for lk in k.get("linkek", []):
                sorok.append(csatolmany_sor(lk, kep_alap))
            sorok.append("")
    if tuk:
        sorok += ["## Tűk"] + [_tu_sor(t) for t in tuk] + [""]
    sima = [m for m in madzagok if m.get("fajta", "madzag") != "ag"]
    if sima:
        sorok.append("## Madzagok")
        for m in sima:
            sor = f"- {vegpont_neve(tabla, m['a'])} — {vegpont_neve(tabla, m['b'])}"
            if m.get("cimke"):
                sor += f"  [{_tiszta(m['cimke'])}]"
            if m.get("jelleg") in JELLEG_JELZO:
                sor += f"  [{JELLEG_JELZO[m['jelleg']]}]"
            szin = madzag_szin(tabla, m)
            if szin != "piros":
                sor += f"  [{tarolo.SZINEK[szin]}]"
            if m.get("forras"):
                sor += f"  {{forrás: {_tiszta(m['forras'])}}}"
            sorok.append(sor)
        sorok.append("")
    if tabla.get("keretek"):
        tagok = keret_tagok(tabla)
        sorok.append("## Keretek")
        tu_nevek = {t["id"]: _tiszta(t.get("cimke")) or NEVTELEN_TU for t in tuk}
        for c in tabla["keretek"]:
            nevek_lista = [_kartya_cim(kartya_azon[kid]) for kid in tagok.get(c["id"], {}).get("kartyak", [])]
            nevek_lista += [f"tű „{tu_nevek[tid]}”" for tid in tagok.get(c["id"], {}).get("tuk", [])]
            sorok.append(f"- „{_tiszta(c.get('cim')) or NEVTELEN_KERET}”: " + (", ".join(nevek_lista) or "(üres)"))
        sorok.append("")
    for j in tabla.get("jelolesek", []):
        tetelek: list = []
        for k in kartyak:
            if j["id"] in k.get("jelolesek", []):
                tetelek.append(_kartya_cim(k))
            for p in k.get("pontok", []):
                if j["id"] in p.get("jelolesek", []):
                    tetelek.append(_pont_hely(k, p))
        if tetelek:
            sorok += [f"## {_tiszta(j['nev'])}"] + [f"- {t}" for t in tetelek] + [""]
    while sorok and sorok[-1] == "":
        sorok.pop()
    return "\n".join(sorok) + "\n" if sorok else ""


def jeloltek(tabla: dict, jeloles: str = "kutatas") -> list:
    """A `jeloles` azonosítójú jelölést viselő kártyák és pontok: {"hol", "kartya", "pont", "kapcsolatok"}.

    `kapcsolatok`: azoknak a madzagoknak (ágakkal együtt) a MÁSIK végpontja, amelyeknek az egyik vége pontosan
    ez a kártya / pont (a végpont nevével, mint a `vegpont_neve`)."""
    kartyak = _kartyak_azon(tabla)

    def kapcsolatok(vegpont: dict) -> list:
        kimenet = []
        for m in tabla.get("madzagok", []):
            if m["a"] == vegpont:
                kimenet.append(vegpont_neve(tabla, m["b"]))
            elif m["b"] == vegpont:
                kimenet.append(vegpont_neve(tabla, m["a"]))
        return kimenet

    talalatok: list = []
    for k in tabla.get("kartyak", []):
        if jeloles in k.get("jelolesek", []):
            vp = {"kartya": k["id"]}
            talalatok.append({"hol": _hely(kartyak, vp), "kartya": k["id"], "pont": None,
                              "kapcsolatok": kapcsolatok(vp)})
        for p in k.get("pontok", []):
            if jeloles in p.get("jelolesek", []):
                vp = {"kartya": k["id"], "pont": p["id"]}
                talalatok.append({"hol": _hely(kartyak, vp), "kartya": k["id"], "pont": p["id"],
                                  "kapcsolatok": kapcsolatok(vp)})
    return talalatok


def _lista_kell(ertek: object, hol: str) -> list:
    if not isinstance(ertek, (list, tuple)):
        raise tarolo.TablaHiba(f"{hol}: lista kell")
    return list(ertek)


_LINK_KULCSOK = ("cim", "kep", "azon")


def _foglalt_idk(tabla: dict) -> set:
    foglalt: set = set()
    for k in tabla.get("kartyak", []):
        foglalt.add(k["id"])
        foglalt.update(p["id"] for p in k.get("pontok", []))
        foglalt.update(lk["id"] for lk in k.get("linkek", []))
    foglalt.update(t["id"] for t in tabla.get("tuk", []))
    foglalt.update(m["id"] for m in tabla.get("madzagok", []))
    return foglalt


def _uj_id_gyar(foglalt: set):
    def uj_id(elotag: str) -> str:
        while True:
            azon = uj_azonosito(elotag)
            if azon not in foglalt:
                foglalt.add(azon)
                return azon
    return uj_id


def link_leiro_bol(azon_gyar, leiro: object, hol: str) -> dict:
    """Egy csatolmány-leíróból ({"tipus", "url", "cim"?, "azon"?, "kep"?}) kész link (új `l-…` azonosítóval)."""
    if not isinstance(leiro, dict) or not isinstance(leiro.get("tipus"), str) or not isinstance(leiro.get("url"), str):
        raise tarolo.TablaHiba(f"{hol}: {{tipus, url, …}} leíró kell")
    lk: dict = {"id": azon_gyar("l"), "url": leiro["url"], "tipus": leiro["tipus"]}
    for kulcs in _LINK_KULCSOK:
        if leiro.get(kulcs) is not None:
            lk[kulcs] = leiro[kulcs]
    return lk


KARTYA_VIZ_MARGO = 40            # vízszintes hézag az új és a meglévő kártyák közt
KARTYA_FGG_MARGO = 24            # függőleges hézag
KARTYA_OSZLOPOK = 4              # az új kártyák rácsának oszlopszáma (utána új sor)


CIM_KAR_PX = 9                   # ~ px / karakter a címben (14px, félkövér) — szándékosan bő
PONT_KAR_PX = 8                  # ~ px / karakter egy alpontban (13px) — szándékosan bő
PONT_BELSO_PX = 60               # alpont: a kártya belső térköze + a pötty
SZINT_BEHUZAS_PX = 16            # alpont-szintenkénti behúzás
SOR_MAG = 20                     # egy szövegsor (13–14px × 1.3–1.45 sormagasság, felfelé kerekítve)
KEP_MAG = 280                    # egy kép-előnézet (álló képnél is) a kártya szélességében
BIZTONSAG = 1.15                 # a becslés inkább fölé lő: a túlbecslés csak hézag, az alulbecslés átfedés


def _sorok(szoveg, kar_per_sor: int) -> int:
    """Hány megjelenített sor: a sortörések mentén darabolva, darabonként a tördelés felfelé kerekítve (min. 1)."""
    kar_per_sor = max(4, kar_per_sor)
    darabok = str(szoveg or "").split("\n")
    return sum(max(1, -(-len(d) // kar_per_sor)) for d in darabok)


def kartya_magassag(kartya: dict) -> float:
    """BECSÜLT magasság (a valódi a böngészőben dől el) — szándékosan FÖLÉ becsül. A kártya valódi SZÉLESSÉGÉBŐL (`szel`,
    a felhasználó átméretezheti) számolja a soronkénti karaktert; a cím és minden alpont a sortörések, a tördelés és a
    szint-behúzás szerint annyi sor, ahányat a felület kirajzol; a kép-csatolmány magas előnézet, a többi link egy sor.
    Alulbecslés = az új kártya rácsúszik a meglévőre."""
    szel = kartya.get("szel", 260) or 260
    cim = 40 + SOR_MAG * _sorok(kartya.get("cim", ""), int((szel - 24) / CIM_KAR_PX))
    pontok = 0
    for p in kartya.get("pontok", []):
        szoveg = p.get("szoveg", "") if isinstance(p, dict) else p
        szint = (p.get("szint", 0) if isinstance(p, dict) else 0) or 0
        kar = int((szel - PONT_BELSO_PX - SZINT_BEHUZAS_PX * szint) / PONT_KAR_PX)
        pontok += 6 + SOR_MAG * _sorok(szoveg, kar)
    linkek = sum(KEP_MAG if isinstance(lk, dict) and lk.get("tipus") == "kep" else 60 for lk in kartya.get("linkek", []))
    return (cim + pontok + linkek + 16) * BIZTONSAG


def _doboz(kartya: dict) -> tuple:
    return (kartya["x"], kartya["y"], kartya["x"] + kartya.get("szel", 260), kartya["y"] + kartya_magassag(kartya))


def _atfed(a: tuple, b: tuple) -> bool:
    """Két (x1, y1, x2, y2) téglalap átfed-e a margókkal együtt."""
    return (a[0] < b[2] + KARTYA_VIZ_MARGO and b[0] < a[2] + KARTYA_VIZ_MARGO
            and a[1] < b[3] + KARTYA_FGG_MARGO and b[1] < a[3] + KARTYA_FGG_MARGO)


def szabad_hely(kartyak: list, kartya: dict, kezdo: tuple) -> tuple:
    """Az új `kartya` (szel, pontok, linkek alapján) SZABAD helye: a `kezdo` pontból induló rácsban (oszlopokba tördelve,
    `KARTYA_OSZLOPOK` oszlop), az első olyan cella, ahol nem fedi a meglévő kártyák (becsült) téglalapját. Üres táblán a `kezdo`."""
    dobozok = [_doboz(k) for k in kartyak]
    szel, mag = kartya.get("szel", 260), kartya_magassag(kartya)
    lepes_x = szel + KARTYA_VIZ_MARGO
    lepes_y = max(mag, 160) + KARTYA_FGG_MARGO
    for sor in range(400):
        for oszlop in range(KARTYA_OSZLOPOK):
            x, y = _hatar(kezdo[0] + oszlop * lepes_x), _hatar(kezdo[1] + sor * lepes_y)
            if not any(_atfed((x, y, x + szel, y + mag), d) for d in dobozok):
                return x, y
    return kezdo[0], _hatar(max(d[3] for d in dobozok) + KARTYA_FGG_MARGO)


def kartya_hozzaad(tabla: dict, cim: str, pontok=(), linkek=(), jelolesek=(), forras: str | None = None,
                   csatolmanyok=()) -> tuple:
    """Új kártya a táblára → (új tábla, az új kártya azonosítója). A bemenetet nem módosítja; az eredmény átmegy az
    `ervenyesit`-en (érvénytelen bemenet: `TablaHiba`).

    `pontok`: szöveg vagy {"szoveg", "szint"}; `linkek`: URL-ek / helyi utak (a `linkek.felismer` sorolja be hálózat
    nélkül; a létező helyi fájl `fajl` lesz, a mappa `mappa`); `csatolmanyok`: kész link-leírók ({"tipus", "url",
    "cim"?, "azon"?, "kep"?} — pl. a `csatolmany_keszit` eredménye, id nélkül); `forras` megadásakor a kártya
    `uj: true`. Hely: SZABAD (átfedés nélküli) cella a nézet közepe körüli rácsban (`szabad_hely`); üres táblán a nézet közepe."""
    pontok = _lista_kell(pontok, "pontok")
    linkek_url = _lista_kell(linkek, "linkek")
    jelolesek = _lista_kell(jelolesek, "jelolesek")
    leirok = _lista_kell(csatolmanyok, "csatolmanyok")
    uj = copy.deepcopy(tabla)
    uj_id = _uj_id_gyar(_foglalt_idk(uj))

    nezet = uj.get("nezet") or {}
    kid = uj_id("k")
    kartya: dict = {"id": kid, "x": 0, "y": 0,
                    "szel": 260, "cim": cim, "jelolesek": jelolesek}
    if forras is not None:
        kartya["forras"] = forras
        kartya["uj"] = True
    kartya_pontok = []
    for i, p in enumerate(pontok):
        if isinstance(p, str):
            szoveg, szint = p, 0
        elif isinstance(p, dict):
            szoveg, szint = p.get("szoveg"), p.get("szint", 0)
        else:
            raise tarolo.TablaHiba(f"pontok[{i}]: szöveg vagy {{szoveg, szint}} kell")
        kartya_pontok.append({"id": uj_id("p"), "szoveg": szoveg, "szint": szint, "jelolesek": []})
    kartya["pontok"] = kartya_pontok
    kartya_linkek = []
    for i, url in enumerate(linkek_url):
        try:
            f = _linkek.helyi_besorol(_linkek.felismer(url))
        except _linkek.LinkHiba as exc:
            raise tarolo.TablaHiba(f"linkek[{i}]: {exc}") from exc
        helyi = f["tipus"] in ("mappa", "fajl")
        lk: dict = {"id": uj_id("l"), "url": f["azon"] if helyi else url.strip(), "tipus": f["tipus"]}
        for kulcs in _LINK_KULCSOK:
            if f[kulcs] is not None and not (f["tipus"] == "fajl" and kulcs == "azon"):
                lk[kulcs] = f[kulcs]
        kartya_linkek.append(lk)
    for i, leiro in enumerate(leirok):
        kartya_linkek.append(link_leiro_bol(uj_id, leiro, f"csatolmanyok[{i}]"))
    kartya["linkek"] = kartya_linkek
    kartya["x"], kartya["y"] = szabad_hely(uj.get("kartyak", []), kartya, (nezet.get("kx", 0) - 130, nezet.get("ky", 0) - 60))
    uj.setdefault("kartyak", []).append(kartya)
    return tarolo.ervenyesit(uj), kid


# ------------------------------------------------------------------------------------------ csatolás

_URL_SEMA = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")


def csatolmany_keszit(mappa: Path, tabla_nev: str, ertek: str) -> dict:
    """Egy csatolandó dolog (helyi út vagy URL) → link-leíró ({"tipus", "url", "cim"?, "azon"?, "kep"?}, id nélkül).

    Helyi KÉPfájl (PNG / JPEG / GIF / WebP a tartalom szerint) → másolat a tábla képtárába (`kep`); más fájl →
    `fajl`; mappa → `mappa`; URL → a `linkek.felismer` besorolása (HÁLÓZAT NÉLKÜL; a Pinterest-cím / bélyegkép
    csak az appban töltődik). A relatív út a futtatás mappájához képest értendő. Hibánál `TablaHiba`."""
    if not isinstance(ertek, str) or not ertek.strip():
        raise tarolo.TablaHiba("üres csatolmány")
    ertek = ertek.strip()
    if _URL_SEMA.match(ertek) and not ertek.lower().startswith("file://"):
        try:
            f = _linkek.felismer(ertek)
        except _linkek.LinkHiba as exc:
            raise tarolo.TablaHiba(str(exc)) from exc
        leiro = {"tipus": f["tipus"], "url": ertek}
        for kulcs in _LINK_KULCSOK:
            if f[kulcs] is not None:
                leiro[kulcs] = f[kulcs]
        return leiro
    if ertek.lower().startswith("file://"):
        try:
            ertek = _linkek.felismer(ertek)["azon"]
        except _linkek.LinkHiba as exc:
            raise tarolo.TablaHiba(str(exc)) from exc
    ut = os.path.abspath(os.path.expanduser(ertek))
    try:
        f = _linkek.helyi_besorol(_linkek.felismer(ut))
    except _linkek.LinkHiba as exc:
        raise tarolo.TablaHiba(str(exc)) from exc
    if not os.path.exists(ut):
        raise tarolo.TablaHiba(f"nincs ilyen út: {ut}")
    if f["tipus"] == "mappa":
        return {"tipus": "mappa", "url": ut}
    nev = (os.path.basename(ut) or ut)[:300]
    if _csatolmany.kep_e(ut):
        try:
            bajtok, _ = _csatolmany.kep_utbol(ut)
            kep = _csatolmany.kep_ment(mappa, tabla_nev, bajtok)
        except _csatolmany.CsatolmanyHiba as exc:
            raise tarolo.TablaHiba(f"a kép nem csatolható: {exc.uzenet}") from exc
        except OSError as exc:
            raise tarolo.TablaHiba(f"a kép mentése nem sikerült: {exc}") from exc
        return {"tipus": "kep", "url": kep["url"], "azon": kep["azon"], "cim": nev}
    return {"tipus": "fajl", "url": ut, "cim": nev}


def kartya_keres(tabla: dict, kulcs: str) -> dict:
    """A kártya azonosító (előnyben), majd a TÁROLT címmel PONTOSAN egyező cím szerint; ha nincs pontos egyezés, de a
    szóköz-összevont alak (`A  B` ≈ `A B`) EGY kártyára illik, az is elfogadott. Nincs → `TablaHiba`; több egyező →
    `TablaHiba` a találatok azonosítóival (a pontos egyezés mindig megelőzi az összevontat)."""
    nyers = kulcs if isinstance(kulcs, str) else ""
    kulcs = nyers.strip()
    if not kulcs:
        raise tarolo.TablaHiba("hiányzik a kártya (azonosító vagy pontos cím)")
    kartyak = tabla.get("kartyak", [])
    for k in kartyak:
        if k["id"] == kulcs:
            return k
    for talalatok in ([k for k in kartyak if k.get("cim") in (nyers, kulcs)],
                      [k for k in kartyak if _tiszta(k.get("cim")) == _tiszta(kulcs)]):
        if len(talalatok) == 1:
            return talalatok[0]
        if len(talalatok) > 1:
            lista = "; ".join(f"{k['id']}: {_kartya_cim(k)}" for k in talalatok)
            raise tarolo.TablaHiba(f"több kártya viseli ezt a címet ({len(talalatok)}) — add meg az azonosítót: {lista}")
    raise tarolo.TablaHiba(f"nincs ilyen kártya: {kulcs!r}")


def csatol_kartyara(tabla: dict, kartya_kulcs: str, leiro: dict) -> tuple:
    """A leírót (lásd `csatolmany_keszit`) a kártya linkjei végére teszi → (új tábla, kartya, link, hozzaadva).
    Azonos típusú és url-ű link már van → nem duplázza (`hozzaadva` = False). A bemenetet nem módosítja."""
    uj = copy.deepcopy(tabla)
    kartya = kartya_keres(uj, kartya_kulcs)
    for lk in kartya.get("linkek", []):
        if lk["tipus"] == leiro.get("tipus") and lk["url"] == leiro.get("url"):
            return uj, kartya, lk, False
    lk = link_leiro_bol(_uj_id_gyar(_foglalt_idk(uj)), leiro, "csatolmany")
    kartya.setdefault("linkek", []).append(lk)
    uj = tarolo.ervenyesit(uj)
    kartya = next(k for k in uj["kartyak"] if k["id"] == kartya["id"])
    return uj, kartya, next(x for x in kartya["linkek"] if x["id"] == lk["id"]), True


# ------------------------------------------------------------------------------------------ madzag

def madzag_hozzaad(tabla: dict, kulcs_a: str, kulcs_b: str, forras: str, cimke: str = "") -> tuple:
    """Madzag két MEGLÉVŐ kártya közé → (új tábla, a madzag azonosítója, a két kártya). Csak hozzáad: semmit nem
    töröl és nem ír át. Az új madzag `forras` + `uj: true` jelet kap (mint az ügynök kártyája). Hiba (`TablaHiba`):
    nincs / több egyező kártya, ugyanaz a kártya kétszer, a két kártya közt már fut madzag (vagy ág)."""
    uj = copy.deepcopy(tabla)
    a = kartya_keres(uj, kulcs_a)
    b = kartya_keres(uj, kulcs_b)
    if a["id"] == b["id"]:
        raise tarolo.TablaHiba(f"a madzag két vége ugyanaz a kártya: {a['id']} („{_kartya_cim(a)}”)")
    par = {a["id"], b["id"]}
    for m in uj.get("madzagok", []):
        if {m["a"].get("kartya"), m["b"].get("kartya")} == par and (m.get("fajta") == "ag" or not (m["a"].get("pont") or m["b"].get("pont"))):
            raise tarolo.TablaHiba(f"már van madzag e két kártya közt ({m['id']}): nem duplikálom")
    mid = _uj_id_gyar(_foglalt_idk(uj))("m")
    madzag: dict = {"id": mid, "a": {"kartya": a["id"]}, "b": {"kartya": b["id"]}, "cimke": cimke, "fajta": "madzag",
                    "forras": forras, "uj": True}
    uj.setdefault("madzagok", []).append(madzag)
    return tarolo.ervenyesit(uj), mid, (a, b)


# ------------------------------------------------------------------------------------------ felvétel

FELVETEL_CIM_MAX = 80
FELVETEL_PONT_MAX = 10
FELVETEL_PONT_HOSSZ = 400
FELVETEL_OSZLOP_TAVOLSAG = 340
FELVETEL_LEPCSO = 140


def felvetel_szovegbol(szoveg: str | None) -> tuple:
    """A felvett szövegből (cím | None, [alpont…]): a cím az első nem üres sor (≤ 80 karakter; ha levágtuk, a teljes
    sor az első alpont), a többi nem üres sor egy-egy alpont. Legfeljebb 10 alpont × 400 karakter; ami e fölött van,
    az hiba (a felvétel nem vág le szó nélkül)."""
    if szoveg is None or not szoveg.strip():
        return None, []
    sorok = [" ".join(s.split()) for s in szoveg.splitlines()]
    sorok = [s for s in sorok if s]
    elso = sorok[0]
    pontok = sorok[1:]
    if len(elso) > FELVETEL_CIM_MAX:
        pontok.insert(0, elso)
        elso = elso[:FELVETEL_CIM_MAX - 1].rstrip() + "…"
    if len(pontok) > FELVETEL_PONT_MAX or any(len(p) > FELVETEL_PONT_HOSSZ for p in pontok):
        raise tarolo.TablaHiba(f"a szöveg túl hosszú: legfeljebb {FELVETEL_PONT_MAX} alpont × "
                               f"{FELVETEL_PONT_HOSSZ} karakter fér el (a cím ≤ {FELVETEL_CIM_MAX})")
    return elso, pontok


def beerkezett_hely(tabla: dict) -> tuple:
    """A „Beérkezett” oszlop következő helye: a tábla (nem ügynök-tette, azaz `forras` nélküli) kártyáinak befoglaló
    téglalapjától 340-nel balra, a már ott lévő kártyák alatt 140-es lépcsővel; üres táblán (0, 0). Ha minden kártya
    ügynöktől való, az oszlop a legbaloldalibb kártya helye (így az oszlop nem csúszik tovább balra)."""
    kartyak = tabla.get("kartyak", [])
    if not kartyak:
        return 0, 0
    sajat = [k for k in kartyak if not k.get("forras")]
    if sajat:
        oszlop_x = min(k["x"] for k in sajat) - FELVETEL_OSZLOP_TAVOLSAG
        felso = min(k["y"] for k in sajat)
    else:
        oszlop_x = min(k["x"] for k in kartyak)
        felso = min(k["y"] for k in kartyak)
    oszlop_x = _hatar(oszlop_x)                          # a séma koordináta-határai közé (szélső kártyánál is)
    bent = [k for k in kartyak if abs(k["x"] - oszlop_x) < 1]
    return oszlop_x, _hatar(max(k["y"] for k in bent) + FELVETEL_LEPCSO if bent else felso)


def _hatar(ertek: float) -> float:
    return max(-tarolo.MAX_KOORD, min(tarolo.MAX_KOORD, ertek))


def _link_hoszt(url: str) -> str | None:
    try:
        host = parse.urlsplit(url.strip()).hostname
    except ValueError:
        return None
    return (host[4:] if host and host.startswith("www.") else host) or None


def felvesz(tabla: dict, szoveg: str | None, linkek=(), kepek=(), forras: str = "telegram") -> tuple:
    """Telefonról érkező tartalom → új kártya a „Beérkezett” oszlopba → (új tábla, a kártya azonosítója).

    `szoveg`: a cím + alpontok (lásd `felvetel_szovegbol`) · `linkek`: http(s) URL-ek (a `linkek.felismer` sorolja be,
    hálózat nélkül; helyi út nem fogadható) · `kepek`: kész `kep` link-leírók (`csatolmany_keszit` eredménye). Legalább
    egy tartalom kell. Cím szöveg nélkül: az első link hosztja, kép esetén „Kép”. `uj: true`, `forras`."""
    cim, pontok = felvetel_szovegbol(szoveg)
    linkek = _lista_kell(linkek, "linkek")
    kepek = _lista_kell(kepek, "kepek")
    if cim is None and not linkek and not kepek:
        raise tarolo.TablaHiba("nincs mit felvenni: szöveg, link vagy kép kell")
    for i, url in enumerate(linkek):
        if not isinstance(url, str) or not url.strip().lower().startswith(("http://", "https://")):
            raise tarolo.TablaHiba(f"linkek[{i}]: http(s) link kell")
    if cim is None:
        cim = (_link_hoszt(linkek[0]) if linkek else None) or "Kép"
    uj, kid = kartya_hozzaad(tabla, cim, pontok, linkek, (), forras, kepek)
    x, y = beerkezett_hely(tabla)
    kartya = next(k for k in uj["kartyak"] if k["id"] == kid)
    masok = [_doboz(k) for k in uj["kartyak"] if k["id"] != kid]
    mag, szel = kartya_magassag(kartya), kartya.get("szel", 260)
    for _ in range(2000):                                # a saját oszlopában marad, de lefelé tolódik, amíg átfed valamit
        if not any(_atfed((x, y, x + szel, y + mag), d) for d in masok):
            break
        y = _hatar(y + 40)
    kartya["x"], kartya["y"] = x, y
    return tarolo.ervenyesit(uj), kid
