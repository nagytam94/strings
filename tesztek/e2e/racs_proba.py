#!/usr/bin/env python3
"""A pöttyrács EGYÜTT nagyít a világgal: a VALÓDI szerver + a felület fej nélküli böngészőben, KÉPERNYŐKÉPBŐL mérve.

A hiba, amit őriz (0.3.0.2-ig): a rács CSS-háttér volt, és a WebKit a rácsközt egész képpontra kerekítette (30,57
helyett 31 px) — a kártyák pontosan nagyítottak, a rács nem, ezért nagyításkor a háttér „elúszott” alattuk (a tábla
jobb szélén 10+ képponttal). A próba több nagyítás-állást állít be a görgővel, és a képen megméri a pöttyök tényleges
közét és helyét: a várt hely `tx + (i + ½) · 24 · z` (a világ rácspontja). A stílusból nem lehet mérni — a kerekítést a
böngésző a rajzoláskor végzi —, ezért kell a kép.

Ideiglenes adatmappán és a rendszer által választott porton fut; idegen hálózatra nem megy.

    python3 tesztek/e2e/racs_proba.py [--motor chromium|webkit|mind]

Kilépőkód: 0 = minden lépés rendben és nincs konzolhiba; 1 = van hiba; 2 = a próba nem tudott lefutni.
"""
from __future__ import annotations

import argparse
import io
import sys
import tempfile
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from redstring import szerver  # noqa: E402

RACS = 24                       # a web/js/rajz.js állandója
KOZ_TURES = 0.05                # a mért átlagos rácsköz legfeljebb ennyivel térhet el a várttól (képpont)
HELY_TURES = 0.75               # egy pötty-oszlop / -sor legfeljebb ennyire lehet a várt helyétől (képpont)
GORGO_LEPESEK = (0, -37, -37, -53, 91, 91, 91, 91, 60, -300, 120)   # közelítés, távolítás, a rács eltűnéséig és vissza
SOTET = 110                     # ennél sötétebb képpont számít pöttynek (a próba a pöttyöket feketére állítja)


def csucsok(vetulet: list, kuszob: float) -> list:
    """A vetület összefüggő (küszöb fölötti) szakaszainak súlypontjai."""
    ki, i, n = [], 0, len(vetulet)
    while i < n:
        if vetulet[i] > kuszob:
            j, s, sx = i, 0, 0.0
            while j < n and vetulet[j] > kuszob:
                s += vetulet[j]
                sx += vetulet[j] * (j + 0.5)
                j += 1
            ki.append(sx / s)
            i = j
        else:
            i += 1
    return ki


