#!/usr/bin/env python3
"""A görgő NAGYÍT (az egér alá), a nézet mozgása SIMA: a VALÓDI szerver + a felület fej nélküli böngészőben.

Ideiglenes adatmappán és a rendszer által választott porton fut; idegen hálózatra nem megy. A mért pontok:
a görgő nem tologat, hanem nagyít; az egér alatti világpont a mozgás minden képkockáján a helyén marad; a nagyítás
több képkockán át, ugrás nélkül éri el a célt; a gyors kattanások összeadódnak; Shift + görgő és az oldalra görgetés
tologat; a gombos nagyítás és a „minden látszik” is sima; kattintásra a mozgás megáll; „kevesebb mozgás” beállításnál
minden azonnali.

    python3 tesztek/e2e/gorgo_proba.py [--motor chromium|webkit|mind]

Kilépőkód: 0 = minden lépés rendben és nincs konzolhiba; 1 = van hiba; 2 = a próba nem tudott lefutni.
"""
from __future__ import annotations

import argparse
import math
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from redstring import szerver, tarolo  # noqa: E402

GORGO_ERO, GORGO_MAX = 0.04, 0.45   # a web/js/geometria.js állandói — a próba a KÉPLETET a node-teszttel méri, itt csak az irányt és az összeadódást


def minta_tabla() -> dict:
    t = tarolo.ures_tabla("Görgő-próba")
    t["nezet"] = {"kx": 300, "ky": 200, "nagyitas": 1}
    t["kartyak"] = [
        {"id": f"k-{c * 10}", "x": x, "y": y, "szel": 260, "cim": cim, "jelolesek": [],
         "pontok": [{"id": f"p-{c * 10}", "szoveg": "alpont", "szint": 0, "jelolesek": []}], "linkek": []}
        for c, x, y, cim in (("a", 0, 0, "Első"), ("b", 420, 40, "Második"), ("c", 60, 380, "Harmadik"), ("d", 1900, 1300, "Távoli"))
    ]
    t["madzagok"] = [{"id": "m-aaaaaaaaaa", "a": {"kartya": "k-aaaaaaaaaa"}, "b": {"kartya": "k-bbbbbbbbbb"}, "cimke": "", "fajta": "madzag"}]
    return t


