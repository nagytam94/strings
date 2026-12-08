#!/usr/bin/env python3
"""A pöttyrács KÉPKOCKA-IDEJE: a nézet mozgása (nagyítás, pásztázás) sima marad a legnagyobb ablakon, a legsűrűbb állásban is.

A kérés: „a mozgások legyenek smooth-ak, nem darabosak”. A rács minden képkockán újrarajzolódik (web/js/rajz.js `racsRajzol`); a
költsége a látható pöttyök számával nő (kicsinyítéskor és nagy ablakon sok). Ezt a VALÓDI WKWebView-ban mérjük (macOS, `swiftc`;
`racs_ido_wk.swift`; a mérő JS: `racs_ido_meres.js`). Fej nélküli Chromium + WebKit csak a szerkezetet őrzi (2560×1440: a ritkított
rács a világ rácsán ül, a pöttyszám a korláton belül) — a képkocka-időt a fej nélküli motorok szoftveres rasztere miatt NEM mérjük velük.

Mit rögzít (kapu) a WKWebView-ban, ablakméretenként (1440×900, 2560×1440), z = 0,5 / 1 / 3 pásztázás és a 0,5 ↔ 3 nagyítás:
  * a rács SAJÁT ideje (a `racsRajzol` JS-ideje, külön mérve): medián és p95 kemény korláton belül;
  * a pöttyszám / a `d` attribútum hossza (a DOM-teher): kemény korlát;
  * a rAF-időköz: lazább korlát (a gép terhelt, lapozó): kártyák nélkül p95 ≤ 25 ms; kártyákkal a rács a rács nélküli mediánhoz
    képest legfeljebb +5 ms (a kártyák saját költsége NEM ennek a próbának a dolga);
  * pozitív kontroll: a mesterségesen +30 ms-ra lassított rács a mérőn PIROS (a rács saját ideje és a rAF is látja).

    python3 tesztek/e2e/racs_ido_proba.py [--web <web-mappa>] [--tabla] [--csak-szerkezet] [--meret 1440x900,2560x1440] [--ms 1500]

`--tabla`: csak kiírja a mérés teljes táblázatát (nem kapu). Kilépőkód: 0 = rendben; 1 = hiba; 2 = nem tudott lefutni.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from redstring import szerver, tarolo  # noqa: E402

ISMETLES = 3                    # a mérés ismétlése (A/B váltakozva), a medián számít
AKTAK = 48                      # a táblán lévő kártyák száma (6 × 8 rács)
# ── korlátok ──
# KEMÉNY (determinisztikus; a gép terhelésétől nem függ): a rács saját JS-ideje és a pöttyszám / geometria mérete.
RACS_MED_MAX = 2.0              # ms — a `racsRajzol` saját ideje (20 hívás átlaga), medián; mért: ~0,05
RACS_P95_MAX = 3.0              # ms — ugyanaz, p95
PONT_MAX = 13500                # a kirajzolt pöttyök száma, MINDEN állásban (a rács korlátja 12 000; a régi: 25 680 a 2560×1440 / z = 0,5-nél)
D_HOSSZ_MAX = 30000             # a rács geometriája (a `d` attribútum), karakter
# LAZA (ütemezés-függő; a terhelt, lapozó gépen ingadozik): a rAF-időköz.
RAF_TISZTA_P95_MAX = 25.0       # ms — a kártyák nélküli táblán (a rács tisztán) a rAF p95-je; a 60 Hz-es képkocka ~17 ms
RAF_ROMLAS_MAX = 5.0            # ms — kártyákkal, z = 0,5 pásztázás: a rács a rács nélküli rAF-mediánhoz képest ennyivel romolhat (mért régi: +6, új: +2)
KONTROLL_MIN = 20.0             # ms — a +30 ms-os lassítás a rács saját idejében legalább ennyit mutasson (medián)
KONTROLL_RAF = 10.0             # ms — és a rAF-mediánja legalább ennyivel romoljon


def minta_tabla() -> dict:
    t = tarolo.ures_tabla("Rács-idő próba")
    t["nezet"] = {"kx": 0, "ky": 0, "nagyitas": 1}
    kartyak = []
    for i in range(AKTAK):
        kartyak.append({
            "id": f"k-{i:010d}", "x": (i % 8) * 300, "y": (i // 8) * 260, "szel": 260, "cim": f"Kártya {i} Árvíztűrő tükörfúrógép",
            "jelolesek": [], "linkek": [],
            "pontok": [{"id": f"p-{i:04d}{j:06d}", "szoveg": f"{j + 1}. alpont: hosszabb szöveg a kártyán, hogy legyen mit festeni", "szint": 0, "jelolesek": []}
                       for j in range(3)],
        })
    t["kartyak"] = kartyak
    return t


def meres_wk(alap: str, mappa: Path, w: int, h: int, modok: str, ms: int, kartya: bool = True, ismetles: int = 1) -> tuple[list, str]:
    forras = Path(__file__).with_name("racs_ido_wk.swift")
    gep = mappa / "racs_ido_wk"
    if not gep.exists():
        ford = subprocess.run(["swiftc", "-O", "-o", str(gep), str(forras)], capture_output=True, text=True, timeout=240)
        if ford.returncode != 0:
            raise RuntimeError("a racs_ido_wk nem fordult le: " + ford.stderr[-400:])
    meroJs = Path(__file__).with_name("racs_ido_meres.js")
    fut = subprocess.run([str(gep), alap + "/", str(w), str(h), str(meroJs), modok, str(ms), "1" if kartya else "0", str(ismetles)],
                         capture_output=True, text=True, timeout=500)
    sorok = [json.loads(s[6:]) for s in fut.stdout.splitlines() if s.startswith("meres ")]
    ablak = next((s for s in fut.stdout.splitlines() if s.startswith("ablak ")), "")
    if fut.returncode != 0 or not sorok:
        raise RuntimeError(f"a WKWebView-mérés nem futott le (rc={fut.returncode}): {fut.stdout[-400:]} {fut.stderr[-300:]}")
    return osszevon(sorok), ablak


def osszevon(sorok: list) -> list:
    """Az ismétlések mezőnkénti mediánja (mód × mozgás × z szerint, a sorrend megmarad)."""
    import statistics
    csoport: dict = {}
    for r in sorok:
        csoport.setdefault((r["mod"], r["mozgas"], str(r["z"])), []).append(r)
    ki = []
    for rs in csoport.values():
        o = dict(rs[0])
        for k, v in rs[0].items():
            if isinstance(v, (int, float)) and not isinstance(v, bool) and k not in ("pont", "d_hossz", "dpr"):
                o[k] = round(statistics.median(x[k] for x in rs), 2)
        o["n"] = len(rs)
        ki.append(o)
    return ki


def tablazat(cim: str, sorok: list) -> None:
    print(f"\n{cim}")
    print(f"{'mód':8} {'mozgás':8} {'z':>6} | {'rAF med':>7} {'p95':>6} {'max':>6} | {'hívás med':>9} {'p95':>6} | {'rács med':>8} {'p95':>6} | {'pötty':>6} {'d-hossz':>8}")
    for r in sorok:
        print(f"{r['mod']:8} {r['mozgas']:8} {str(r['z']):>6} | {r['raf_med']:7.1f} {r['raf_p95']:6.1f} {r['raf_max']:6.1f} | "
              f"{r['hivas_med']:9.2f} {r['hivas_p95']:6.2f} | {r['racs_med']:8.2f} {r['racs_p95']:6.2f} | {r['pont']:6} {r['d_hossz']:8}")


class Proba:
    def __init__(self):
        self.lepesek: list = []

    def lep(self, nev: str, ok, reszlet: str = "") -> bool:
        self.lepesek.append((nev, bool(ok), reszlet))
        print(f"  {'OK  ' if ok else 'HIBA'} {nev}" + (f" — {reszlet[:400]}" if reszlet and not ok else ""), flush=True)
        return bool(ok)


def fut(web: Path, meretek: list, ms: int, csak_tabla: bool, p: Proba, csak_szerkezet: bool = False) -> None:
    with tempfile.TemporaryDirectory(prefix="redstring-racsido-") as tmp:
        mappa = Path(tmp)
        sz = szerver.epit(mappa, web, port=0, felfedo=lambda _ut: None)
        port = sz.server_address[1]
        szal = threading.Thread(target=sz.serve_forever, daemon=True)
        szal.start()
        try:
            _, ver = tarolo.olvas(mappa, "fo")
            tarolo.ir(mappa, "fo", minta_tabla(), ver)
            alap = f"http://127.0.0.1:{port}"
            if csak_szerkezet:
                szerkezet(alap, p)
                return
            if sys.platform != "darwin" or not shutil.which("swiftc"):
                p.lep("a valódi WKWebView-s mérés lefutott", False, "nem macOS, vagy nincs swiftc — a fő lépés kimaradt (NEM zöld)")
                return
            for (w, h) in meretek:
                print(f"== valódi WKWebView {w}x{h}, {AKTAK} kártya", flush=True)
                sorok, ablak = meres_wk(alap, mappa, w, h, "nincs,mostani", ms, True, ISMETLES)
                print(" ", ablak)
                tablazat(f"WKWebView {w}x{h}, kártyákkal (ismétlés {ISMETLES}, mediánok)", sorok)
                tiszta, _ = meres_wk(alap, mappa, w, h, "nincs,mostani", ms, False, 1)
                tablazat(f"WKWebView {w}x{h}, kártyák nélkül (a rács költsége tisztán)", tiszta)
                lassu, _ = meres_wk(alap, mappa, w, h, "lassu", min(ms, 1500), True, 1)
                tablazat(f"WKWebView {w}x{h}, pozitív kontroll (+30 ms)", lassu)
                sorok = sorok + lassu
                if csak_tabla:
                    continue
                kapu(p, sorok, tiszta, f"{w}x{h}")
            if not csak_tabla:
                szerkezet(alap, p)
        finally:
            sz.shutdown()
            sz.server_close()
            szal.join(timeout=5)


def kapu(p: Proba, sorok: list, tiszta: list, cimke: str) -> None:
    def az(lista, mod, mozgas, z):
        return next(r for r in lista if r["mod"] == mod and r["mozgas"] == mozgas and (mozgas == "zoom" or float(r["z"]) == z))

    for r in sorok:
        if r["mod"] != "mostani":
            continue
        nev = "0,5 ↔ 3 nagyítás" if r["mozgas"] == "zoom" else f"z = {r['z']} pásztázás"
        p.lep(f"{cimke} {nev}: a rács saját ideje medián {r['racs_med']} / p95 {r['racs_p95']} ms ≤ {RACS_MED_MAX} / {RACS_P95_MAX}",
              r["racs_med"] <= RACS_MED_MAX and r["racs_p95"] <= RACS_P95_MAX)
        p.lep(f"{cimke} {nev}: a pöttyszám {r['pont']} ≤ {PONT_MAX}, a geometria {r['d_hossz']} ≤ {D_HOSSZ_MAX} karakter",
              r["pont"] <= PONT_MAX and r["d_hossz"] <= D_HOSSZ_MAX)
    for t in tiszta:
        if t["mod"] != "mostani":
            continue
        nev = "0,5 ↔ 3 nagyítás" if t["mozgas"] == "zoom" else f"z = {t['z']} pásztázás"
        p.lep(f"{cimke} kártyák nélkül, {nev}: rAF p95 {t['raf_p95']} ms ≤ {RAF_TISZTA_P95_MAX}", t["raf_p95"] <= RAF_TISZTA_P95_MAX)
    r, n = az(sorok, "mostani", "pasztaz", 0.5), az(sorok, "nincs", "pasztaz", 0.5)
    p.lep(f"{cimke} kártyákkal, z = 0,5 pásztázás: a rács rAF-költsége {r['raf_med'] - n['raf_med']:+.1f} ms ≤ +{RAF_ROMLAS_MAX} (alap {n['raf_med']}, rács {r['raf_med']})",
          r["raf_med"] - n["raf_med"] <= RAF_ROMLAS_MAX)
    for mozgas, z in (("pasztaz", 0.5), ("zoom", 1.0)):
        l, m = az(sorok, "lassu", mozgas, z), az(sorok, "mostani", mozgas, z)
        p.lep(f"{cimke} pozitív kontroll ({mozgas}): a +30 ms-os rács saját ideje {l['racs_med']} ≥ {KONTROLL_MIN}, a rAF-medián {l['raf_med']} ≥ {m['raf_med']} + {KONTROLL_RAF}",
              l["racs_med"] >= KONTROLL_MIN and l["raf_med"] >= m["raf_med"] + KONTROLL_RAF)


def szerkezet(alap: str, p: Proba) -> None:
    """Fej nélküli Chromium + WebKit, 2560×1440: a ritkított rács a VILÁG rácsán ül (nem csúszik a kártyáktól), és a pöttyszám a korláton belül."""
    from playwright.sync_api import sync_playwright
    js = """([z]) => { return (async () => {
        const A = (await import('/js/allapot.js')).A; const R = await import('/js/rajz.js');
        A.nezet = { z, tx: 37.3, ty: 21.7 }; R.nezetAlkalmaz(true);   // mozgásban: nincs egész képpontra kerekítés, a tx / ty pontosan az, amit beállítottunk
        const ut = document.querySelector('#tabla .racs path');
        return { d: ut.getAttribute('d'), dash: ut.getAttribute('stroke-dasharray'), pont: R.racsPontSzam() };
    })(); }"""
    with sync_playwright() as pw:
        for motor in ("chromium", "webkit"):
            b = getattr(pw, motor).launch()
            try:
                lap = b.new_page(viewport={"width": 2560, "height": 1440})
                lap.set_default_timeout(15000)
                lap.route("**/*", lambda r: r.continue_() if r.request.url.startswith(alap) else r.abort())
                lap.goto(alap + "/")
                lap.wait_for_selector("html.kesz")
                for z in (0.5, 0.6, 0.75, 1.0, 2.0):
                    r = lap.evaluate(js, [z])
                    koz, tx, ty = 24 * z, 37.3, 21.7
                    lep = float(r["dash"].split()[1])
                    fok = lep / koz
                    sorok = [s for s in r["d"].split("M") if s]
                    x0, y0 = (float(v) for v in sorok[0].split("H")[0].split())
                    y1 = float(sorok[1].split("H")[0].split()[1]) if len(sorok) > 1 else y0 + lep
                    egesz = lambda v: abs(v - round(v)) < 1e-6  # noqa: E731
                    p.lep(f"{motor} 2560×1440, z = {z}: a pöttyszám {r['pont']} ≤ {PONT_MAX}, és a lépés a rácsköz egész többszöröse (×{fok:.0f}), a világ rácsán: "
                          f"x {((x0 - tx - koz / 2) / lep):.3f}, y {((y0 - ty - koz / 2) / lep):.3f}, sorköz {(y1 - y0) / lep:.3f}",
                          r["pont"] <= PONT_MAX and egesz(fok) and fok >= 1 and egesz((x0 - tx - koz / 2) / lep)
                          and egesz((y0 - ty - koz / 2) / lep) and abs((y1 - y0) - lep) < 1e-6)
            finally:
                b.close()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--web", default=str(REPO / "web"))
    ap.add_argument("--tabla", action="store_true", help="csak a mérési táblázat, kapu nélkül")
    ap.add_argument("--meret", default="1440x900,2560x1440")
    ap.add_argument("--ms", type=int, default=1500)
    ap.add_argument("--csak-szerkezet", action="store_true", help="csak a fej nélküli szerkezeti lépések (gyors)")
    a = ap.parse_args()
    meretek = [tuple(int(x) for x in m.split("x")) for m in a.meret.split(",")]
    p = Proba()
    try:
        fut(Path(a.web), meretek, a.ms, a.tabla, p, a.csak_szerkezet)
    except Exception as exc:  # noqa: BLE001 — a próba maga bukott el: 2-es kilépőkód
        print(f"A próba nem tudott lefutni: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    if a.tabla:
        return 0
    hibas = sum(1 for _, ok, _ in p.lepesek if not ok)
    print(f"EREDMÉNY: {'OK' if not hibas else 'HIBA'} — {len(p.lepesek) - hibas}/{len(p.lepesek)} lépés rendben" + (f", {hibas} hiba" if hibas else ""))
    return 0 if not hibas else 1


if __name__ == "__main__":
    sys.exit(main())
