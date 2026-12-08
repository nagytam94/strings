#!/usr/bin/env python3
"""A kártya szövege NAGYÍTÁSKOR is éles: a VALÓDI szerver + a felület, képernyőképből mérve.

A hiba, amit őriz (0.3.0.6-ig): a pöttyrács `<canvas>` volt. A gyorsított 2D-vászon külön kompozit réteg, a rá átfedéssel kerülő
világ (`#vilag`, a kártyákkal) is kompozit réteggé vált, és a WebKit a szövegét 1× raszterből nagyította — nagyításkor a szöveg
életlen volt, nyugalomban is (a felhasználói jelzés: „nem éles végig zoomnál a szöveg”). A fej nélküli Playwright-WebKit ezt NEM mutatja (a
képernyőképe a réteg-fa festését adja, nem a kompozitor raszterét), ezért a fő lépés a VALÓDI WKWebView (macOS, `swiftc`):
az `elesseg_wk.swift` ugyanazzal a motorral rajzolja ki a kártyát, mint az app. Playwright-oldalon csak a szerkezeti őr fut
(nincs vászon a táblán) és egy élesség-mérés mindkét motoron (ez a hibára nem piros, de a regressziót fogja).

MÉRŐSZÁM — élszélesség (képpont): a szöveg éleinek köztes-szürke képpontjai osztva az élhosszal. Az élhosszat az összvariációból
számoljuk (az elmosástól független), így a mérőszám a nagyítástól is független: éles szövegnél ~0,6–0,7, és a nagyítással nem nő;
az 1× raszterből nagyított szövegnél ~z-szer nagyobb (z = 3-nál 3,1). Pozitív kontroll: a kép szándékos elmosása ~1,9-et ad.

    python3 tesztek/e2e/elesseg_proba.py [--web <web-mappa>]     (a --web a piros ág bizonyításához: a javítás előtti web-fa)

Ideiglenes adatmappán és a rendszer által választott porton fut. Kilépőkód: 0 = rendben; 1 = hiba; 2 = nem tudott lefutni.
"""
from __future__ import annotations

import argparse
import io
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from redstring import szerver, tarolo  # noqa: E402

HATAR = 1.2           # ennél élesebb (kisebb) kell: éles ~0,7; az 1,5-szörös nagyítás 1× raszterből ~1,5, a háromszoros ~3,1
KONTROLL_MIN = 1.6    # az elmosott kép legalább ennyi kell legyen (a mérőszám érzékeny)


def minta_tabla() -> dict:
    t = tarolo.ures_tabla("Élesség-próba")
    t["nezet"] = {"kx": 0, "ky": 0, "nagyitas": 1}
    t["kartyak"] = [{"id": "k-aaaaaaaaaa", "x": 0, "y": 0, "szel": 260, "cim": "Élesség próba kártya Árvíztűrő", "jelolesek": [], "linkek": [],
                     "pontok": [{"id": f"p-{i}{i}{i}{i}{i}{i}{i}{i}{i}{i}", "szoveg": s, "szint": 0, "jelolesek": []}
                                for i, s in enumerate(["első alpont: tükörfúrógép", "második alpont hosszabb szöveggel", "harmadik pont 0123456789"])]}]
    return t


def elszelesseg(kep) -> float:
    """Az élek köztes-szürke képpontjainak száma / az élhossz (az összvariációból), képpontban."""
    g = kep.convert("L")
    w, h = g.size
    a = list(g.tobytes())
    hatter, kontraszt = 247.0, 190.0                      # a kártya papírszíne és a tinta kontrasztja
    lo, hi = hatter - 0.88 * kontraszt, hatter - 0.12 * kontraszt
    kozepes = tv = 0
    for y in range(6, h - 6):
        sor = y * w
        for x in range(6, w - 6):
            v = a[sor + x]
            if lo < v < hi:
                kozepes += 1
            tv += abs(v - a[sor + x + 1]) + abs(v - a[sor + w + x])
    return kozepes / (tv / kontraszt) if tv else 0.0