class Proba:
    def __init__(self, motor: str):
        self.motor = motor
        self.lepesek: list[tuple[str, bool, str]] = []
        self.konzol: list[str] = []

    def lep(self, nev: str, ok, reszlet: str = "") -> bool:
        self.lepesek.append((nev, bool(ok), reszlet))
        print(f"  {'OK  ' if ok else 'HIBA'} {nev}" + (f" — {reszlet[:400]}" if reszlet and not ok else ""), flush=True)
        return bool(ok)

    def fut(self) -> None:
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory(prefix="redstring-gorgo-") as tmp:
            mappa = Path(tmp)
            sz = szerver.epit(mappa, REPO / "web", port=0, felfedo=lambda _ut: None)
            port = sz.server_address[1]
            szal = threading.Thread(target=sz.serve_forever, daemon=True)
            szal.start()
            try:
                _, ver = tarolo.olvas(mappa, "fo")
                tarolo.ir(mappa, "fo", minta_tabla(), ver)
                with sync_playwright() as p:
                    bongeszo = getattr(p, self.motor).launch()
                    try:
                        alap = f"http://127.0.0.1:{port}"
                        self._jatek(self._lap(bongeszo, alap))
                        self._lassitva(self._lap(bongeszo, alap, reduced_motion="reduce"))
                    finally:
                        bongeszo.close()
            finally:
                sz.shutdown()
                sz.server_close()
                szal.join(timeout=5)

    def _lap(self, bongeszo, alap: str, **kornyezet):
        lap = bongeszo.new_page(viewport={"width": 1360, "height": 860}, **kornyezet)
        lap.set_default_timeout(8000)
        lap.route("**/*", lambda r: r.continue_() if r.request.url.startswith(alap) else r.abort())
        lap.on("console", lambda m: self.konzol.append(f"console.{m.type}: {m.text}")
               if m.type == "error" and "Failed to load resource" not in m.text else None)
        lap.on("pageerror", lambda e: self.konzol.append(f"pageerror: {e}"))
        lap.goto(alap + "/")
        lap.wait_for_selector("html.kesz")
        lap.wait_for_function("window.redstring.mentve()", timeout=8000)
        return lap

    def _jatek(self, lap) -> None:
        tb = lap.evaluate("(() => { const r = document.getElementById('tabla').getBoundingClientRect(); return { x: r.left, y: r.top, sz: r.width, m: r.height }; })()")
        EX, EY = 700.0, 520.0                       # az egér helye (üres táblarész)
        px, py = EX - tb["x"], EY - tb["y"]

        def nezet() -> dict:
            return lap.evaluate("window.redstring.nezet()")

        def all_meg() -> None:
            lap.wait_for_function("!window.redstring.nezetMozog()", timeout=4000)

        def felvesz(tett, ido: int = 900) -> list[dict]:
            """Képkockánként felveszi a nézetet a `tett` előttől a mozgás végéig."""
            lap.evaluate("""() => { window.__k = []; window.__megy = true;
                (function f() { window.__k.push({ ...window.redstring.nezet(), mozog: window.redstring.nezetMozog() });
                                if (window.__megy) requestAnimationFrame(f); })(); }""")
            tett()
            lap.wait_for_timeout(ido)
            all_meg()
            lap.wait_for_timeout(60)
            return lap.evaluate("() => { window.__megy = false; return window.__k; }")

        def horgony(n: dict) -> tuple[float, float]:
            return (px - n["tx"]) / n["z"], (py - n["ty"]) / n["z"]

        lap.mouse.move(EX, EY)
        n0 = nezet()

        # 1. a görgő felfelé: közelít, nem tologat
        k = felvesz(lambda: lap.mouse.wheel(0, -100))
        n1 = nezet()
        zk = [x["z"] for x in k]
        varhato = n0["z"] * 2 ** min(GORGO_MAX, GORGO_ERO * 100 ** 0.6)
        self.lep("görgő felfelé: nagyít (a cél a képlet szerinti)", n1["z"] > n0["z"] and abs(n1["z"] - varhato) < 1e-6, f"z {n0['z']} → {n1['z']}, várt {varhato}")
        h0 = horgony(n0)
        elteres = max(math.hypot(horgony(x)[0] - h0[0], horgony(x)[1] - h0[1]) for x in k)
        self.lep("az egér alatti pont minden képkockán a helyén marad", elteres < 0.01, f"legnagyobb eltérés {elteres} világ-egység")
        kulonbozo = sorted(set(round(z, 6) for z in zk))
        novekvo = all(b >= a - 1e-9 for a, b in zip(zk, zk[1:]))
        teljes = math.log(n1["z"] / n0["z"])
        legnagyobb = max((math.log(b / a) for a, b in zip(zk, zk[1:])), default=0)
        self.lep("a nagyítás sima: több képkocka, egyirányú, nincs ugrás",
                 len(kulonbozo) >= 5 and novekvo and legnagyobb <= 0.62 * teljes,
                 f"{len(kulonbozo)} különböző állás, egyirányú: {novekvo}, a legnagyobb lépés a teljes út {legnagyobb / teljes:.2f} része")
        mozgo = [i for i, x in enumerate(k) if x["mozog"]]
        ido_ms = (mozgo[-1] - mozgo[0] + 1) * 1000 / 60 if mozgo else 0
        self.lep("a mozgás gyors: fél másodpercen belül megérkezik", mozgo and len(mozgo) <= 36, f"{len(mozgo)} képkocka (~{ido_ms:.0f} ms)")

        # 2. a görgő lefelé: távolít
        felvesz(lambda: lap.mouse.wheel(0, 100))
        n2 = nezet()
        self.lep("görgő lefelé: távolít, vissza a kiinduló nagyításra", abs(n2["z"] - n0["z"]) < 1e-6 and math.hypot(n2["tx"] - n0["tx"], n2["ty"] - n0["ty"]) < 0.01,
                 f"z {n2['z']}, eltolás {n2['tx'] - n0['tx']}, {n2['ty'] - n0['ty']}")

        # 3. gyors kattanások: összeadódnak (a cél-nézetre halmozódnak), és a mozgás közben sincs visszalépés
        def harom():
            for _ in range(3):
                lap.mouse.wheel(0, -40)
        k = felvesz(harom)
        n3 = nezet()
        varhato3 = n0["z"] * 2 ** (3 * GORGO_ERO * 40 ** 0.6)
        zk = [x["z"] for x in k]
        self.lep("három gyors kattanás összeadódik, visszalépés nélkül", abs(n3["z"] - varhato3) < 1e-6 and all(b >= a - 1e-9 for a, b in zip(zk, zk[1:])),
                 f"z {n3['z']}, várt {varhato3}")
        lap.keyboard.press("Meta+0")
        all_meg()

        # 4. Shift + görgő és az oldalra görgetés: tologat, azonnal, a nagyítás nem változik
        a = nezet()
        lap.mouse.wheel(120, 0)
        b = nezet()
        self.lep("oldalra görgetés: tologat, azonnal", b["z"] == a["z"] and abs(b["tx"] - (a["tx"] - 120)) < 1e-6 and b["ty"] == a["ty"] and not lap.evaluate("window.redstring.nezetMozog()"),
                 f"{a} → {b}")
        lap.keyboard.down("Shift"); lap.mouse.wheel(0, 90); lap.keyboard.up("Shift")
        c = nezet()
        self.lep("Shift + görgő: tologat, a nagyítás marad", c["z"] == b["z"] and (c["tx"] != b["tx"] or c["ty"] != b["ty"]), f"{b} → {c}")

        # 5. gombos nagyítás és „minden látszik”: sima
        a = nezet()
        k = felvesz(lambda: lap.locator("#g-nagy").click())
        b = nezet()
        kulonbozo = sorted(set(round(x["z"], 6) for x in k))
        self.lep("nagyítás gombbal: sima, a cél 125%", abs(b["z"] - a["z"] * 1.25) < 1e-6 and len(kulonbozo) >= 5, f"z {a['z']} → {b['z']}, {len(kulonbozo)} állás")
        k = felvesz(lambda: lap.locator("#g-mind").click())
        utak = sorted(set((round(x["z"], 5), round(x["tx"], 2)) for x in k))
        latszik = lap.evaluate("""() => { const t = document.getElementById('tabla').getBoundingClientRect();
            return [...document.querySelectorAll('.k')].every((e) => { const r = e.getBoundingClientRect();
              return r.left >= t.left && r.right <= t.right && r.top >= t.top && r.bottom <= t.bottom; }); }""")
        self.lep("„minden látszik”: sima, és a végén minden kártya a nézetben van", latszik and len(utak) >= 5, f"minden látszik: {latszik}, {len(utak)} állás")
        lap.keyboard.press("Meta+0")
        all_meg()

        # 6. kattintás mozgás közben: a mozgás megáll (ami a szem előtt van, az marad a kéz alatt)
        lap.mouse.move(EX, EY)
        for _ in range(4):
            lap.mouse.wheel(0, -300)
        lap.mouse.down()
        megallt = nezet()
        mozog = lap.evaluate("window.redstring.nezetMozog()")
        lap.wait_for_timeout(350)
        kesobb = nezet()
        lap.mouse.up()
        self.lep("kattintásra a nézetmozgás megáll", not mozog and kesobb == megallt, f"mozog: {mozog}; {megallt} → {kesobb}")

        # 7. a szöveg élessége: állóképnél a nézet egész képernyő-képpontra igazodik
        lap.keyboard.press("Meta+0")
        all_meg()
        lap.mouse.move(EX + 0.37, EY + 0.61)
        felvesz(lambda: lap.mouse.wheel(0, -33))
        tr = lap.evaluate("document.getElementById('vilag').style.transform")
        szamok = [float(s) for s in tr.replace("translate(", "").split(")")[0].replace("px", "").split(",")]
        dpr = lap.evaluate("Math.max(1, Math.round(window.devicePixelRatio || 1))")
        self.lep("megérkezés után a nézet egész képpontra igazodik", all(abs(s * dpr - round(s * dpr)) < 1e-6 for s in szamok), tr)

        self.lep("konzolhiba: 0", not self.konzol, "; ".join(self.konzol[:5]))

    def _lassitva(self, lap) -> None:
        """„Kevesebb mozgás” (prefers-reduced-motion): a nagyítás azonnali, áttűnés nélkül."""
        lap.mouse.move(700, 520)
        a = lap.evaluate("window.redstring.nezet()")
        lap.mouse.wheel(0, -100)
        b = lap.evaluate("({ ...window.redstring.nezet(), mozog: window.redstring.nezetMozog() })")
        varhato = a["z"] * 2 ** min(GORGO_MAX, GORGO_ERO * 100 ** 0.6)
        self.lep("kevesebb mozgás beállításnál a nagyítás azonnali", abs(b["z"] - varhato) < 1e-6 and not b["mozog"], f"z {a['z']} → {b['z']}, mozog: {b['mozog']}")
        self.lep("konzolhiba (kevesebb mozgás): 0", not self.konzol, "; ".join(self.konzol[:5]))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--motor", default="mind", choices=["chromium", "webkit", "mind"])
    a = ap.parse_args()
    motorok = ["chromium", "webkit"] if a.motor == "mind" else [a.motor]
    hibas = 0
    kezd = time.time()
    for motor in motorok:
        print(f"== {motor} ==", flush=True)
        p = Proba(motor)
        try:
            p.fut()
        except Exception as e:  # noqa: BLE001
            print(f"  A PRÓBA MEGSZAKADT: {type(e).__name__}: {str(e)[:700]}", flush=True)
            for h in p.konzol[:8]:
                print(f"    {h[:300]}")
            hibas += 1
            continue
        rossz = [l for l in p.lepesek if not l[1]]
        print(f"  {motor}: {len(p.lepesek) - len(rossz)} OK, {len(rossz)} HIBA", flush=True)
        hibas += len(rossz)
    print(f"ÖSSZESÍTÉS: {'RENDBEN' if not hibas else f'{hibas} HIBA'} ({len(motorok)} motor, {time.time() - kezd:.0f} mp)")
    return 0 if not hibas else 1


if __name__ == "__main__":
    sys.exit(main())