class Proba:
    def __init__(self, motor: str, dpr: int, web: Path | None = None):
        self.motor, self.dpr = motor, dpr
        self.web = web or REPO / "web"
        self.lepesek: list = []
        self.konzol: list = []

    def lep(self, nev: str, ok, reszlet: str = "") -> bool:
        self.lepesek.append((nev, bool(ok), reszlet))
        print(f"  {'OK  ' if ok else 'HIBA'} {nev}" + (f" — {reszlet[:400]}" if reszlet and not ok else ""), flush=True)
        return bool(ok)

    def fut(self) -> None:
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory(prefix="redstring-racs-") as tmp:
            sz = szerver.epit(Path(tmp), self.web, port=0, felfedo=lambda _ut: None)
            port = sz.server_address[1]
            szal = threading.Thread(target=sz.serve_forever, daemon=True)
            szal.start()
            try:
                with sync_playwright() as p:
                    bongeszo = getattr(p, self.motor).launch()
                    try:
                        self._meres(bongeszo, f"http://127.0.0.1:{port}")
                    finally:
                        bongeszo.close()
            finally:
                sz.shutdown()
                sz.server_close()
                szal.join(timeout=5)

    def _meres(self, bongeszo, alap: str) -> None:
        from PIL import Image

        lap = bongeszo.new_page(viewport={"width": 1360, "height": 860}, device_scale_factor=self.dpr)
        lap.set_default_timeout(8000)
        lap.route("**/*", lambda r: r.continue_() if r.request.url.startswith(alap) else r.abort())
        lap.on("console", lambda m: self.konzol.append(f"console.{m.type}: {m.text}")
               if m.type == "error" and "Failed to load resource" not in m.text else None)
        lap.on("pageerror", lambda e: self.konzol.append(f"pageerror: {e}"))
        lap.goto(alap + "/")
        lap.wait_for_selector("html.kesz")
        # a méréshez: fekete pöttyök, és a táblán csak a rács + a világ látszik (a súgó-feliratok zavarnák a vetületet)
        lap.add_style_tag(content=":root{--racs:#000 !important} #tabla > :not(.vilag):not(.racs){visibility:hidden !important}")
        tb = lap.evaluate("(() => { const r = document.getElementById('tabla').getBoundingClientRect(); return { x: r.left, y: r.top, sz: r.width, m: r.height }; })()")
        lap.mouse.move(500, 400)
        lap.evaluate("window.redstring.nezetTol(0, 0)")          # újrarajzolás az átállított színnel
        mert = rejtett = 0
        for lepes in GORGO_LEPESEK:
            if lepes:
                lap.mouse.wheel(0, lepes)
                lap.wait_for_timeout(500)
                lap.wait_for_function("!window.redstring.nezetMozog()", timeout=4000)
                lap.wait_for_timeout(80)
            n = lap.evaluate("window.redstring.nezet()")
            kep = Image.open(io.BytesIO(lap.screenshot(clip={"x": tb["x"], "y": tb["y"], "width": tb["sz"], "height": tb["m"]}))).convert("L")
            w, h = kep.size
            sotet = kep.point(lambda v: 1 if v < SOTET else 0)
            adat = list(sotet.getdata())
            vx = [0] * w
            vy = [0] * h
            for y in range(h):
                sor = adat[y * w:(y + 1) * w]
                s = sum(sor)
                if s:
                    vy[y] = s
                    for x, v in enumerate(sor):
                        if v:
                            vx[x] += 1
            nev = f"z = {n['z']:.4f}"
            if lap.evaluate("document.getElementById('tabla').classList.contains('tavoli')"):
                rejtett += 1
                self.lep(f"{nev}: erős kicsinyítésnél a rács nem látszik", sum(vx) == 0, f"{sum(vx)} sötét képpont")
                continue
            # a szélen levágott pötty súlypontja torz: az első és az utolsó oszlop / sor kimarad
            cx = [c / self.dpr for c in csucsok(vx, max(vx) / 3)][1:-1] if max(vx) else []
            cy = [c / self.dpr for c in csucsok(vy, max(vy) / 3)][1:-1] if max(vy) else []
            koz = RACS * n["z"]
            if not self.lep(f"{nev}: a rács látszik", len(cx) >= 5 and len(cy) >= 5, f"{len(cx)} oszlop × {len(cy)} sor"):
                continue
            mert += 1

            def elteres(c: float, t: float) -> float:
                r = (c - t - koz / 2) / koz
                return (r - round(r)) * koz

            kx = (cx[-1] - cx[0]) / (len(cx) - 1)
            ky = (cy[-1] - cy[0]) / (len(cy) - 1)
            self.lep(f"{nev}: a rácsköz a nagyítással egyezik ({koz:.3f} px)",
                     abs(kx - koz) <= KOZ_TURES and abs(ky - koz) <= KOZ_TURES, f"mért köz: {kx:.3f} × {ky:.3f}, várt {koz:.3f}")
            ex = max(abs(elteres(c, n["tx"])) for c in cx)
            ey = max(abs(elteres(c, n["ty"])) for c in cy)
            self.lep(f"{nev}: minden pötty a világ rácspontján ül (a tábla szélén is)", ex <= HELY_TURES and ey <= HELY_TURES,
                     f"legnagyobb eltérés: vízszintesen {ex:.2f}, függőlegesen {ey:.2f} px ({len(cx)} oszlop, {len(cy)} sor)")
        self.lep("a próba több nagyítás-állást mért, és a rács eltűnését is", mert >= 6 and rejtett >= 1, f"mért: {mert}, rejtett: {rejtett}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--motor", choices=("chromium", "webkit", "mind"), default="mind")
    ap.add_argument("--web", default=str(REPO / "web"), help="másik web-mappa (kísérlethez)")
    a = ap.parse_args()
    try:
        import PIL  # noqa: F401
        import playwright  # noqa: F401
    except ImportError as exc:
        print(f"A próba nem tud futni: hiányzik egy csomag ({exc}).", file=sys.stderr)
        return 2
    hibas = 0
    osszes = 0
    for motor in (("chromium", "webkit") if a.motor == "mind" else (a.motor,)):
        for dpr in (1, 2):
            print(f"== {motor}, képpont-arány {dpr}", flush=True)
            p = Proba(motor, dpr, Path(a.web))
            try:
                p.fut()
            except Exception as exc:  # noqa: BLE001 — a próba maga bukott el: 2-es kilépőkód
                print(f"A próba nem tudott lefutni ({motor}, {dpr}): {type(exc).__name__}: {exc}", file=sys.stderr)
                return 2
            for sor in p.konzol:
                print(f"  KONZOL {sor}")
            hibas += sum(1 for _, ok, _ in p.lepesek if not ok) + len(p.konzol)
            osszes += len(p.lepesek)
    print(f"EREDMÉNY: {'OK' if not hibas else 'HIBA'} — {osszes - hibas if hibas <= osszes else 0}/{osszes} lépés rendben" + (f", {hibas} hiba" if hibas else ""))
    return 0 if not hibas else 1


if __name__ == "__main__":
    sys.exit(main())
