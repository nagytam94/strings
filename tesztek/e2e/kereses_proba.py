#!/usr/bin/env python3
"""Keresés (⌘F) és fókusz mód (F): a VALÓDI szerver + a felület fej nélküli böngészőben (Chromium és WebKit).

Ideiglenes adatmappán és a rendszer által választott porton fut; idegen hálózatra nem megy. A mért pontok:
⌘F → gépelés → számláló → Enter → a nézet a találatra ugrott → Esc → nincs kiemelés, a tábla nem lett „piszkos”,
a lemezen minden fájl bájtra ugyanaz; fókusz: a nem szomszédos elem opacity-je < 1, a szomszédosé 1, Esc után mindené 1.

    python3 tesztek/e2e/kereses_proba.py [--motor chromium|webkit|mind] [--kepek <mappa>]

Kilépőkód: 0 = minden lépés rendben és nincs konzolhiba; 1 = van hiba; 2 = a próba nem tudott lefutni.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
import threading
import time
import unicodedata
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from redstring import szerver, tarolo  # noqa: E402

A, B, C, D, E = ("k-aaaaaaaaaa", "k-bbbbbbbbbb", "k-cccccccccc", "k-dddddddddd", "k-eeeeeeeeee")
TU = "t-aaaaaaaaaa"


def minta_tabla() -> dict:
    """„árvíz”-re hat találat: A címe, az A–B madzag címkéje, B alpontja, B fájl-linkje (a név), a tű, a távoli C alpontja."""
    def kartya(kid, x, y, cim, pontok=(), linkek=()):
        return {"id": kid, "x": x, "y": y, "szel": 260, "cim": cim, "jelolesek": [],
                "pontok": [{"id": f"p-{kid[2:]}{i}", "szoveg": s, "szint": 0, "jelolesek": []} for i, s in enumerate(pontok)],
                "linkek": list(linkek)}

    t = tarolo.ures_tabla("Keresés-próba")
    t["nezet"] = {"kx": 130, "ky": 60, "nagyitas": 1}
    t["kartyak"] = [
        kartya(A, 0, 0, "Árvíz-riasztás", ["Tisza szintje"],
               [{"id": "l-aaaaaaaaaa", "tipus": "web", "url": "https://pelda.hu/a", "cim": "Vízügyi igazgatóság"}]),
        kartya(B, 400, 0, "Költségvetés", ["árvízi tartalék", "keret: 2 millió"],
               [{"id": "l-bbbbbbbbbb", "tipus": "fajl", "url": "/tmp/valaki/Árvíz-jelentés.pdf"}]),
        kartya(C, 3000, 1800, "Távoli kártya", ["árvíz utómunkák"]),
        kartya(D, -420, 0, "Nem szomszéd"),
        kartya(E, 0, 420, "Másik oldal"),
    ]
    t["tuk"] = [{"id": TU, "x": 200, "y": 260, "cimke": "ÁRVÍZ-HATÁRIDŐ"}]
    t["madzagok"] = [
        {"id": "m-aaaaaaaaaa", "a": {"kartya": A}, "b": {"kartya": B}, "cimke": "árvíz-levonás", "fajta": "madzag"},
        {"id": "m-bbbbbbbbbb", "a": {"kartya": B}, "b": {"tu": TU}, "cimke": "", "fajta": "madzag"},
        {"id": "m-cccccccccc", "a": {"kartya": D}, "b": {"kartya": E}, "cimke": "", "fajta": "madzag"},
        {"id": "m-dddddddddd", "a": {"kartya": B}, "b": {"kartya": E}, "cimke": "", "fajta": "madzag"},
    ]
    return t


def normal(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))


class Proba:
    def __init__(self, motor: str, kepek: Path | None):
        self.motor, self.kepek = motor, kepek
        self.lepesek: list[tuple[str, bool, str]] = []
        self.konzol: list[str] = []

    def lep(self, nev: str, ok, reszlet: str = "") -> bool:
        self.lepesek.append((nev, bool(ok), reszlet))
        print(f"  {'OK  ' if ok else 'HIBA'} {nev}" + (f" — {reszlet[:300]}" if reszlet and not ok else ""), flush=True)
        return bool(ok)

    def fut(self) -> None:
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory(prefix="redstring-kereses-") as tmp:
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
                        self._jatek(bongeszo, mappa, f"http://127.0.0.1:{port}")
                    finally:
                        bongeszo.close()
            finally:
                sz.shutdown()
                sz.server_close()
                szal.join(timeout=5)

    def _jatek(self, bongeszo, mappa: Path, alap: str) -> None:
        lap = bongeszo.new_page(viewport={"width": 1360, "height": 860}, reduced_motion="reduce")
        lap.set_default_timeout(8000)
        lap.route("**/*", lambda r: r.continue_() if r.request.url.startswith(alap) else r.abort())
        lap.on("console", lambda m: self.konzol.append(f"console.{m.type}: {m.text}")
               if m.type == "error" and "Failed to load resource" not in m.text else None)
        lap.on("pageerror", lambda e: self.konzol.append(f"pageerror: {e}"))
        lap.goto(alap + "/")
        lap.wait_for_selector("html.kesz")
        lap.wait_for_function("window.redstring.mentve()", timeout=8000)

        def lemez() -> dict:
            return {str(p.relative_to(mappa)): p.read_bytes() for p in sorted(mappa.rglob("*")) if p.is_file()}

        def kep(nev: str) -> None:
            if self.kepek:
                self.kepek.mkdir(parents=True, exist_ok=True)
                lap.screenshot(path=str(self.kepek / f"{self.motor}-{nev}.png"))

        def szaml() -> str:
            return lap.locator(".rs-szaml").inner_text().strip()

        def aktiv() -> dict | None:
            return lap.evaluate("""() => {
                const e = document.querySelector('.rs-akt'); if (!e) return null;
                const t = e.matches('g') ? e.querySelector('.m-cimke') : e;
                const b = t.getBoundingClientRect(), tb = document.getElementById('tabla').getBoundingClientRect();
                return { szoveg: e.textContent, cx: b.x + b.width / 2, cy: b.y + b.height / 2,
                         tx: tb.x + tb.width / 2, ty: tb.y + tb.height / 2,
                         bent: b.left >= tb.left && b.right <= tb.right && b.top >= tb.top && b.bottom <= tb.bottom };
            }""")

        def op(sel: str) -> float:
            return float(lap.evaluate("(s) => getComputedStyle(document.querySelector(s)).opacity", sel))

        def hl_db(nev: str) -> int:
            return lap.evaluate("(n) => (typeof CSS !== 'undefined' && CSS.highlights && CSS.highlights.has(n)) ? CSS.highlights.get(n).size : 0", nev)

        def szabad(sel: str) -> tuple[float, float]:
            """Az elem egy olyan pontja, amit nem takar más (pl. egy átfutó madzag) — ahogy az ember is kattintana."""
            pont = lap.evaluate("""(sel) => { const el = document.querySelector(sel); const r = el.getBoundingClientRect();
                for (const fy of [0.5, 0.3, 0.7]) for (const fx of [0.5, 0.15, 0.85, 0.3, 0.7, 0.05, 0.95]) {
                  const x = r.left + r.width * fx, y = r.top + r.height * fy; const t = document.elementFromPoint(x, y);
                  if (t && (t === el || el.contains(t))) return [x, y]; }
                return null; }""", sel)
            assert pont, f"nincs szabad pont: {sel}"
            return pont[0], pont[1]

        def kijelol_kartya(kid: str) -> None:
            b = lap.locator(f'.k[data-id="{kid}"]').bounding_box()
            lap.mouse.click(b["x"] + 6, b["y"] + 6)

        hl_van = lap.evaluate("typeof CSS !== 'undefined' && !!CSS.highlights && typeof Highlight !== 'undefined'")
        print(f"  (CSS Custom Highlight API: {'van' if hl_van else 'nincs — tartalék osztályok'})", flush=True)

        # ── A. KERESÉS ─────────────────────────────────────────────────────
        doc0 = lap.evaluate("window.redstring.allapot()")
        lemez0 = lemez()
        vissza_tilt0 = lap.evaluate("document.getElementById('g-vissza').disabled")
        nezet0 = lap.evaluate("window.redstring.nezet()")

        lap.locator("#tabla").click(position={"x": 700, "y": 600})  # fókusz a táblára, nem szövegmezőre
        lap.keyboard.press("Meta+f")
        self.lep("⌘F megnyitja a keresősávot, a beviteli mező fókuszban", lap.locator("#kereses-sav").is_visible() and lap.evaluate("document.activeElement.classList.contains('rs-mezo')"))
        sav = lap.locator("#kereses-sav").bounding_box()
        fej = lap.locator(".fej").bounding_box()
        gombok = lap.evaluate("() => [...document.querySelectorAll('.fej button, .fej .allapot')].map(e => { const b = e.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; })")
        metszi = [g for g in gombok if g[0] < sav["x"] + sav["width"] and sav["x"] < g[2] and g[1] < sav["y"] + sav["height"] and sav["y"] < g[3]]
        self.lep("a keresősáv nem takarja a fejléc gombjait (1360 px)", not metszi and sav["y"] >= fej["y"] + fej["height"] and sav["x"] + sav["width"] <= 1360, f"{sav} {fej} {metszi}")

        lap.keyboard.type("arviz")
        self.lep("gépelésre: „1 / 6” számláló (ékezet- és kisbetű-független)", szaml() == "1 / 6", szaml())
        a = aktiv()
        self.lep("az aktuális találat jelölve (1 darab)", lap.locator(".rs-akt").count() == 1 and a and "Árvíz-riasztás" in a["szoveg"], str(a))
        if hl_van:
            self.lep("a szöveg-kiemelés él: aktuális 1, többi 3 szöveges tartomány", hl_db("rs-aktualis") == 1 and hl_db("rs-talalat") == 3, f"{hl_db('rs-aktualis')} / {hl_db('rs-talalat')}")
        else:
            self.lep("tartalék: a találatot hordozó elemek osztályt kapnak", lap.locator(".rs-t, .rs-akt").count() == 6)
        kep("kereses-1")

        varhato = ["Árvíz-riasztás", "árvíz-levonás", "árvízi tartalék", "Árvíz-jelentés.pdf", "ÁRVÍZ-HATÁRIDŐ", "árvíz utómunkák"]
        lat = []
        rossz_hely = []
        for i in range(6):
            a = aktiv()
            lat.append(a["szoveg"] if a else "")
            if not a or abs(a["cx"] - a["tx"]) > 30 or abs(a["cy"] - a["ty"]) > 30 or not a["bent"]:
                rossz_hely.append((i + 1, a))
            if i < 5:
                lap.keyboard.press("Enter")
        self.lep("Enter: sorban a 6 találat (fentről le, balról jobbra), a számláló lépked", all(v in l for v, l in zip(varhato, lat)) and szaml() == "6 / 6", f"{lat} {szaml()}")
        self.lep("minden találatnál a nézet a találat köré ugrott (a nézetablak közepe ±30 px, benne van)", not rossz_hely, str(rossz_hely))
        nezet_vege = lap.evaluate("window.redstring.nezet()")
        self.lep("a távoli (3000, 1800) találathoz a nagyítás maradt", abs(nezet_vege["z"] - nezet0["z"]) < 1e-9 and nezet_vege["tx"] != nezet0["tx"], f"{nezet0} → {nezet_vege}")
        kep("kereses-tavoli")
        lap.keyboard.press("Enter")
        self.lep("Enter az utolsón körbefordul: 1 / 6", szaml() == "1 / 6", szaml())
        lap.keyboard.press("Shift+Enter")
        self.lep("Shift+Enter az elsőről az utolsóra: 6 / 6", szaml() == "6 / 6", szaml())
        lap.keyboard.press("Shift+Enter")
        self.lep("Shift+Enter: 5 / 6", szaml() == "5 / 6", szaml())

        lap.fill(".rs-mezo", "ÁRVÍZ")
        self.lep("nagybetűs, ékezetes kifejezés ugyanazt a 6 találatot adja", szaml() == "1 / 6", szaml())
        lap.fill(".rs-mezo", "zzzzqqq")
        self.lep("nincs találat: „0 / 0”, a sáv jelzi, nincs kiemelés", szaml() == "0 / 0" and lap.locator(".kereses-sav.nincs").count() == 1 and lap.locator(".rs-t, .rs-akt").count() == 0 and hl_db("rs-talalat") == 0)
        lap.fill(".rs-mezo", "(*[")
        self.lep("speciális karakterek: nincs hiba, nincs találat", szaml() == "0 / 0" and not self.konzol, "; ".join(self.konzol[:2]))
        lap.fill(".rs-mezo", "jelentes.pdf")
        self.lep("a helyi fájl útjának utolsó tagja: 1 / 1", szaml() == "1 / 1", szaml())
        lap.fill(".rs-mezo", "arviz")

        # a keresés nem piszkítja a táblát: a mentés nem jelzett, semmi nem íródott a lemezre, nincs visszavonási lépés
        lap.wait_for_timeout(1500)
        self.lep("a keresés alatt a tábla nem „piszkos” (mentve), a visszavonás gombja kikapcsolva marad", lap.evaluate("window.redstring.mentve()") and lap.evaluate("document.getElementById('g-vissza').disabled") == vissza_tilt0)
        lap.keyboard.press("Escape")
        self.lep("Esc bezárja a sávot", not lap.locator("#kereses-sav").is_visible())
        self.lep("Esc után nincs kiemelés (osztály 0, highlight 0)", lap.locator(".rs-t, .rs-akt").count() == 0 and hl_db("rs-talalat") == 0 and hl_db("rs-aktualis") == 0)
        lap.wait_for_timeout(1200)
        doc1 = lap.evaluate("window.redstring.allapot()")
        le = lambda d: {**d, "nezet": None}  # noqa: E731
        self.lep("a tábla tartalma ugyanaz (a nézet kivételével)", le(doc0) == le(doc1))
        self.lep("window.redstring.mentve() igaz", lap.evaluate("window.redstring.mentve()"))
        lemez1 = lemez()
        kulonbseg = [k for k in set(lemez0) | set(lemez1) if lemez0.get(k) != lemez1.get(k)]
        self.lep("a lemezen minden fájl bájtra ugyanaz", not kulonbseg, str(kulonbseg))

        lap.keyboard.press("Control+f")
        self.lep("Ctrl+F is megnyitja; az előző kifejezés megvan és újra kiemel", lap.locator("#kereses-sav").is_visible() and lap.locator(".rs-akt").count() == 1 and lap.evaluate("document.querySelector('.rs-mezo').value") == "arviz")
        lap.keyboard.press("Escape")

        # ── a kiemelés túléli az újrarajzolást (kártya-újraépítés alpont-felvételkor) ──
        lap.keyboard.press("Meta+f"); lap.keyboard.type("arviz")
        lap.mouse.click(*szabad('.p[data-id="p-bbbbbbbbbb1"] .p-szoveg'))
        lap.wait_for_function("document.activeElement && document.activeElement.isContentEditable")
        lap.keyboard.press("End"); lap.keyboard.press("Enter")
        lap.wait_for_timeout(200)
        osztaly = lap.evaluate("() => document.querySelectorAll('.rs-akt').length")
        lancolt = lap.evaluate("""() => { const hl = (CSS.highlights && CSS.highlights.get('rs-talalat')); const hk = (CSS.highlights && CSS.highlights.get('rs-aktualis'));
            const be = (h) => h ? [...h].every((r) => r.startContainer.isConnected) : true; return be(hl) && be(hk); }""") if hl_van else True
        self.lep("kártya-újraépítés után a kiemelés megvan, és élő DOM-ra mutat", osztaly == 1 and lancolt and szaml().endswith("/ 6"), f"akt={osztaly} lancolt={lancolt} {szaml()}")
        # a szerkesztés alatt az F betű gépelés: nem kapcsol fókuszt
        lap.keyboard.type("f")
        valtozas = lap.evaluate("window.redstring.allapot().kartyak.find(k => k.id === '%s').pontok.map(p => p.szoveg)" % B)
        fokusz_ban = lap.evaluate("import('./js/kereses.js').then(m => m.fokuszban())")
        self.lep("szövegbevitel közben az F betű gépelés marad (nem kapcsol fókuszt)", "f" in "".join(valtozas) and not fokusz_ban, str(valtozas))
        lap.keyboard.press("Escape")  # a szerkesztésből kilép; a keresés nyitva marad
        nyitva = lap.locator("#kereses-sav").is_visible()
        lap.keyboard.press("Escape")
        self.lep("szerkesztés közben az Esc nem zárja a keresést, a következő igen", nyitva and not lap.locator("#kereses-sav").is_visible())
        lap.wait_for_function("window.redstring.mentve()", timeout=20000)

        # ── B. FÓKUSZ MÓD ──────────────────────────────────────────────────
        lap.keyboard.press("Meta+f"); lap.keyboard.type("riasztas"); lap.keyboard.press("Escape")  # a nézet az A-ra ugrik
        lap.wait_for_timeout(100)
        kijelol_kartya(A)
        self.lep("kijelölt kártya (A)", lap.locator(f'.k[data-id="{A}"].kij').count() == 1)
        lap.keyboard.press("f")
        lap.wait_for_timeout(100)
        o = {n: op(s) for n, s in {
            "A": f'.k[data-id="{A}"]', "B": f'.k[data-id="{B}"]', "D": f'.k[data-id="{D}"]', "E": f'.k[data-id="{E}"]', "C": f'.k[data-id="{C}"]',
            "tű": f'.t[data-id="{TU}"]', "A–B": 'g.m[data-id="m-aaaaaaaaaa"]', "B–tű": 'g.m[data-id="m-bbbbbbbbbb"]', "D–E": 'g.m[data-id="m-cccccccccc"]', "B–E": 'g.m[data-id="m-dddddddddd"]'}.items()}
        self.lep("fókusz (F): a fókuszált és a közvetlen szomszéd (A, B) és köztük a madzag teljes erővel", o["A"] == 1 and o["B"] == 1 and o["A–B"] == 1, str(o))
        self.lep("fókusz: a nem szomszédos kártyák, a tű és a többi madzag elhalványultak (opacity < 1)", all(o[n] < 1 for n in ("D", "E", "C", "tű", "B–tű", "D–E", "B–E")), str(o))
        self.lep("a jelző látszik, a Fókusz-állapot lekérdezhető", lap.locator(".rs-fokusz-jelzo").is_visible() and lap.evaluate("import('./js/kereses.js').then(m => m.fokuszban())"))
        atmenet = lap.evaluate("""() => [...document.querySelectorAll('.rs-halv')].map((e) => { const s = getComputedStyle(e); return [s.transitionProperty, s.transitionDuration, s.animationName, s.filter]; })""")
        def eles(tp: str, td: str) -> bool:  # van-e valódi (nem 0 mp-es) opacity / transform / filter / „all” áttűnés
            return any(d.strip() not in ("0s", "0ms") and p.strip() in ("opacity", "all", "transform", "filter") for p, d in list(map(lambda a, b: (a, b), tp.split(","), td.split(","))))
        self.lep("a halványítás azonnali: nincs opacity-/transform-áttűnés vagy animáció", atmenet and all(an == "none" and f == "none" and not eles(tp, td) for tp, td, an, f in atmenet), str(atmenet[:2]))
        kep("fokusz")

        # a fókusz alatt újraépülő (elhalványított) kártya halvány marad
        lap.mouse.click(*szabad(f'.k[data-id="{D}"] .k-cim'))
        lap.wait_for_function("document.activeElement && document.activeElement.isContentEditable")
        lap.keyboard.press("End"); lap.keyboard.press("Enter"); lap.keyboard.type("fúró")
        lap.wait_for_timeout(200)
        self.lep("fókusz alatt a szerkesztés (újraépülő kártya) nem töri meg: D halvány marad, az F betű gépelés", op(f'.k[data-id="{D}"]') < 1 and lap.evaluate("import('./js/kereses.js').then(m => m.fokuszban())")
                 and "fúró" in "".join(lap.evaluate("window.redstring.allapot().kartyak.find(k => k.id === '%s').pontok.map(p => p.szoveg)" % D)))
        lap.keyboard.press("Escape")  # kilép a szerkesztésből
        self.lep("a szerkesztésből kilépő Esc a fókuszt még nem oldja", lap.evaluate("import('./js/kereses.js').then(m => m.fokuszban())"))
        lap.keyboard.press("Escape")
        lap.wait_for_timeout(100)
        mind = lap.evaluate("() => [...document.querySelectorAll('.k, .t, g.m')].map((e) => getComputedStyle(e).opacity)")
        self.lep("Esc: kilép a fókuszból, mindenki opacity 1", mind and all(float(x) == 1 for x in mind) and lap.locator(".rs-halv").count() == 0 and not lap.locator(".rs-fokusz-jelzo").is_visible(), str(set(mind)))
        lap.wait_for_function("window.redstring.mentve()", timeout=20000)

        # F be- és kikapcsolás, tűre is, és az F nélkül kijelölt elemre nem lép be
        lap.keyboard.press("f")
        self.lep("kijelölés nélkül az F nem kapcsol be", not lap.evaluate("import('./js/kereses.js').then(m => m.fokuszban())"))
        lap.evaluate("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
        tb = lap.locator(f'.t[data-id="{TU}"] .t-fej').bounding_box()
        tx, ty = tb["x"] + tb["width"] / 2, tb["y"] + tb["height"] / 2
        lap.keyboard.down("Shift")
        lap.mouse.move(tx - 30, ty + 40); lap.mouse.down(); lap.mouse.move(tx + 25, ty - 15, steps=8); lap.mouse.up()
        lap.keyboard.up("Shift")
        self.lep("a tű kijelölve (kijelölő kerettel)", lap.locator(f'.t[data-id="{TU}"].kij').count() == 1 and lap.locator(".k.kij").count() == 0)
        lap.keyboard.press("f")
        ot = {n: op(s) for n, s in {"tű": f'.t[data-id="{TU}"]', "B": f'.k[data-id="{B}"]', "A": f'.k[data-id="{A}"]', "B–tű": 'g.m[data-id="m-bbbbbbbbbb"]'}.items()}
        self.lep("fókusz egy tűre: a tű és a madzaggal kötött B teljes erővel, A halvány", ot["tű"] == 1 and ot["B"] == 1 and ot["B–tű"] == 1 and ot["A"] < 1, str(ot))
        lap.keyboard.press("f")
        self.lep("újabb F kikapcsolja", lap.locator(".rs-halv").count() == 0 and not lap.evaluate("import('./js/kereses.js').then(m => m.fokuszban())"))
        ok = lap.evaluate("import('./js/kereses.js').then(m => { const a = m.fokuszBe('%s'); const b = m.fokuszban(); m.fokuszKi(); return [a, b, m.fokuszban(), m.fokuszBe('nincs-ilyen')]; })" % E)
        self.lep("exportok: fokuszBe(id) / fokuszban() / fokuszKi(); ismeretlen id → false", ok == [True, True, False, False], str(ok))

        self.lep("konzolhiba: 0", not self.konzol, "; ".join(self.konzol[:5]))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--motor", default="mind", choices=["chromium", "webkit", "mind"])
    ap.add_argument("--kepek", type=Path, default=None, help="képernyőképek mappája (elhagyható)")
    a = ap.parse_args()
    motorok = ["chromium", "webkit"] if a.motor == "mind" else [a.motor]
    hibas = 0
    kezd = time.time()
    for motor in motorok:
        print(f"== {motor} ==", flush=True)
        p = Proba(motor, a.kepek)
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
