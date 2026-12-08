"""export — a tábla JSON Canvas 1.0 exportja (Obsidian megnyitja).

Az export VESZTESÉGES: a jelölések a kártyán, a rögzítés, az ág fajtája (a nyílvégen kívül) és a pont-kötés
pontossága nem fér a formátumba. Az önhurkos él (mindkét vége ugyanarra a csomópontra esik) kimarad, és a
`kihagyott` listába kerül. Csak stdlib, Python 3.9-kompatibilis.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from . import muveletek, tarolo

# A szín-kulcs → JSON Canvas szín: a hat előre definiált (1 piros, 2 narancs, 3 sárga, 4 zöld, 5 türkiz, 6 lila),
# a kék és a szürke nincs közte, ezekre a spec szerinti hex-szín megy.
CANVAS_SZIN = {"piros": "1", "narancs": "2", "sarga": "3", "zold": "4", "turkiz": "5", "lila": "6",
               "kek": "#3b6fb6", "szurke": "#8a8a8a"}

TU_SZEL = 160
TU_MAG = 60
NEVTELEN_KARTYA = "(névtelen kártya)"


def _sor(szoveg: object) -> str:
    return " ".join(str(szoveg if szoveg is not None else "").split())


def _link_cel(url: str) -> str:
    """A Markdown-link célja: szóköz és zárójel százalékkódolva (a helyi utak szóközösek lehetnek)."""
    return url.replace(" ", "%20").replace("(", "%28").replace(")", "%29")


def _kartya_szoveg(kartya: dict, jelolesek: dict) -> str:
    sorok = [_sor(kartya.get("cim")) or NEVTELEN_KARTYA]
    for p in kartya.get("pontok", []):
        sor = "  " * p.get("szint", 0) + "- " + _sor(p.get("szoveg"))
        for j in p.get("jelolesek", []):
            sor += f" [{jelolesek.get(j, j)}]"
        sorok.append(sor)
    for lk in kartya.get("linkek", []):
        cimke = (_sor(lk.get("cim")) or lk["url"]).replace("[", "(").replace("]", ")")
        sorok.append(f"[{cimke}]({_link_cel(lk['url'])})")
    return "\n".join(sorok)


def canvas(tabla: dict) -> tuple:
    """(`{"nodes": […], "edges": […]}`, a kihagyott elemek magyar leírása)."""
    jelolesek = {j["id"]: j["nev"] for j in tabla.get("jelolesek", [])}
    csomopontok: list = []
    kozep: dict = {}              # csomópont-id → (x, y) középpont
    kartya_cim: dict = {}
    for k in tabla.get("kartyak", []):
        x, y, szel = int(round(k["x"])), int(round(k["y"])), int(round(k.get("szel", 260)))
        mag = max(60, 44 + 22 * (len(k.get("pontok", [])) + len(k.get("linkek", []))))
        csomopontok.append({"id": k["id"], "type": "text", "x": x, "y": y, "width": szel, "height": mag,
                            "text": _kartya_szoveg(k, jelolesek)})
        kozep[k["id"]] = (x + szel / 2, y + mag / 2)
        kartya_cim[k["id"]] = _sor(k.get("cim")) or NEVTELEN_KARTYA
    for t in tabla.get("tuk", []):
        x, y = int(round(t["x"] - TU_SZEL / 2)), int(round(t["y"] - TU_MAG / 2))
        csomopontok.append({"id": t["id"], "type": "text", "text": "📌 " + _sor(t.get("cimke")), "x": x, "y": y,
                            "width": TU_SZEL, "height": TU_MAG,
                            "color": CANVAS_SZIN[muveletek.tu_szin(t)]})
        kozep[t["id"]] = (x + TU_SZEL / 2, y + TU_MAG / 2)
        kartya_cim[t["id"]] = "tű " + (_sor(t.get("cimke")) or "(névtelen)")

    elek: list = []
    kihagyott: list = []
    for m in tabla.get("madzagok", []):
        honnan = m["a"].get("kartya") or m["a"].get("tu")      # a pont-végpont a KÁRTYÁJÁRA esik vissza
        hova = m["b"].get("kartya") or m["b"].get("tu")
        if honnan == hova:
            kihagyott.append(f"a(z) {m['id']} madzag kimaradt: mindkét vége ugyanarra a csomópontra esik "
                             f"(„{kartya_cim.get(honnan, honnan)}”)")
            continue
        dx = kozep[hova][0] - kozep[honnan][0]
        dy = kozep[hova][1] - kozep[honnan][1]
        if abs(dx) >= abs(dy):
            oldal_ki, oldal_be = ("right", "left") if dx >= 0 else ("left", "right")
        else:
            oldal_ki, oldal_be = ("bottom", "top") if dy > 0 else ("top", "bottom")
        el = {"id": m["id"], "fromNode": honnan, "fromSide": oldal_ki, "toNode": hova, "toSide": oldal_be}
        if m.get("fajta", "madzag") == "ag":
            el["toEnd"] = "arrow"
        else:
            el["toEnd"] = "none"
            el["color"] = CANVAS_SZIN[muveletek.madzag_szin(tabla, m)]
        if m.get("cimke"):
            el["label"] = m["cimke"]
        elek.append(el)
    return {"nodes": csomopontok, "edges": elek}, kihagyott


class CelHiba(ValueError):
    """Az export célja nem megengedett (kiterjesztés, vagy már létezik és nincs `felulir`)."""


KIMENET_KITERJESZTESEK = (".canvas", ".md", ".json")


def cel_feloldott(ut: Path) -> Path:
    """Az export célútja EGYSZER feloldva (`~`, szülőmappa realpath-szal; a fájlnév marad): erre az útra megy az ellenőrzés ÉS az írás.
    Hiba (`CelHiba`): rejtett (`.`-tal kezdődő) komponens a megadott vagy a feloldott úton (pl. `~/.claude/…`, `.skip/../x.md`), vagy
    foglalt nevű `.md` (`CLAUDE.md`, `AGENTS.md`, `README.md` … kis-nagybetűtől függetlenül: egy program magától betöltené)."""
    nyers = os.path.expanduser(str(ut))
    if not os.path.isabs(nyers):
        nyers = os.path.join(os.getcwd(), nyers)
    feloldott = Path(os.path.realpath(os.path.dirname(nyers))) / os.path.basename(nyers)
    for alak in (nyers, str(feloldott)):
        resz = tarolo.rejtett_komponens(alak)
        if resz:
            raise CelHiba(f"az export célja rejtett mappát / fájlt tartalmaz ({resz}): {ut}. Ilyenbe nem írok "
                          "(a `.claude`, `.config` stb. tartalmát más programok betölthetik).")
    if feloldott.suffix.lower() == ".md" and tarolo.nev_foglalt(feloldott.stem):
        raise CelHiba(f"az export célja foglalt nevű fájl ({feloldott.name}): memória- / utasításfájl neve — válassz másik nevet.")
    return feloldott


def kiir(ut: Path, tabla: dict, felulir: bool = True) -> list:
    """Atomian kiírja a Canvas-fájlt (tabulátoros behúzás, mint az Obsidian); visszaadja a kihagyottak listáját.
    A cél szülőmappája már létezzen (az alap `<adatmappa>/export/` mappát a hívó készíti).
    `felulir=False`: csak NEM létező célra ír (az atomi létrehozás `link`-kel: a verseny sem írhat felül — a lógó
    szimlink is „létezik”), (mindig csak `.canvas` / `.md` / `.json` kiterjesztésre: a `--ki ~/.zshenv` ne férjen át)."""
    ut = Path(ut)
    if ut.suffix.lower() not in KIMENET_KITERJESZTESEK:
        raise CelHiba(f"az export célja .canvas, .md vagy .json fájl legyen (a megadott kiterjesztése: {ut.suffix or 'nincs'}): {ut}")
    ut = cel_feloldott(ut)                                  # innentől az ellenőrzés és az írás ugyanazon a feloldott úton
    if not felulir:
        if os.path.lexists(ut):
            raise CelHiba(f"a cél már létezik, nem írom felül (--felulir kell hozzá): {ut}")
    adat, kihagyott = canvas(tabla)
    bajtok = (json.dumps(adat, ensure_ascii=False, indent="\t") + "\n").encode("utf-8")
    fd, tmp_nev = tempfile.mkstemp(prefix=f".{ut.name}.", suffix=".tmp", dir=ut.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(bajtok)
        if felulir:
            os.replace(tmp_nev, ut)
        else:
            try:
                os.link(tmp_nev, ut)                    # nem létező célra atomian; létezőre FileExistsError
            except FileExistsError:
                raise CelHiba(f"a cél már létezik, nem írom felül (--felulir kell hozzá): {ut}") from None
    finally:
        if os.path.lexists(tmp_nev):
            os.unlink(tmp_nev)
    return kihagyott


def alap_ut(mappa: Path, nev: str) -> Path:
    """Az alap célfájl: `<adatmappa>/export/<név>.canvas` (a mappát 0700 módban létrehozza)."""
    mappa = tarolo.alkonyvtarak_ellenoriz(Path(mappa))
    tarolo.alfa_mely(mappa, "export")                       # futás közben betett mély szimlink (export/a/b/link) is hangos hiba
    tarolo.mkdir_0700(mappa / "export")
    return mappa / "export" / f"{nev}.canvas"