class Proba:
    def __init__(self, web: Path):
        self.web = web
        self.lepesek: list = []
        self.konzol: list = []

    def lep(self, nev: str, ok, reszlet: str = "") -> bool:
        self.lepesek.append((nev, bool(ok), reszlet))
        print(f"  {'OK  ' if ok else 'HIBA'} {nev}" + (f" — {reszlet[:400]}" if reszlet and not ok else ""), flush=True)
        return bool(ok)

    def fut(self) -> None:
        with tempfile.TemporaryDirectory(prefix="redstring-elesseg-") as tmp:
            mappa = Path(tmp)
            sz = szerver.epit(mappa, self.web, port=0, felfedo=lambda _ut: None)
            port = sz.server_address[1]
            szal = threading.Thread(target=sz.serve_forever, daemon=True)
            szal.start()
            try:
                _, ver = tarolo.olvas(mappa, "fo")
                tarolo.ir(mappa, "fo", minta_tabla(), ver)
                alap = f"http://127.0.0.1:{port}"
                self._valodi_webkit(alap, mappa)
                self._playwright(alap)
            finally:
                sz.shutdown()
                sz.server_close()
                szal.join(timeout=5)

    # ── a valódi WKWebView ──
    def _valodi_webkit(self, alap: str, mappa: Path) -> None:
        from PIL import Image, ImageFilter

        print("== valódi WKWebView (macOS)", flush=True)
        if sys.platform != "darwin" or not shutil.which("swiftc"):
            self.lep("a valódi WKWebView-s mérés lefutott", False, "nem macOS, vagy nincs swiftc — a fő lépés kimaradt (NEM zöld)")
            return
        forras = Path(__file__).with_name("elesseg_wk.swift")
        kimenet = mappa / "kepek"
        kimenet.mkdir()
        gep = mappa / "elesseg_wk"
        ford = subprocess.run(["swiftc", "-O", "-o", str(gep), str(forras)], capture_output=True, text=True, timeout=240)
        if not self.lep("az élesség-mérő lefordult", ford.returncode == 0, ford.stderr[-300:]):
            return
        futas = subprocess.run([str(gep), alap + "/", str(kimenet / "k")], capture_output=True, text=True, timeout=90)
        kepek = {Path(sor.split()[1]).name: sor for sor in futas.stdout.splitlines() if sor.startswith("kep ")}
        if not self.lep("a WKWebView mind a négy képet elkészítette", futas.returncode == 0 and len(kepek) == 4, futas.stdout[-300:] + futas.stderr[-200:]):
            return
        self.lep("a nagyítás-animáció a próba végére megállt", "mozog-a-vegen 0" in futas.stdout, futas.stdout[-200:])
        for nev, cimke in (("k_nyugalom_z1.5.png", "z = 1,5 nyugalomban"), ("k_nyugalom_z2.0.png", "z = 2 nyugalomban"),
                           ("k_nyugalom_z3.0.png", "z = 3 nyugalomban"), ("k_vege.png", "a z = 1 → 3 animáció VÉGE")):
            kep = Image.open(kimenet / nev)
            dpr = float(kepek[nev].split("dpr=")[1])
            e = elszelesseg(kep) / dpr
            self.lep(f"{cimke}: a szöveg éles (élszélesség {e:.2f} px ≤ {HATAR})", e <= HATAR, f"élszélesség {e:.2f} px — az 1× raszterből nagyított szöveg ~z-szerese")
            if nev == "k_nyugalom_z3.0.png":
                k = elszelesseg(kep.filter(ImageFilter.GaussianBlur(0.8 * dpr))) / dpr
                self.lep(f"pozitív kontroll: az elmosott kép élszélessége nagy ({k:.2f} ≥ {KONTROLL_MIN})", k >= KONTROLL_MIN, f"{k:.2f}")

    # ── Playwright ──
    def _playwright(self, alap: str) -> None:
        from PIL import Image
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            for motor in ("chromium", "webkit"):
                print(f"== {motor} (fej nélkül: szerkezeti őr + élesség-mérés)", flush=True)
                bongeszo = getattr(p, motor).launch()
                try:
                    lap = bongeszo.new_page(viewport={"width": 1360, "height": 860}, device_scale_factor=2)
                    lap.set_default_timeout(8000)
                    lap.route("**/*", lambda r: r.continue_() if r.request.url.startswith(alap) else r.abort())
                    lap.on("console", lambda m: self.konzol.append(f"console.{m.type}: {m.text}")
                           if m.type == "error" and "Failed to load resource" not in m.text else None)
                    lap.on("pageerror", lambda e: self.konzol.append(f"pageerror: {e}"))
                    lap.goto(alap + "/")
                    lap.wait_for_selector("html.kesz")
                    lap.wait_for_function("window.redstring.mentve()", timeout=8000)
                    self.lep(f"{motor}: a táblán nincs vászon (a gyorsított vászon kompozit réteg → életlen szöveg)",
                             lap.evaluate("document.querySelectorAll('#tabla canvas').length") == 0)
                    lap.evaluate("async () => { window.__A = (await import('/js/allapot.js')).A; window.__R = await import('/js/rajz.js'); }")
                    for z in (1.5, 3):
                        lap.evaluate("([z]) => { window.__A.nezet = { z, tx: 60, ty: 40 }; window.__R.nezetAlkalmaz(); }", [z])
                        lap.wait_for_timeout(400)
                        r = lap.evaluate("(() => { const r = document.querySelector('.k').getBoundingClientRect(); return { x: r.left + 2, y: r.top + 2, w: r.width - 4, h: r.height - 4 }; })()")
                        kep = Image.open(io.BytesIO(lap.screenshot(clip={"x": r["x"], "y": r["y"], "width": r["w"], "height": r["h"]})))
                        e = elszelesseg(kep)
                        self.lep(f"{motor}, képpont-arány 2, z = {z}: éles a szöveg (élszélesség {e:.2f} px ≤ {HATAR * 2})", e / 2 <= HATAR, f"{e:.2f} px (képpontban)")
                finally:
                    bongeszo.close()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--web", default=str(REPO / "web"))
    a = ap.parse_args()
    try:
        import PIL  # noqa: F401
        import playwright  # noqa: F401
    except ImportError as exc:
        print(f"A próba nem tud futni: hiányzik egy csomag ({exc}).", file=sys.stderr)
        return 2
    p = Proba(Path(a.web))
    try:
        p.fut()
    except Exception as exc:  # noqa: BLE001 — a próba maga bukott el: 2-es kilépőkód
        print(f"A próba nem tudott lefutni: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    for sor in p.konzol:
        print(f"  KONZOL {sor}")
    hibas = sum(1 for _, ok, _ in p.lepesek if not ok) + len(p.konzol)
    print(f"EREDMÉNY: {'OK' if not hibas else 'HIBA'} — {len(p.lepesek) - hibas}/{len(p.lepesek)} lépés rendben" + (f", {hibas} hiba" if hibas else ""))
    return 0 if not hibas else 1


if __name__ == "__main__":
    sys.exit(main())
