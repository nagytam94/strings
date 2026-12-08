#!/usr/bin/env python3
"""Végigjátszás: a VALÓDI szerver + a felület fej nélküli böngészőben (Chromium és WebKit — az app WebKit-alapú).

Ideiglenes adatmappán és a rendszer által választott porton fut; külső hálózatot nem hív (a böngésző minden
idegen kérése megszakítva, a YouTube-lekérő és a Finder-megnyitó hamis). A zárópont 1., 2., 4., 5. pontjának gépi mérése.

    python3 tesztek/e2e/vegigjatszas.py [--motor chromium|webkit|mind] [--kepek <mappa>] [--csak-v3]

`--csak-v3`: csak a Strings 3 lépései (36–42), a korábbi forgatókönyv nélkül (gyors mutációs ellenőrzéshez).

Kilépőkód: 0 = minden lépés rendben és nincs konzolhiba; 1 = van hiba; 2 = a próba nem tudott lefutni.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from redstring import kutatas, muveletek, szerver, tarolo  # noqa: E402

YT = "https://youtu.be/dQw4w9WgXcQ"
KEP_PIN = "https://i.pinimg.com/236x/32/68/65/3268658fe7973644e6e6e5be15266517.jpg"
PIN_TABLA = "https://www.pinterest.com/probafelh/nyaralas-otletek/"
DRIVE_MAPPA = "https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUvWxYz012345"


def hamis_leker(url: str, idokorlat: float = 4.0) -> bytes:
    """A YouTube oEmbed-válasz utánzata — a próba nem megy ki a hálózatra."""
    if url.startswith("https://www.pinterest.com/oembed.json?url="):
        return json.dumps({"version": "1.0", "type": "rich", "provider_name": "Pinterest", "title": "Próba-pin", "author_name": "Próba Gyűjtő",
                           "thumbnail_url": "https://i.pinimg.com/236x/a7/66/56/proba.jpg"}).encode()
    if url.startswith("https://widgets.pinterest.com/v3/pidgets/boards/"):      # a Pinterest-tábla (nem dokumentált) végpontja
        return json.dumps({"status": "success", "code": 0, "message": "ok", "endpoint_name": "v3_pidget_get_board_pins",
                           "data": {"board": {"name": "Próba-tábla", "pin_count": 2, "url": "/probafelh/nyaralas-otletek/"},
                                    "pins": [{"id": "1", "images": {"236x": {"url": KEP_PIN, "width": 236, "height": 400}}},
                                             {"id": "2", "images": {"236x": {"url": "https://i.pinimg.com/236x/aa/bb.jpg"}}}]}}).encode()
    assert url.startswith("https://www.youtube.com/oembed?"), url
    return json.dumps({"title": "Próbavideó címe", "author_name": "Próba Csatorna",
                       "thumbnail_url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"}).encode()


def png(szel: int, mag: int, rgb: tuple[int, int, int]) -> bytes:
    """Érvényes, egyszínű PNG (a próba képei — a böngésző valóban betölti)."""
    import struct
    import zlib

    def darab(tipus: bytes, adat: bytes) -> bytes:
        return struct.pack(">I", len(adat)) + tipus + adat + struct.pack(">I", zlib.crc32(tipus + adat) & 0xFFFFFFFF)

    sorok = b"".join(b"\x00" + bytes(rgb) * szel for _ in range(mag))
    return (b"\x89PNG\r\n\x1a\n" + darab(b"IHDR", struct.pack(">IIBBBBB", szel, mag, 8, 2, 0, 0, 0))
            + darab(b"IDAT", zlib.compress(sorok)) + darab(b"IEND", b""))


class HamisKutato:
    """A „Kutasd ki” hamis kutatója (a szerver `kutato=` paramétere): `Event`-re vár, hogy a „fut” állapot megfogható legyen.
    A „HIBÁS” szót tartalmazó témára a saját eseményére vár, aztán kivételt dob (hibaág)."""

    def __init__(self):
        self.elenged = threading.Event()
        self.hiba_enged = threading.Event()
        self.temak: list[str] = []

    def __call__(self, tema: str) -> dict:
        self.temak.append(tema)
        if "HIBÁS" in tema:
            self.hiba_enged.wait(25)
            raise kutatas.KutatoHiba("próba-hiba: a kutató nem válaszolt")
        self.elenged.wait(25)
        return {"rovid": ["díj: 0% 100e EUR/hó alatt", "min. befizetés: 0 Ft"],
                "osszegzes": "Röviden: két forrás szerint ez van.", "megallapitasok": ["Első megállapítás.", "Második megállapítás."],
                "forrasok": [{"cim": "Egy cikk", "url": "https://pelda.example/cikk"},
                             {"cim": "A videó", "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}]}


def kartya_obj(kid: str, x: int, y: int, cim: str, pontok=(), linkek=()) -> dict:
    return {"id": kid, "x": x, "y": y, "szel": 260, "cim": cim, "jelolesek": [],
            "pontok": [{"id": pid, "szoveg": sz, "szint": 0, "jelolesek": []} for pid, sz in pontok], "linkek": list(linkek)}


class Proba:
    def __init__(self, motor: str, kepek: Path | None, csak_v3: bool = False):
        self.motor, self.kepek, self.csak_v3 = motor, kepek, csak_v3
        self.kutato = HamisKutato()
        self.lepesek: list[tuple[str, bool, str]] = []
        self.konzol: list[str] = []
        self.felfedve: list[str] = []

    def lep(self, nev: str, ok, reszlet: str = "") -> bool:
        self.lepesek.append((nev, bool(ok), reszlet))
        print(f"  {'OK  ' if ok else 'HIBA'} {nev}" + (f" — {reszlet[:260]}" if reszlet and not ok else ""), flush=True)
        return bool(ok)

    def fut(self) -> None:
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory(prefix="redstring-e2e-") as tmp:
            mappa = Path(tmp)
            # a napi kutatás-plafon a szerver oldalán környezeti változóból jön: a próbában 4 (a 39j lépés az 5. kérésnél várja a 429-et)
            regi_plafon = os.environ.get("REDSTRING_KUTATAS_NAPI")
            os.environ["REDSTRING_KUTATAS_NAPI"] = "4"
            sz = szerver.epit(mappa, REPO / "web", port=0, felfedo=self.felfedve.append, link_leker=hamis_leker,
                              kutato=self.kutato, munkas_indit=kutatas.szal_munkas_indito(self.kutato))
            port = sz.server_address[1]
            szal = threading.Thread(target=sz.serve_forever, daemon=True)
            szal.start()
            try:
                with sync_playwright() as p:
                    bongeszo = getattr(p, self.motor).launch()
                    try:
                        self._jatek(bongeszo, mappa, f"http://127.0.0.1:{port}")
                        self._kepesseg_nelkul(bongeszo)
                    finally:
                        bongeszo.close()
            finally:
                self.kutato.elenged.set()
                self.kutato.hiba_enged.set()
                sz.shutdown()
                sz.server_close()
                szal.join(timeout=5)
                if regi_plafon is None:
                    os.environ.pop("REDSTRING_KUTATAS_NAPI", None)
                else:
                    os.environ["REDSTRING_KUTATAS_NAPI"] = regi_plafon

    # ── a kutatás képessége nélküli szerver (nincs / nem belépett Claude Code) ──────────────────────────
    def _kepesseg_nelkul(self, bongeszo) -> None:
        """45. A szerver `kutatas` képesség nélkül (REDSTRING_KUTATAS=ki, nincs beinjektált kutató): a „Kutasd ki” látszik, de
        tiltott, mellette a súgó-szöveg; a lemez a tiltott gomb kattintása után bájtra ugyanaz; a meglévő javaslat-kártya
        Elfogadom / Elvetem gombja működik; a kutatás-kérés végpontja 503, a sor üres."""
        import hashlib
        import urllib.error

        def lemez_ujjlenyomat(m: Path) -> str:
            h = hashlib.sha256()
            for f in sorted(x for x in m.rglob("*") if x.is_file()):
                h.update(str(f.relative_to(m)).encode() + b"\0" + f.read_bytes())
            return h.hexdigest()

        regi_ki = os.environ.get("REDSTRING_KUTATAS")
        os.environ["REDSTRING_KUTATAS"] = "ki"
        kutatas.elerheto_torol()
        try:
            with tempfile.TemporaryDirectory(prefix="redstring-e2e-nk-") as tmp:
                m = Path(tmp)
                t = tarolo.ures_tabla("Nincs kutato")
                t["nezet"] = {"kx": 560, "ky": 330, "nagyitas": 1}
                kj = kartya_obj("k-nk0000000a", 120, 140, "Javaslat", [("p-nk00000001", "egy alpont")])
                kj["javaslat"] = True
                kj["uj"] = True
                t["kartyak"] = [kartya_obj("k-nk0000000b", 600, 140, "Sima kártya", [("p-nk00000002", "alpont")]), kj]
                tarolo.ir(m, "fo", tarolo.ervenyesit(t), None)
                sz = szerver.epit(m, REPO / "web", port=0, felfedo=self.felfedve.append, link_leker=hamis_leker)
                alap = f"http://127.0.0.1:{sz.server_address[1]}"
                szal = threading.Thread(target=sz.serve_forever, daemon=True)
                szal.start()
                lap = bongeszo.new_page(viewport={"width": 1360, "height": 860}, reduced_motion="reduce")
                try:
                    lap.set_default_timeout(8000)
                    lap.route("**/*", lambda r: r.continue_() if r.request.url.startswith(alap) else r.abort())
                    lap.on("pageerror", lambda e: self.konzol.append(f"pageerror(nk): {e}"))
                    lap.goto(alap + "/")
                    lap.wait_for_selector("html.kesz")
                    eg = json.loads(urllib.request.urlopen(f"{alap}/api/egeszseg", timeout=5).read().decode("utf-8"))
                    self.lep("45a kutatás nélkül: /api/egeszseg `kepessegek` nem tartalmaz `kutatas`-t, van `kutatas_ok`",
                             "kutatas" not in eg["kepessegek"] and isinstance(eg.get("kutatas_ok"), str), f"egészség: {eg}")
                    elotte = lemez_ujjlenyomat(m)
                    lap.locator('.k[data-id="k-nk0000000b"] .k-cim').click(button="right")
                    tetel = lap.locator("#menu .menu-tetel", has_text="Kártya: kutasd ki")
                    megj = lap.locator("#menu .menu-megj").inner_text() if lap.locator("#menu .menu-megj").count() else ""
                    self.lep("45b kutatás nélkül: a „Kártya: kutasd ki” látszik, de tiltott, mellette a súgó-szöveg",
                             tetel.count() == 1 and tetel.is_disabled() and "A kutatáshoz Claude Code kell: telepítsd, jelentkezz be (`claude`), majd indítsd újra a Stringset." in megj,
                             f"tiltott: {tetel.is_disabled() if tetel.count() else None} · szöveg: {megj}")
                    lap.keyboard.press("Escape")
                    lap.mouse.click(1250, 780)
                    lap.locator('.p[data-id="p-nk00000002"] .p-szoveg').click(button="right")
                    pt = lap.locator("#menu .menu-tetel", has_text="Alpont: kutasd ki")
                    self.lep("45c kutatás nélkül: az „Alpont: kutasd ki” is látszik és tiltott",
                             pt.count() == 1 and pt.is_disabled(), f"alpont-tétel: {pt.count()}")
                    lap.keyboard.press("Escape")
                    lap.wait_for_timeout(700)
                    try:
                        urllib.request.urlopen(urllib.request.Request(f"{alap}/api/tabla/fo/kutatas", method="POST", data=b'{"kartya": "k-nk0000000b"}',
                                                                      headers={"Content-Type": "application/json", "Sec-Fetch-Site": "same-origin"}), timeout=5)
                        kod, szoveg = 200, ""
                    except urllib.error.HTTPError as e:
                        kod, szoveg = e.code, json.loads(e.read().decode("utf-8")).get("hiba", "")
                    sor = json.loads(urllib.request.urlopen(f"{alap}/api/tabla/fo/kutatas", timeout=5).read().decode("utf-8"))
                    self.lep("45d kutatás nélkül: a kutatás-kérés 503 magyar szöveggel, a sor üres, a lemez bájtra változatlan (a tiltott gomb semmit nem írt)",
                             kod == 503 and "Claude Code" in szoveg and sor["keresek"] == [] and lemez_ujjlenyomat(m) == elotte,
                             f"kód: {kod} · szöveg: {szoveg} · sor: {sor['keresek']} · lemez változott: {lemez_ujjlenyomat(m) != elotte}")
                    lap.wait_for_selector(".k.javaslat")
                    lap.locator(".k.javaslat .jv-ok").click()
                    lap.wait_for_function("window.redstring.mentve()", timeout=8000)
                    lk = next((x for x in tarolo.olvas(m, "fo")[0]["kartyak"] if x["id"] == "k-nk0000000a"), {})
                    self.lep("45e kutatás nélkül: a meglévő javaslat-kártya „Elfogadom” gombja működik (a lemezen nincs javaslat / uj mező)",
                             bool(lk) and "javaslat" not in lk and "uj" not in lk, f"lemezen: {lk.get('javaslat')} · {lk.get('uj')}")
                finally:
                    lap.close()
                    sz.shutdown()
                    sz.server_close()
                    szal.join(timeout=5)
        finally:
            if regi_ki is None:
                os.environ.pop("REDSTRING_KUTATAS", None)
            else:
                os.environ["REDSTRING_KUTATAS"] = regi_ki

    # ── a forgatókönyv ────────────────────────────────────────────────────
    def _jatek(self, bongeszo, mappa: Path, alap: str) -> None:
        lap = bongeszo.new_page(viewport={"width": 1360, "height": 860}, reduced_motion="reduce")
        lap.set_default_timeout(8000)
        # idegen címre semmi nem megy ki (bélyegkép, beágyazott lejátszó): megszakítjuk
        lap.route("**/*", lambda r: r.continue_() if r.request.url.startswith(alap) else r.abort())
        lap.on("console", lambda m: self.konzol.append(f"console.{m.type}: {m.text}")
               if m.type == "error" and "Failed to load resource" not in m.text else None)
        lap.on("pageerror", lambda e: self.konzol.append(f"pageerror: {e}"))
        lap.goto(alap + "/")
        lap.wait_for_selector("html.kesz")

        doc = lambda: lap.evaluate("window.redstring.allapot()")  # noqa: E731
        mentve = lambda: lap.wait_for_function("window.redstring.mentve()", timeout=8000)  # noqa: E731

        def kozep(sel: str) -> tuple[float, float]:
            b = lap.locator(sel).first.bounding_box()
            return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2

        def huz(a, b, lepes: int = 12) -> None:
            lap.mouse.move(*a)
            lap.mouse.down()
            lap.mouse.move((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + 20, steps=lepes)
            lap.mouse.move(*b, steps=lepes)
            lap.mouse.up()

        def szabad_katt(sel: str) -> None:
            """Kattintás az elem egy olyan pontjára, amit nem takar más (pl. egy fölötte átfutó madzag) — ahogy az ember is tenné."""
            pont = lap.evaluate("""(sel) => { const el = document.querySelector(sel); if (!el) return null; const r = el.getBoundingClientRect();
                for (const fy of [0.5, 0.25, 0.75]) for (const fx of [0.5, 0.2, 0.8, 0.35, 0.65, 0.08, 0.92]) {
                  const x = r.left + r.width * fx, y = r.top + r.height * fy; const t = document.elementFromPoint(x, y);
                  if (t && (t === el || el.contains(t))) return [x, y]; }
                return null; }""", sel)
            assert pont, f"nincs szabad (nem takart) pont: {sel}"
            lap.mouse.click(*pont)

        def kep(nev: str) -> None:
            if self.kepek:
                self.kepek.mkdir(parents=True, exist_ok=True)
                lap.screenshot(path=str(self.kepek / f"{self.motor}-{nev}.png"))

        if self.csak_v3:     # gyors mutációs ellenőrzés: csak az új lépések
            self._v3(lap, mappa, alap, [sys.executable, "-m", "redstring.cli", "--mappa", str(mappa)], doc, mentve, kozep, huz)
            self.lep("konzolhiba: 0", not self.konzol, "; ".join(self.konzol[:5]))
            return

        # 0. induláskor az üres alap tábla tölt be a mappából
        self.lep("induláskor a mentett (üres) tábla tölt be", doc()["kartyak"] == [] and (mappa / "tablak" / "fo.json").is_file())

        # 1. kártya gépeléssel: cím, alpontok, behúzás
        lap.mouse.dblclick(330, 250)
        lap.keyboard.type("Rádió-kampány"); lap.keyboard.press("Enter")
        lap.keyboard.type("őszi akció"); lap.keyboard.press("Enter")
        lap.keyboard.type("30 mp-es szpot"); lap.keyboard.press("Enter")
        lap.keyboard.press("Tab"); lap.keyboard.type("női hang"); lap.keyboard.press("Enter")
        lap.keyboard.type("stúdió"); lap.keyboard.press("Escape")
        d = doc()
        k = d["kartyak"][0] if d["kartyak"] else {"cim": None, "pontok": []}
        self.lep("kártya + alpontok gépelve (Enter, Tab)", k["cim"] == "Rádió-kampány"
                 and [(x["szoveg"], x["szint"]) for x in k["pontok"]] == [("őszi akció", 0), ("30 mp-es szpot", 0), ("női hang", 1), ("stúdió", 1)],
                 json.dumps(k, ensure_ascii=False))

        # 2. második kártya
        lap.mouse.dblclick(900, 230)
        lap.keyboard.type("Költségvetés"); lap.keyboard.press("Enter"); lap.keyboard.type("keret"); lap.keyboard.press("Escape")
        d = doc()
        if not self.lep("második kártya", len(d["kartyak"]) == 2 and d["kartyak"][1]["cim"] == "Költségvetés"):
            return
        k1, k2 = d["kartyak"][0]["id"], d["kartyak"][1]["id"]

        # 3. tű (T, kattintás, címke)
        lap.keyboard.press("t"); lap.mouse.click(640, 640)
        lap.keyboard.type("HATÁRIDŐ"); lap.keyboard.press("Enter")
        d = doc()
        self.lep("tű címkével", len(d["tuk"]) == 1 and d["tuk"][0].get("cimke") == "HATÁRIDŐ", json.dumps(d["tuk"], ensure_ascii=False))

        # 4. madzag: a kártya tűfejéből a tűhöz
        huz(kozep(f'.k[data-id="{k1}"] .k-tu'), kozep(".t .t-fej"))
        d = doc()
        self.lep("madzag: kártya → tű", len(d["madzagok"]) == 1 and d["madzagok"][0]["a"] == {"kartya": k1} and "tu" in d["madzagok"][0]["b"],
                 json.dumps(d["madzagok"], ensure_ascii=False))

        # 4b. a kártya-szintű madzagvég a kártya ALJÁN ül, ha a másik vég a kártya alatt van (itt: a tű lejjebb van)
        vegek_js = """(id) => { const k = window.redstring.allapot().kartyak.find((x) => x.id === id);
            const el = document.querySelector(`.k[data-id="${id}"]`);
            const m = window.redstring.allapot().madzagok.find((x) => x.a.kartya === id && !x.a.pont);
            const cs = [...document.querySelectorAll(`g.m[data-id="${m.id}"] .m-csomo`)].map((c) => [+c.getAttribute('cx'), +c.getAttribute('cy')]);
            return { a: cs[0], b: cs[1], kx: k.x + el.offsetWidth / 2, teteje: k.y, alja: k.y + el.offsetHeight, van_also: !!el.querySelector('.k-alja') }; }"""
        lap.wait_for_timeout(120)   # a madzag a következő képkockában rajzolódik
        veg = lap.evaluate(vegek_js, k1)
        self.lep("a madzag a kártya ALJÁBÓL indul, ha a másik vég a kártya alatt van", abs(veg["a"][1] - veg["alja"]) < 1 and abs(veg["a"][0] - veg["kx"]) < 1,
                 json.dumps(veg))

        # 5. madzag: alpontból másik kártya alpontjához
        p1, p2 = d["kartyak"][0]["pontok"][0]["id"], d["kartyak"][1]["pontok"][0]["id"]
        huz(kozep(f'.p[data-id="{p1}"] .p-kotes.jobb'), kozep(f'.p[data-id="{p2}"] .p-szoveg'))
        d = doc()
        m2 = [m for m in d["madzagok"] if m["a"].get("pont") == p1]
        self.lep("madzag: alpont → másik kártya alpontja", len(m2) == 1 and m2[0]["b"] == {"kartya": k2, "pont": p2}, json.dumps(d["madzagok"], ensure_ascii=False))

        # 6. jelölés: kutatást igényel (az alponton), számláló az eszköztárban
        noi = d["kartyak"][0]["pontok"][2]["id"]
        lap.locator(f'.p[data-id="{noi}"] .jel').click(force=True)
        d = doc()
        self.lep("jelölés: „kutatást igényel” + számláló", d["kartyak"][0]["pontok"][2].get("jelolesek") == ["kutatas"]
                 and lap.locator("#g-kutatas").is_visible() and lap.locator("#kutatas-db").inner_text() == "1")

        # 7. kihúzás: az alpont pöttye a kártyán kívülre → gyerek-kártya ággal
        szpot = d["kartyak"][0]["pontok"][1]["id"]
        huz(kozep(f'.p[data-id="{szpot}"] .p-potty'), (330, 660))
        d = doc()
        gyerek = [x for x in d["kartyak"] if x["cim"] == "30 mp-es szpot"]
        agak = [m for m in d["madzagok"] if m.get("fajta") == "ag"]
        self.lep("kihúzás gyerek-kártyává (ág a szülő pontjából)", len(gyerek) == 1 and [x["szoveg"] for x in gyerek[0]["pontok"]] == ["női hang", "stúdió"]
                 and len(agak) == 1 and agak[0]["a"] == {"kartya": k1, "pont": szpot} and agak[0]["b"] == {"kartya": gyerek[0]["id"]},
                 json.dumps([x["cim"] for x in d["kartyak"]], ensure_ascii=False) + " ágak: " + json.dumps(agak))

        # 8. visszavonás / újra
        n = len(doc()["kartyak"])
        lap.mouse.click(1250, 760)
        lap.keyboard.press("Meta+z")
        vissza = len(doc()["kartyak"])
        lap.keyboard.press("Meta+Shift+z")
        self.lep("visszavonás és újra", vissza == n - 1 and len(doc()["kartyak"]) == n, f"{n} → {vissza} → {len(doc()['kartyak'])}")

        # 9. nagyítás görgővel (⌘-mal és anélkül is), vissza 100%-ra; pásztázás oldalra görgetéssel
        z0 = lap.evaluate("window.redstring.nezet().z")
        lap.mouse.move(600, 400); lap.mouse.wheel(0, -300)
        zs = lap.evaluate("window.redstring.nezet().z")
        lap.keyboard.down("Meta"); lap.mouse.wheel(0, -300); lap.keyboard.up("Meta")
        z1 = lap.evaluate("window.redstring.nezet().z")
        z1 = z1 if zs > z0 else z0   # a sima görgőnek is nagyítania kell
        lap.keyboard.press("Meta+0")
        tx0 = lap.evaluate("window.redstring.nezet().tx")
        lap.mouse.wheel(120, 0)
        tx1 = lap.evaluate("window.redstring.nezet().tx")
        lap.mouse.wheel(-120, 0)
        self.lep("végtelen vászon: nagyítás és pásztázás", z1 > z0 and abs(lap.evaluate("window.redstring.nezet().z") - 1) < 1e-6 and tx1 == tx0 - 120, f"z {z0} → {z1}; tx {tx0} → {tx1}")

        # 10. MENTÉS: a szerver fájlja egyezik a felülettel; tükör; előzmény
        mentve()
        kep("tabla")
        lemezen, _ = tarolo.olvas(mappa, "fo")
        felulet = doc()
        le = lambda t: json.dumps({**t, "nezet": None}, sort_keys=True, ensure_ascii=False)  # noqa: E731
        self.lep("automata mentés: a lemezen ugyanaz, mint a felületen", le(tarolo.ervenyesit(felulet)) == le(lemezen))
        tukor = (mappa / "tablak" / "fo.md")
        self.lep("Markdown-tükör kiírva", tukor.is_file() and "### Rádió-kampány" in tukor.read_text(encoding="utf-8"))

        # 11. újratöltés: mindig a mentésből tölt
        lap.reload(); lap.wait_for_selector("html.kesz")
        utana = doc()
        self.lep("újratöltés után ugyanaz a tábla", le(felulet) == le(utana), f"kártyák {len(utana['kartyak'])}, madzagok {len(utana['madzagok'])}")
        self.lep("a DOM is mindent kirajzolt", lap.locator(".k").count() == len(utana["kartyak"]) and lap.locator("g.m").count() == len(utana["madzagok"]) and lap.locator(".t").count() == 1)

        # 12. A PARANCS OLVAS: a kivonat név szerint adja a kártyát, az alpontot, a madzagokat és a jelöltet
        kivonat = muveletek.kivonat(lemezen)
        elvart = ["### Rádió-kampány", "- őszi akció", "„Rádió-kampány” — tű „HATÁRIDŐ”", "„Rádió-kampány › őszi akció” — „Költségvetés › keret”",
                  "→ gyerek-kártya: „30 mp-es szpot”", "## Kutatást igényel", "- 30 mp-es szpot › női hang"]
        hianyzik = [s for s in elvart if s not in kivonat]
        self.lep("A parancs olvas: a kivonatban ott a kártya, a madzag-párok, a gyerek és a jelölt", not hianyzik, f"hiányzik: {hianyzik}\n{kivonat}")
        cli = [sys.executable, "-m", "redstring.cli", "--mappa", str(mappa)]
        ki = subprocess.run(cli + ["jeloltek"], cwd=REPO, capture_output=True, text=True, timeout=30)
        self.lep("parancs: `redstring jeloltek` listázza a jelöltet", ki.returncode == 0 and "30 mp-es szpot › női hang" in ki.stdout, ki.stdout + ki.stderr)

        # 13. ÜGYNÖK ÍR: parancsból feltett kártya megjelenik a NYITOTT oldalon, újratöltés nélkül
        ki = subprocess.run(cli + ["kartya", "Ügynöktől jött", "--pont", "első", "--forras", "proba"], cwd=REPO, capture_output=True, text=True, timeout=30)
        ok = ki.returncode == 0
        if ok:
            try:
                lap.wait_for_function("window.redstring.allapot().kartyak.some(k => k.cim === 'Ügynöktől jött')", timeout=9000)
            except Exception as e:  # noqa: BLE001
                ok = False
                ki.stderr += str(e)[:200]
        uj = [x for x in doc()["kartyak"] if x["cim"] == "Ügynöktől jött"]
        self.lep("ügynök ír: a parancsból feltett kártya megjelenik a nyitott táblán (ÚJ · proba)", ok and len(uj) == 1 and uj[0].get("forras") == "proba"
                 and lap.locator(f'.k[data-id="{uj[0]["id"]}"] .k-ujjel').count() == 1 and len(doc()["kartyak"]) == len(utana["kartyak"]) + 1, ki.stdout + ki.stderr)

        # 14. LINKEK: YouTube beillesztve a táblára → kártya bélyegképes csempével; előnézet
        lap.mouse.move(1080, 600)
        lap.evaluate("""(url) => { const dt = new DataTransfer(); dt.setData('text/plain', url);
            document.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true })); }""", YT)
        lap.wait_for_selector(".l.l-youtube")
        linkes = [x for x in doc()["kartyak"] if x.get("linkek")]
        l0 = linkes[0]["linkek"][0] if linkes else {}
        self.lep("YouTube-link: cím + bélyegkép a csempén", len(linkes) == 1 and linkes[0]["cim"] == "Próbavideó címe" and l0.get("tipus") == "youtube"
                 and l0.get("kep", "").startswith("https://i.ytimg.com/vi/dQw4w9WgXcQ/") and lap.locator(".l.l-youtube img.l-kep").count() == 1, json.dumps(linkes, ensure_ascii=False))
        lap.locator(".l.l-youtube .l-cim").click()
        lap.wait_for_selector("#elonezet iframe")
        src = lap.locator("#elonezet iframe").get_attribute("src") or ""
        self.lep("YouTube-előnézet: beágyazott lejátszó a keretben", src.startswith("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"), src)
        kep("elonezet")
        lap.keyboard.press("Escape")
        self.lep("az előnézet Esc-re bezárul", lap.locator("#elonezet").is_hidden())

        # 15. Drive-mappa link kártyához (helyi menü → csatolás) + helyi mappa megnyitása
        def csatol(ertek: str, kid: str | None = None) -> None:
            lap.locator(f'.k[data-id="{kid or k2}"] .k-cim').click(button="right")
            lap.locator("#menu .menu-tetel", has_text="Link vagy mappa csatolása").click()
            lap.locator(".link-ker input").fill(ertek)
            lap.keyboard.press("Enter")

        csatol(DRIVE_MAPPA)
        lap.wait_for_selector(f'.k[data-id="{k2}"] .l.l-drive-mappa')
        csatol(str(mappa))
        lap.wait_for_selector(f'.k[data-id="{k2}"] .l.l-mappa')
        linkek = next(x for x in doc()["kartyak"] if x["id"] == k2)["linkek"]
        self.lep("Drive-mappa és helyi mappa csatolva a kártyához", [x["tipus"] for x in linkek] == ["drive-mappa", "mappa"], json.dumps(linkek, ensure_ascii=False))
        szabad_katt(f'.k[data-id="{k2}"] .l.l-mappa')   # a csempe egy részén átfuthat a tűhöz menő madzag
        lap.wait_for_selector("#elonezet .elo-lista .ml-sor")
        lap.locator("#elonezet .gomb", has_text="Megnyitás a Finderben").click()
        lap.wait_for_timeout(400)
        self.lep("helyi mappa: megnyitás a Finderben (a hívás megtörtént, csak megmutatás)", len(self.felfedve) == 1 and Path(self.felfedve[0]).resolve() == mappa.resolve(), str(self.felfedve))
        lap.keyboard.press("Escape")
        lap.locator(f'.k[data-id="{k2}"] .l.l-drive-mappa .l-cim').click()
        lap.wait_for_selector("#elonezet iframe")
        src = lap.locator("#elonezet iframe").get_attribute("src") or ""
        self.lep("Drive-mappa előnézet-keret", src.startswith("https://drive.google.com/embeddedfolderview?id=1AbCdEf"), src)
        lap.keyboard.press("Escape")

        # 15b. az eszköztár Link gombja: kijelölés nélkül új kártya lesz a linkből; egy kijelölt kártyánál ahhoz csatol
        lap.mouse.click(1250, 760)
        n0 = len(doc()["kartyak"])
        lap.locator("#g-link").click()
        lap.locator(".link-ker input").fill("https://example.com/cikk")
        lap.keyboard.press("Enter")
        lap.wait_for_function(f"window.redstring.allapot().kartyak.length === {n0 + 1}")
        uj_k = doc()["kartyak"][-1]
        ok_uj = [x["tipus"] for x in uj_k["linkek"]] == ["web"] and uj_k["linkek"][0]["cim"] == "example.com"
        lap.locator(f'.k[data-id="{k1}"] .k-fej').click(position={"x": 4, "y": 4})
        lap.keyboard.press("Escape")
        lap.locator("#g-link").click()
        lap.locator(".link-ker input").fill("https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/edit")
        lap.keyboard.press("Enter")
        lap.wait_for_selector(f'.k[data-id="{k1}"] .l.l-google-doc')
        k1_linkek = next(x for x in doc()["kartyak"] if x["id"] == k1)["linkek"]
        self.lep("Link gomb: új kártya a linkből, illetve csatolás a kijelölt kártyához", ok_uj and [x["tipus"] for x in k1_linkek] == ["google-doc"]
                 and k1_linkek[0]["cim"] == "Google-dokumentum", json.dumps([uj_k["linkek"], k1_linkek], ensure_ascii=False))

        # 16. EXPORT: JSON Canvas a mappába
        mentve()
        lap.locator("#g-export").click()
        lap.wait_for_selector("#ertesites:not([hidden])")
        exp = mappa / "export" / "fo.canvas"
        ok = exp.is_file()
        canvas = json.loads(exp.read_text(encoding="utf-8")) if ok else {}
        self.lep("export: JSON Canvas fájl a mappában", ok and len(canvas.get("nodes", [])) == len(doc()["kartyak"]) + 1 and len(canvas.get("edges", [])) >= 3, lap.locator("#ertesites").inner_text())

        # 17. MENTÉSEK: korábbi állapot visszatöltése, és ⌘Z-vel vissza
        mentve()
        elotte = doc()
        lista = tarolo.mentesek(mappa, "fo")
        lap.locator("#g-mentesek").click()
        lap.wait_for_selector("#mentesek-panel .mentes")
        self.lep("mentések: az előzmény látszik a panelen", len(lista) >= 1 and lap.locator("#mentesek-panel .mentes").count() == len(lista), f"{len(lista)} mentés")
        regi = tarolo.mentes_olvas(mappa, "fo", lista[-1]["id"])  # a legrégebbi: az üres induló tábla
        gomb = lap.locator("#mentesek-panel .mentes .gomb").last
        gomb.click(); gomb.click()
        lap.wait_for_selector("#mentesek-panel", state="hidden")
        self.lep("visszatöltés: a tábla a régi mentés tartalmát mutatja", le(tarolo.ervenyesit(doc())) == le(regi) and le(tarolo.olvas(mappa, "fo")[0]) == le(regi), f"kártyák: {len(doc()['kartyak'])}")
        lap.mouse.click(1250, 760)
        lap.keyboard.press("Meta+z")
        mentve()
        self.lep("⌘Z visszahozza a visszatöltés előtti állapotot (és el is menti)", le(doc()) == le(elotte) and le(tarolo.olvas(mappa, "fo")[0]) == le(tarolo.ervenyesit(elotte)))

        # ── a javítások gátjai ──────────────────────────────────────────────────────
        tu_cimkek = lambda t: [x.get("cimke") for x in t["tuk"]]  # noqa: E731
        kartya_cimek = lambda t: [x["cim"] for x in t["kartyak"]]  # noqa: E731

        def uj_tu(cimke: str, y: int = 130) -> None:
            lap.keyboard.press("t"); lap.mouse.click(1300, y)
            lap.keyboard.type(cimke); lap.keyboard.press("Enter")

        # 19. ⌘Z a külső (ügynöktől jött) kártyát NEM törli: csak a saját lépés megy vissza
        uj_tu("SAJÁT LÉPÉS")
        mentve()
        ki = subprocess.run(cli + ["kartya", "Kutatás eredménye", "--pont", "lelet", "--forras", "ugynok"], cwd=REPO, capture_output=True, text=True, timeout=30)
        lap.wait_for_function("window.redstring.allapot().kartyak.some(k => k.cim === 'Kutatás eredménye')", timeout=9000)
        lap.mouse.click(1250, 760)
        for _ in range(4):
            if "SAJÁT LÉPÉS" not in tu_cimkek(doc()) and len(doc()["tuk"]) == 1:
                break
            lap.keyboard.press("Meta+z")
        lap.wait_for_timeout(900)
        mentve()
        lemez = tarolo.olvas(mappa, "fo")[0]
        self.lep("⌘Z külső írás után: a saját lépés visszavonva, az ügynök kártyája a lemezen megmarad", ki.returncode == 0
                 and "Kutatás eredménye" in kartya_cimek(lemez) and "SAJÁT LÉPÉS" not in tu_cimkek(lemez) and len(lemez["tuk"]) == 1,
                 f"kártyák: {kartya_cimek(lemez)} · tűk: {tu_cimkek(lemez)}")

        # 20. kilépés előtti mentés ÜTKÖZÉSSEL: a figyelő nem látja a külső írást → a mentés 409-et kap, összefésül,
        #     újra ment, és csak akkor ad igazat, amikor a helyi jegyzet tényleg a lemezen van
        put_kodok: list[int] = []
        lap.on("response", lambda r: put_kodok.append(r.status) if r.request.method == "PUT" and "/api/tabla/fo" in r.url else None)
        lap.route("**/api/tabla/fo/verzio", lambda r: r.abort())
        ki = subprocess.run(cli + ["kartya", "Közben írta az ügynök", "--forras", "ugynok"], cwd=REPO, capture_output=True, text=True, timeout=30)
        uj_tu("UTOLSÓ JEGYZET")
        eredmeny = lap.evaluate("window.redstring.azonnalMent()")
        lemez = tarolo.olvas(mappa, "fo")[0]
        lap.unroute("**/api/tabla/fo/verzio")
        self.lep("kilépés előtti mentés ütközésnél: igaz eredmény, a lemezen a helyi jegyzet ÉS a külső kártya", ki.returncode == 0 and eredmeny is True
                 and 409 in put_kodok and "UTOLSÓ JEGYZET" in tu_cimkek(lemez) and "Közben írta az ügynök" in kartya_cimek(lemez),
                 f"eredmény: {eredmeny} · PUT-kódok: {put_kodok} · tűk: {tu_cimkek(lemez)} · kártyák: {kartya_cimek(lemez)}")

        # 21. megszakított húzás (pointercancel): a kártya visszaáll, nem marad mentetlen, visszavonhatatlan változás
        mentve()
        fej = kozep(f'.k[data-id="{k1}"] .k-fej')
        hely = lambda: next((x["x"], x["y"]) for x in doc()["kartyak"] if x["id"] == k1)  # noqa: E731
        h0 = hely()
        lap.mouse.move(*fej); lap.mouse.down(); lap.mouse.move(fej[0] + 90, fej[1] + 50, steps=8)
        kozben = hely()
        lap.evaluate("document.querySelector('#tabla').dispatchEvent(new PointerEvent('pointercancel', { pointerId: 1, bubbles: true }))")
        lap.mouse.up()
        mentve()
        lemez_hely = next((x["x"], x["y"]) for x in tarolo.olvas(mappa, "fo")[0]["kartyak"] if x["id"] == k1)
        self.lep("megszakított húzás: a kártya a kiinduló helyén (a felületen és a lemezen is)", kozben != h0 and hely() == h0 and lemez_hely == h0,
                 f"{h0} → {kozben} → {hely()} · lemez: {lemez_hely}")
        lap.mouse.click(1250, 760)

        # 22. linkhatár: az 50. link után a csatolás elutasítva (értesítéssel), és a mentés NEM akad meg
        t, ver = tarolo.olvas(mappa, "fo")
        celk = next(x for x in t["kartyak"] if x["id"] == k2)
        celk["linkek"] += [{"id": f"l-toltelek{i:02d}", "url": f"https://example.com/{i}", "tipus": "web", "cim": f"link {i}"} for i in range(50 - len(celk["linkek"]))]
        tarolo.ir(mappa, "fo", t, ver)
        lap.wait_for_function(f"window.redstring.allapot().kartyak.find(k => k.id === '{k2}').linkek.length === 50", timeout=9000)
        csatol("https://example.com/az-otvenegyedik")
        lap.wait_for_function("(() => { const e = document.querySelector('#ertesites'); return e && !e.hidden && e.textContent.includes('legfeljebb 50'); })()")
        uj_tu("LINKHATÁR UTÁN", 180)
        lap.wait_for_timeout(900)
        mentve()
        lemez = tarolo.olvas(mappa, "fo")[0]
        self.lep("51. link elutasítva, és utána a tábla tovább mentődik", len(next(x for x in doc()["kartyak"] if x["id"] == k2)["linkek"]) == 50
                 and len(next(x for x in lemez["kartyak"] if x["id"] == k2)["linkek"]) == 50 and "LINKHATÁR UTÁN" in tu_cimkek(lemez),
                 f"tűk a lemezen: {tu_cimkek(lemez)} · állapot: {lap.locator('#allapot').get_attribute('data-s')}")

        # 23. nagy tábla (64 KiB fölött): a lapzáráskor indított mentés is kimegy (a böngésző a nagy „keepalive” kérést el sem indítaná)
        t, ver = tarolo.olvas(mappa, "fo")
        t["kartyak"].append({"id": "k-nagytabla0", "x": 3000, "y": 3000, "szel": 260, "cim": "Nagy", "jelolesek": [], "linkek": [],
                             "pontok": [{"id": f"p-nagy{i:06d}", "szoveg": "hosszú szöveg " * 250, "szint": 0, "jelolesek": []} for i in range(24)]})
        tarolo.ir(mappa, "fo", t, ver)
        lap.wait_for_function("window.redstring.allapot().kartyak.some(k => k.id === 'k-nagytabla0')", timeout=9000)
        meret = len(tarolo.sorosit(tarolo.olvas(mappa, "fo")[0]))
        uj_tu("LAPZÁRÁS ELŐTT", 230)
        lap.evaluate("window.dispatchEvent(new Event('pagehide'))")
        megvan = False
        for _ in range(10):  # 500 ms-on belül (az automata mentés csak 700 ms után indulna)
            lap.wait_for_timeout(50)
            if "LAPZÁRÁS ELŐTT" in tu_cimkek(tarolo.olvas(mappa, "fo")[0]):
                megvan = True
                break
        self.lep("lapzáráskor indított mentés 64 KiB fölötti táblánál is kimegy, hibajelzés nélkül", meret > 70000 and megvan
                 and lap.locator("#allapot").get_attribute("data-s") != "hiba", f"táblaméret: {meret} bájt · a lemezen: {megvan} · állapot: {lap.locator('#allapot').get_attribute('data-s')}")
        mentve()

        # 24. Backspace a hosszhatáron: ha a két alpont együtt nem fér egy pontba, nem olvadnak össze (szöveg nem vész el)
        t, ver = tarolo.olvas(mappa, "fo")
        t["kartyak"].append({"id": "k-hosszhatar", "x": 3400, "y": 3000, "szel": 260, "cim": "Határ", "jelolesek": [], "linkek": [],
                             "pontok": [{"id": "p-tele000000", "szoveg": "x" * 4000, "szint": 0, "jelolesek": []},
                                        {"id": "p-elveszik00", "szoveg": "ELVESZIK", "szint": 0, "jelolesek": []}]})
        tarolo.ir(mappa, "fo", t, ver)
        lap.wait_for_function("window.redstring.allapot().kartyak.some(k => k.id === 'k-hosszhatar')", timeout=9000)
        cel = lap.locator('.p[data-id="p-elveszik00"] .p-szoveg').bounding_box()  # a nézeten kívül van: odagörgetünk
        lap.evaluate("([x, y]) => window.redstring.nezetTol(x, y)", [cel["x"] - 600, cel["y"] - 400])
        lap.wait_for_timeout(200)
        lap.mouse.click(*kozep('.p[data-id="p-elveszik00"] .p-szoveg'))
        lap.wait_for_function("document.activeElement && document.activeElement.isContentEditable")
        lap.evaluate("""() => { const el = document.activeElement; const r = document.createRange(); r.setStart(el.firstChild || el, 0); r.collapse(true);
            const s = window.getSelection(); s.removeAllRanges(); s.addRange(r); }""")
        lap.keyboard.press("Backspace")
        lap.keyboard.press("Escape")
        hk = next(x for x in doc()["kartyak"] if x["id"] == "k-hosszhatar")
        self.lep("Backspace a hosszhatáron: a két alpont megmarad, szöveg nem vész el", [(len(x["szoveg"]), x["szoveg"][:8]) for x in hk["pontok"]] == [(4000, "xxxxxxxx"), (8, "ELVESZIK")],
                 str([(len(x["szoveg"]), x["szoveg"][:8]) for x in hk["pontok"]]))
        lap.keyboard.press("Meta+0")
        mentve()

        # 25. visszatöltés: ha a mostani állapotot nem sikerül elmenteni, a visszatöltés ELMARAD (nem írja felül a nem mentett munkát)
        lap.route("**/api/tabla/fo", lambda r: r.fulfill(status=400, content_type="application/json", body='{"hiba": "próba-hiba"}')
                  if r.request.method == "PUT" else r.continue_())
        lap.mouse.dblclick(1250, 760)
        lap.keyboard.type("Nem mentett munka"); lap.keyboard.press("Escape")
        lap.locator("#g-mentesek").click()
        lap.wait_for_selector("#mentesek-panel .mentes")
        gomb = lap.locator("#mentesek-panel .mentes .gomb").last
        gomb.click(); gomb.click()
        try:
            lap.wait_for_function("(() => { const e = document.querySelector('#ertesites'); return e && !e.hidden && e.textContent.includes('visszatöltés elmaradt'); })()", timeout=6000)
            szolt = True
        except Exception:  # noqa: BLE001
            szolt = False
        megvan = "Nem mentett munka" in kartya_cimek(doc())
        lap.unroute("**/api/tabla/fo")
        lap.keyboard.press("Escape")
        try:
            lap.wait_for_function("window.redstring.mentve()", timeout=20000)  # a hiba utáni újrapróbálás (várakozással) kiírja
            kiirva = "Nem mentett munka" in kartya_cimek(tarolo.olvas(mappa, "fo")[0])
        except Exception:  # noqa: BLE001
            kiirva = False
        self.lep("visszatöltés sikertelen mentés után: elmarad, a nem mentett kártya megmarad, és később kiíródik", szolt and megvan and kiirva,
                 f"értesítés: {szolt} · a felületen megvan: {megvan} · a lemezre került: {kiirva}")
        self.konzol[:] = [k for k in self.konzol if "400" not in k]  # a szándékosan előidézett 400-as válasz konzolsora nem hiba

        # ── Strings 2: kezelhetőség ────────────────────────────────────────────────────────────────────────
        def latoba(sel: str) -> None:
            b = lap.locator(sel).first.bounding_box()
            lap.evaluate("([x, y]) => window.redstring.nezetTol(x, y)", [b["x"] - 480, b["y"] - 300])
            lap.wait_for_timeout(200)

        # 26. súgó-panel: a ? gombra nyílik, Esc-re zárul
        lap.locator("#g-sugo").click()
        nyitva = lap.locator("#sugo-panel").is_visible() and lap.locator("#sugo-panel dt").count() >= 15
        lap.keyboard.press("Escape")
        self.lep("súgó-panel: nyílik (mozdulatok és billentyűk), Esc-re zárul", nyitva and lap.locator("#sugo-panel").is_hidden())

        # 27. alpont átrendezése húzással a kártyán belül (a kihúzott pont is rendezhető; az ága megmarad)
        latoba(f'.k[data-id="{k1}"]')
        pontok0 = [x["szoveg"] for x in next(x for x in doc()["kartyak"] if x["id"] == k1)["pontok"]]
        elso = lap.locator(f'.k[data-id="{k1}"] .p').first.bounding_box()
        huz(kozep(f'.p[data-id="{szpot}"] .p-potty'), (elso["x"] + 60, elso["y"] + 2))
        mentve()
        kk = next(x for x in doc()["kartyak"] if x["id"] == k1)
        agak = [m for m in doc()["madzagok"] if m.get("fajta") == "ag" and m["a"] == {"kartya": k1, "pont": szpot}]
        lemez_sorrend = [x["szoveg"] for x in next(x for x in tarolo.olvas(mappa, "fo")[0]["kartyak"] if x["id"] == k1)["pontok"]]
        self.lep("alpont átrendezése húzással: az új sorrend a lemezen, az ág megmaradt", pontok0[:2] == ["őszi akció", "30 mp-es szpot"]
                 and [x["szoveg"] for x in kk["pontok"]][:2] == ["30 mp-es szpot", "őszi akció"] and lemez_sorrend[:2] == ["30 mp-es szpot", "őszi akció"] and len(agak) == 1,
                 f"{pontok0} → {[x['szoveg'] for x in kk['pontok']]} · lemez: {lemez_sorrend} · ágak: {len(agak)}")

        # 28. több tábla: új tábla létrehozása a váltóból, kártya rá, vissza a fő táblára
        fo_kartyak = len(doc()["kartyak"])
        lap.locator("#tabla-cim").click()
        lap.locator("#menu .menu-tetel", has_text="Új tábla").click()
        lap.locator(".link-ker input").fill("Ingatlan ötletek")
        lap.keyboard.press("Enter")
        lap.wait_for_function("location.search.includes('t=ingatlan-otletek') && !location.search.includes('cim=') && document.documentElement.classList.contains('kesz')", timeout=9000)
        uj_ok = doc()["kartyak"] == [] and doc()["cim"] == "Ingatlan ötletek" and (mappa / "tablak" / "ingatlan-otletek.json").is_file()
        lap.mouse.dblclick(420, 320)
        lap.keyboard.type("Másik tábla kártyája"); lap.keyboard.press("Escape")
        mentve()
        masik = [x["cim"] for x in tarolo.olvas(mappa, "ingatlan-otletek")[0]["kartyak"]]
        lap.locator("#tabla-cim").click()
        lap.wait_for_selector("#menu .menu-tetel")   # a menü a táblák lekérése után nyílik
        valaszthato = lap.locator("#menu .menu-tetel").all_inner_texts()
        lap.locator("#menu .menu-tetel", has_text="Fő tábla").click()
        lap.wait_for_function("!location.search.includes('t=') && document.documentElement.classList.contains('kesz') && window.redstring.allapot().kartyak.length > 0", timeout=9000)
        self.lep("több tábla: új tábla a váltóból, a kártya a saját táblájára mentődik, vissza a fő táblára", uj_ok and masik == ["Másik tábla kártyája"]
                 and len(doc()["kartyak"]) == fo_kartyak and "Másik tábla kártyája" not in kartya_cimek(doc()) and any("Ingatlan ötletek" in x for x in valaszthato),
                 f"új tábla rendben: {uj_ok} · a másik táblán: {masik} · a fő táblán {len(doc()['kartyak'])}/{fo_kartyak} kártya · menü: {valaszthato}")

        # ── Strings 2: csatolmányok ────────────────────────────────────────────────────────────────────────
        import base64
        import urllib.error
        import urllib.parse
        import urllib.request

        anyag = mappa / "anyag"
        (anyag / "al").mkdir(parents=True)
        (anyag / "jegyzet.md").write_text("---\ncimke: proba\n---\n# Ingatlan-jegyzet\n\nEz **fontos** és `kód` is van benne.\n\n- [x] telek megnézve\n- [ ] ár alku\n  - beljebb\n\n"
                                          "[veszélyes](javascript:alert(1)) és [rendes](https://example.com/hirdetes).\n\n<script>window.FELTORVE = 1</script>\n", encoding="utf-8")
        (anyag / "adat.txt").write_text("sima szöveg\nmásodik sor\n", encoding="utf-8")
        (anyag / "al" / "belso.md").write_text("# Belső jegyzet\n", encoding="utf-8")
        (anyag / ".rejtett").write_text("x", encoding="utf-8")
        (anyag / "foto.png").write_bytes(png(40, 30, (185, 17, 45)))
        beillesztett = png(64, 48, (237, 128, 8))

        ki = subprocess.run(cli + ["kartya", "Csatolmányok", "--forras", "proba"], cwd=REPO, capture_output=True, text=True, timeout=30)
        lap.wait_for_function("window.redstring.allapot().kartyak.some(k => k.cim === 'Csatolmányok')", timeout=9000)
        cs = next(x["id"] for x in doc()["kartyak"] if x["cim"] == "Csatolmányok")
        cs_linkek = lambda: next(x for x in doc()["kartyak"] if x["id"] == cs)["linkek"]  # noqa: E731
        latoba(f'.k[data-id="{cs}"]')

        # 29. FÁJL + MD: helyi md-fájl hivatkozása → csempe → formázott előnézet a fájl valódi tartalmával; a veszélyes link nem él
        csatol(str(anyag / "jegyzet.md"), cs)
        lap.wait_for_selector(f'.k[data-id="{cs}"] .l.l-fajl')
        l_md = next((x for x in cs_linkek() if x["tipus"] == "fajl"), {})
        lap.locator(f'.k[data-id="{cs}"] .l.l-fajl .l-cim').click()
        lap.wait_for_selector("#elonezet .md h1")
        md_ok = (lap.locator("#elonezet .md h1").inner_text() == "Ingatlan-jegyzet" and lap.locator("#elonezet .md strong").inner_text() == "fontos"
                 and lap.locator("#elonezet .md li input[type=checkbox]").count() == 2 and lap.locator("#elonezet .md a.md-link").count() == 1
                 and lap.locator("#elonezet .md a.md-link").get_attribute("href") == "https://example.com/hirdetes"
                 and lap.locator("#elonezet script").count() == 0 and "veszélyes" in lap.locator("#elonezet .md").inner_text()
                 and lap.evaluate("window.FELTORVE === undefined"))
        lap.keyboard.press("Escape")
        try:
            urllib.request.urlopen(f"{alap}/api/fajl?tabla=fo&ut=" + urllib.parse.quote("/etc/hosts"), timeout=5)
            tiltva = False
        except urllib.error.HTTPError as h:
            tiltva = h.code == 403
        self.lep("fájl + md: a csatolt md formázott előnézetben (pipák, kiemelés), a veszélyes link és a <script> nem él; csatolatlan fájl 403",
                 Path(str(l_md.get("url"))).resolve() == (anyag / "jegyzet.md").resolve() and l_md.get("cim") == "jegyzet.md" and md_ok and tiltva,
                 f"link: {l_md} · előnézet rendben: {md_ok} · csatolatlan tiltva: {tiltva}")

        # 29b. nagy md (a szerver 1 MB-os határán belül, egyetlen óriás bekezdés): az előnézet mindkét motoron felépül, kivétel nélkül
        (mappa / "nagy.md").write_text("x  \n" * 140000, encoding="utf-8")
        csatol(str(mappa / "nagy.md"), cs)
        lap.wait_for_function(f"window.redstring.allapot().kartyak.find(k => k.id === '{cs}').linkek.some(l => l.cim === 'nagy.md')")
        lap.locator(f'.k[data-id="{cs}"] .l.l-fajl', has_text="nagy.md").locator(".l-cim").click()
        try:
            lap.wait_for_selector("#elonezet .md", timeout=15000)
            nagy_ok = lap.locator("#elonezet .md").inner_text()[:1] == "x" and lap.locator("#elonezet .md-csonk").count() == 1
        except Exception:  # noqa: BLE001
            nagy_ok = False
        lap.keyboard.press("Escape")
        self.lep("nagy md-fájl előnézete: felépül (a túl hosszú rész levágva, jelzéssel), nincs kivétel", nagy_ok and not self.konzol, "; ".join(self.konzol[:2]))

        # 30. MAPPA: a csatolt mappa tartalma listában (mappák elöl, rejtett kimarad), belépés, vissza, fájl előnézete és csatolása a listából
        csatol(str(anyag), cs)
        lap.wait_for_selector(f'.k[data-id="{cs}"] .l.l-mappa')
        szabad_katt(f'.k[data-id="{cs}"] .l.l-mappa')
        lap.wait_for_selector("#elonezet .elo-lista .ml-sor")
        nevek = lap.locator("#elonezet .ml-nev").all_inner_texts()
        lap.locator("#elonezet .ml-nyit", has_text="al").first.click()
        lap.wait_for_function("document.querySelectorAll('#elonezet .ml-nev').length === 1 && document.querySelector('#elonezet .ml-nev').textContent === 'belso.md'")
        lap.locator("#elonezet .gomb", has_text="Vissza").click()
        lap.wait_for_function("document.querySelectorAll('#elonezet .ml-nev').length === 4")
        lap.locator("#elonezet .ml-nyit", has_text="adat.txt").click()
        lap.wait_for_selector("#elonezet pre.elo-szoveg")
        szoveg_ok = "második sor" in lap.locator("#elonezet pre.elo-szoveg").inner_text()
        lap.locator("#elonezet .gomb", has_text="Vissza").click()
        lap.wait_for_selector("#elonezet .elo-lista .ml-sor")
        lap.locator("#elonezet .ml-sor", has_text="adat.txt").locator(".ml-csatol").click()
        lap.wait_for_function(f"window.redstring.allapot().kartyak.find(k => k.id === '{cs}').linkek.some(l => l.tipus === 'fajl' && l.cim === 'adat.txt')")
        lap.keyboard.press("Escape")
        self.lep("mappa: tartalom listában (mappák elöl, rejtett nélkül), belépés és vissza, fájl előnézete, csatolás a listából",
                 nevek == ["al", "adat.txt", "foto.png", "jegyzet.md"] and szoveg_ok, f"lista: {nevek} · szöveg-előnézet: {szoveg_ok}")

        # 30b. RÉGI link: az 1.x változat a FÁJLT is „mappa” linkként mentette — az ilyen csempe fájlként nyílik meg, hibaüzenet nélkül
        mentve()
        t, ver = tarolo.olvas(mappa, "fo")
        hely_cs = next(x for x in t["kartyak"] if x["id"] == cs)
        t["kartyak"].append({"id": "k-regilink00", "x": hely_cs["x"], "y": hely_cs["y"] - 140, "szel": 260, "cim": "Régi link", "jelolesek": [], "pontok": [],
                             "linkek": [{"id": "l-regilink00", "url": str(anyag / "jegyzet.md"), "tipus": "mappa", "cim": "jegyzet.md"}]})
        tarolo.ir(mappa, "fo", t, ver)
        lap.wait_for_selector('.k[data-id="k-regilink00"] .l.l-mappa', timeout=9000)
        felfed_elott = len(self.felfedve)
        szabad_katt('.k[data-id="k-regilink00"] .l.l-mappa')
        try:
            lap.wait_for_function(f"(() => {{ const h = document.querySelector('#elonezet .md h1'); return (h && h.textContent === 'Ingatlan-jegyzet') || false; }})()", timeout=6000)
            megnyilt = True
        except Exception:  # noqa: BLE001
            megnyilt = len(self.felfedve) > felfed_elott      # a Finder is jó (a régi viselkedés)
        hibat_irt = lap.evaluate("(() => { const e = document.querySelector('#ertesites'); return !!e && !e.hidden && /nem mappa|nem olvashat/.test(e.textContent); })()")
        lap.keyboard.press("Escape")
        self.lep("régi (1.x) fájl-link „mappa” típussal: megnyílik (előnézet vagy Finder), hibaüzenet nélkül", megnyilt and not hibat_irt,
                 f"megnyílt: {megnyilt} · hibaüzenet: {hibat_irt} · értesítés: {lap.locator('#ertesites').inner_text()[:120]}")
        latoba(f'.k[data-id="{cs}"]')

        # 31. KÉP: beillesztés a vágólapról a kijelölt kártyára → másolat a képtárban → bélyegkép → nagy előnézet; ráhúzás üres helyre → új kártya;
        #     útvonallal megadott kép is MÁSOLAT lesz (döntés)
        lap.keyboard.press("Escape")
        lap.locator(f'.k[data-id="{cs}"] .k-fej').click(position={"x": 4, "y": 4})
        fajl_js = """(b64) => { const bin = atob(b64); const u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i += 1) u[i] = bin.charCodeAt(i);
            const dt = new DataTransfer(); dt.items.add(new File([u], 'image.png', { type: 'image/png' })); return dt; }"""
        lap.evaluate(f"(b64) => {{ const dt = ({fajl_js})(b64); document.dispatchEvent(new ClipboardEvent('paste', {{ clipboardData: dt, bubbles: true, cancelable: true }})); }}",
                     base64.b64encode(beillesztett).decode())
        lap.wait_for_selector(f'.k[data-id="{cs}"] .l.l-kepes img')
        lap.wait_for_function(f"(() => {{ const i = document.querySelector('.k[data-id=\"{cs}\"] .l-kepes img'); return i && i.complete && i.naturalWidth === 64; }})()")
        l_kep = next((x for x in cs_linkek() if x["tipus"] == "kep"), {})
        tarolt = mappa / "csatolmanyok" / "fo" / str(l_kep.get("azon"))
        lap.locator(f'.k[data-id="{cs}"] .l.l-kepes').click()
        lap.wait_for_selector("#elonezet .elo-kep img")
        nagy_ok = lap.wait_for_function("(() => { const i = document.querySelector('#elonezet .elo-kep img'); return i && i.complete && i.naturalWidth === 64; })()") is not None
        lap.keyboard.press("Escape")
        csatol(str(anyag / "foto.png"), cs)
        lap.wait_for_function(f"window.redstring.allapot().kartyak.find(k => k.id === '{cs}').linkek.filter(l => l.tipus === 'kep').length === 2")
        kepek = [x for x in cs_linkek() if x["tipus"] == "kep"]
        n_elott = len(doc()["kartyak"])
        lap.evaluate(f"""(b64) => {{ const dt = ({fajl_js})(b64); const t = document.querySelector('#tabla');
            t.dispatchEvent(new DragEvent('drop', {{ dataTransfer: dt, bubbles: true, cancelable: true, clientX: 1250, clientY: 760 }})); }}""", base64.b64encode(beillesztett).decode())
        lap.wait_for_function(f"window.redstring.allapot().kartyak.length === {n_elott + 1}")
        ejtett = doc()["kartyak"][-1]
        mentve()
        lap.reload(); lap.wait_for_selector("html.kesz")
        latoba(f'.k[data-id="{cs}"]')
        ujra_ok = lap.wait_for_function(f"(() => {{ const i = document.querySelector('.k[data-id=\"{cs}\"] .l-kepes img'); return i && i.complete && i.naturalWidth > 0; }})()") is not None
        self.lep("kép: beillesztve a képtárba kerül (tartalom szerinti néven), bélyegkép + nagy előnézet, útvonalból is másolat, ráhúzva új kártya, újratöltés után megvan",
                 l_kep.get("url") == f"csatolmany/{l_kep.get('azon')}" and tarolt.is_file() and tarolt.read_bytes() == beillesztett and nagy_ok
                 and len(kepek) == 2 and all((mappa / "csatolmanyok" / "fo" / x["azon"]).is_file() for x in kepek)
                 and [x["tipus"] for x in ejtett["linkek"]] == ["kep"] and ujra_ok,
                 f"link: {l_kep} · tárolva: {tarolt.is_file()} · képek a kártyán: {len(kepek)} · ejtett kártya: {ejtett['linkek']}")

        # 32. PINTEREST: a link csempéje képpel és címmel; kattintásra a pin beágyazott előnézete
        csatol("https://hu.pinterest.com/pin/99360735500167749/", cs)
        lap.wait_for_selector(f'.k[data-id="{cs}"] .l.l-pinterest')
        l_pin = next((x for x in cs_linkek() if x["tipus"] == "pinterest"), {})
        lap.locator(f'.k[data-id="{cs}"] .l.l-pinterest .l-cim').click()
        lap.wait_for_selector("#elonezet iframe")
        pin_src = lap.locator("#elonezet iframe").get_attribute("src") or ""
        lap.keyboard.press("Escape")
        self.lep("Pinterest: csempe címmel és képpel, beágyazott előnézet", l_pin.get("cim") == "Próba-pin" and str(l_pin.get("kep", "")).startswith("https://i.pinimg.com/")
                 and l_pin.get("azon") == "99360735500167749" and lap.locator(f'.k[data-id="{cs}"] .l.l-pinterest img.l-kep').count() == 1
                 and pin_src.startswith("https://assets.pinterest.com/ext/embed.html?id=99360735500167749"), f"{l_pin} · {pin_src}")

        # 33. ÜGYNÖK LÁTJA ÉS CSATOL: a parancsból csatolt fájl megjelenik a nyitott táblán; a kivonat és a tükör útvonallal mutatja a csatolmányokat
        mentve()
        ki = subprocess.run(cli + ["csatol", "Csatolmányok", str(anyag / "al" / "belso.md")], cwd=REPO, capture_output=True, text=True, timeout=30)
        try:
            lap.wait_for_function(f"window.redstring.allapot().kartyak.find(k => k.id === '{cs}').linkek.some(l => l.tipus === 'fajl' && l.cim === 'belso.md')", timeout=9000)
            megjott = True
        except Exception:  # noqa: BLE001
            megjott = False
        olvas = subprocess.run(cli + ["olvas"], cwd=REPO, capture_output=True, text=True, timeout=30).stdout
        tukor_szoveg = (mappa / "tablak" / "fo.md").read_text(encoding="utf-8")
        def benne(szoveg: str, elotag: str, ut: Path) -> bool:      # az út a megadott vagy a feloldott (/private/…) alakban
            return f"{elotag}{ut}" in szoveg or f"{elotag}{ut.resolve()}" in szoveg

        kep_fajl = mappa / "csatolmanyok" / "fo" / str(l_kep.get("azon"))
        elvart = [("fájl: belso.md — ", anyag / "al" / "belso.md"), ("fájl: jegyzet.md — ", anyag / "jegyzet.md"), ("", kep_fajl)]
        hianyzik = [f"{e}{u}" for e, u in elvart if not benne(olvas, e, u)] + ([] if "link [pinterest]" in olvas else ["link [pinterest]"])
        tukor_hiany = [f"{e}{u}" for e, u in elvart if not benne(tukor_szoveg, e, u)]
        self.lep("ügynök: `redstring csatol` a nyitott táblán megjelenik; a kivonat és a tükör útvonallal mutatja a fájlt, a képet és a pint",
                 ki.returncode == 0 and megjott and not hianyzik and not tukor_hiany,
                 f"rc={ki.returncode} {ki.stderr[:200]} · megjött: {megjott} · hiányzik a kivonatból: {hianyzik} · a tükörből: {tukor_hiany}\n{olvas[-900:]}")

        # 34. TŰ MÉRETE: helyi menüből „fő téma” → a lemezen is, újratöltés után is
        latoba(".t")
        elso_tu = doc()["tuk"][0]["id"]
        lap.locator(f'.t[data-id="{elso_tu}"] .t-cimke').click(button="right")
        lap.locator("#menu .menu-tetel", has_text="Méret: fő téma").click()
        lap.wait_for_selector(f'.t.fo[data-id="{elso_tu}"] .t-cimke')   # maga a .t nulla méretű horgony
        nagy = lap.locator(f'.t[data-id="{elso_tu}"] .t-cimke').bounding_box()["height"]
        mentve()
        lemez_meret = next(x for x in tarolo.olvas(mappa, "fo")[0]["tuk"] if x["id"] == elso_tu).get("meret")
        lap.reload(); lap.wait_for_selector("html.kesz")
        self.lep("tű mérete: „fő téma” a menüből — nagyobb felirat, a lemezen és újratöltés után is megvan",
                 lemez_meret == "fo" and nagy > 45 and lap.locator(f'.t.fo[data-id="{elso_tu}"]').count() == 1, f"lemez: {lemez_meret} · magasság: {nagy}")

        # 34a. RÁHÚZÁSRA NEM UGRIK A SZÖVEG: (1) semmilyen `opacity` / `transform` áttűnés nem indul (ezeket a motor külön
        #      rétegen animálja, és arra az időre a nagyított tábla szövege egy képponttal elugrik); (2) a gomb felirata nem mozdul
        lassito = lap.add_style_tag(content=":root { --dur-fast: 2s !important; }")
        latoba(".k")
        celok_js = """() => { const ki = {}; const W = innerWidth, H = innerHeight;
            for (const s of ['.k-cim', '.p-szoveg', '.p-potty', '.k-tu', '.t-fej', '.t-cimke', '.l', '.k-meret', '.gomb', '.ikon-gomb', '#tabla-cim']) {
              for (const el of document.querySelectorAll(s)) { const r = el.getBoundingClientRect();
                const x = r.left + r.width / 2, y = r.top + r.height / 2;
                if (r.width && x > 5 && y > 5 && x < W - 5 && y < H - 5) { ki[s] = [x, y]; break; } } }
            return ki; }"""
        fut_js = """() => document.getAnimations().map((a) => [a.transitionProperty || a.animationName || '?',
            (a.effect && a.effect.target && (a.effect.target.className.baseVal ?? a.effect.target.className)) || ''])
            .filter(([t]) => /opacity|transform|filter|all|\\?/.test(t)).map((p) => p.join(' @ '))"""
        szoveg_js = """() => [...document.querySelectorAll('.fej *')].filter((el) => [...el.childNodes].some((c) => c.nodeType === 3 && c.textContent.trim()))
            .map((el) => { const r = el.getBoundingClientRect(); return [el.textContent.trim().slice(0, 14), Math.round(r.left * 100) / 100, Math.round(r.top * 100) / 100]; })"""
        celok = lap.evaluate(celok_js)
        reteges, mozdult = [], []
        for s, (x, y) in celok.items():
            lap.mouse.move(1340, 850); lap.wait_for_timeout(60)
            elotte = lap.evaluate(szoveg_js)
            lap.mouse.move(x, y, steps=2); lap.wait_for_timeout(60)
            reteges += [f"{s}: {r}" for r in lap.evaluate(fut_js)]
            mozdult += [f"{s}: {a} → {b}" for a, b in zip(elotte, lap.evaluate(szoveg_js)) if a != b]
        lap.mouse.move(1340, 850)
        lap.evaluate("(el) => el.remove()", lassito)
        self.lep("ráhúzásra nem ugrik a szöveg: nincs réteges (opacity / transform) áttűnés, a gombok felirata a helyén marad",
                 len(celok) >= 8 and not reteges and not mozdult, f"célok: {sorted(celok)} · réteges: {reteges[:4]} · mozdult: {mozdult[:3]}")

        # 34b. táblaváltás sikertelen mentés után: NEM vált (a nem mentett munka nem veszhet el), és szól
        lap.route("**/api/tabla/fo", lambda r: r.fulfill(status=400, content_type="application/json", body='{"hiba": "próba-hiba"}')
                  if r.request.method == "PUT" else r.continue_())
        latoba(".t")
        lap.locator(f'.t[data-id="{elso_tu}"] .t-cimke').click(button="right")
        lap.locator("#menu .menu-tetel", has_text="Méret: jelző").click()
        lap.wait_for_selector(f'.t.jelzo[data-id="{elso_tu}"] .t-cimke')
        lap.locator("#tabla-cim").click()
        lap.wait_for_selector("#menu .menu-tetel")
        lap.locator("#menu .menu-tetel", has_text="Ingatlan ötletek").click()
        try:
            lap.wait_for_function("(() => { const e = document.querySelector('#ertesites'); return e && !e.hidden && e.textContent.includes('nem váltottam'); })()", timeout=6000)
            szolt = True
        except Exception:  # noqa: BLE001
            szolt = False
        maradt = "t=" not in lap.evaluate("location.search") and next(x for x in doc()["tuk"] if x["id"] == elso_tu).get("meret") == "jelzo"
        lap.unroute("**/api/tabla/fo")
        try:
            lap.wait_for_function("window.redstring.mentve()", timeout=20000)
            kiirva = next(x for x in tarolo.olvas(mappa, "fo")[0]["tuk"] if x["id"] == elso_tu).get("meret") == "jelzo"
        except Exception:  # noqa: BLE001
            kiirva = False
        self.lep("táblaváltás sikertelen mentés után: elmarad, szól, a módosítás megmarad és később kiíródik", szolt and maradt and kiirva,
                 f"értesítés: {szolt} · maradt a táblán a módosítással: {maradt} · a lemezre került: {kiirva}")
        self.konzol[:] = [k for k in self.konzol if "400" not in k]

        # 35. ALSÓ KAPCSOLATI PONT: a kártya aljáról is húzható madzag; üres helyre ejtve odakötött kártya lesz,
        #     a madzag a felső kártya aljától az alsó kártya tetejéig fut (nem megy át a kártyán)
        lap.locator("#tabla-cim").click()
        lap.wait_for_selector("#menu .menu-tetel")
        lap.locator("#menu .menu-tetel", has_text="Ingatlan ötletek").click()
        lap.wait_for_function("location.search.includes('t=ingatlan-otletek') && document.documentElement.classList.contains('kesz')"
                              " && window.redstring.allapot().kartyak.length > 0", timeout=9000)
        felso = doc()["kartyak"][0]["id"]
        latoba(f'.k[data-id="{felso}"]')
        also_ok = lap.locator(f'.k[data-id="{felso}"] .k-alja').count() == 1
        if also_ok:
            ax, ay = kozep(f'.k[data-id="{felso}"] .k-alja')
            huz((ax, ay), (ax + 30, ay + 230))
            lap.keyboard.type("Alulról kötve"); lap.keyboard.press("Escape")
            lap.wait_for_timeout(150)
        d = doc()
        uj = next((x for x in d["kartyak"] if x["cim"] == "Alulról kötve"), None)
        kotes = [m for m in d["madzagok"] if uj and m["a"] == {"kartya": felso} and m["b"] == {"kartya": uj["id"]}]
        veg = lap.evaluate(vegek_js, felso) if kotes else {}
        alulrol = bool(kotes) and abs(veg["a"][1] - veg["alja"]) < 1 and abs(veg["b"][1] - uj["y"]) < 1 and veg["alja"] < uj["y"]
        self.lep("alsó kapcsolati pont: a kártya aljáról húzott madzag odakötött kártyát ad, és alulról felülre fut", also_ok and alulrol,
                 f"alsó pont a kártyán: {also_ok} · kötés: {len(kotes)} · végek: {json.dumps(veg)}")
        # egymás MELLETTI kártyáknál a madzag marad a tűfejnél (felül): a másik vég nincs a kártya alatt
        fb = lap.locator(f'.k[data-id="{felso}"]').bounding_box()
        lap.mouse.dblclick(fb["x"] + fb["width"] + 320, fb["y"] + 4)   # nagyjából ugyanabba a magasságba
        lap.keyboard.type("Mellette"); lap.keyboard.press("Escape")
        mell = next((x for x in doc()["kartyak"] if x["cim"] == "Mellette"), None)
        if mell:
            huz(kozep(f'.k[data-id="{mell["id"]}"] .k-tu'), kozep(f'.k[data-id="{felso}"] .k-cim'))
            lap.wait_for_timeout(150)
        vm = lap.evaluate(vegek_js, mell["id"]) if mell and any(m["a"] == {"kartya": mell["id"]} for m in doc()["madzagok"]) else {}
        self.lep("egymás melletti kártyák: a madzag a tűfejnél (felül) marad", bool(vm) and abs(vm["a"][1] - vm["teteje"]) < 1, json.dumps(vm))

        # 35b. A MADZAG NEM TAKAR: a kártya fölött átfutó madzag alatt is a KÁRTYA kapja a kattintást
        v = lap.evaluate(vegek_js, felso)                       # a felső kártya → „Alulról kötve” madzag végei (világ)
        nz = lap.evaluate("window.redstring.nezet()")
        tb = lap.locator("#tabla").bounding_box()
        kozep_kep = (((v["a"][0] + v["b"][0]) / 2) * nz["z"] + nz["tx"] + tb["x"], ((v["a"][1] + v["b"][1]) / 2) * nz["z"] + nz["ty"] + tb["y"])
        lap.mouse.dblclick(170, 720)
        lap.keyboard.type("Útban"); lap.keyboard.press("Enter"); lap.keyboard.type("kattints ide"); lap.keyboard.press("Escape")
        utban = next(x for x in doc()["kartyak"] if x["cim"] == "Útban")
        sor_sel = f'.k[data-id="{utban["id"]}"] .p'
        sx, sy = kozep(sor_sel)
        fx, fy = kozep(f'.k[data-id="{utban["id"]}"] .k-fej')
        huz((fx, fy), (fx + kozep_kep[0] - sx, fy + kozep_kep[1] - sy))   # a kártya sora a madzag közepére kerül
        lap.mouse.move(1340, 850); lap.wait_for_timeout(120)
        takart = lap.evaluate("""(sel) => { const r = document.querySelector(sel).getBoundingClientRect(); const y = r.top + r.height / 2;
            for (let x = r.left + 24; x < r.right - 24; x += 2) { const t = document.elementFromPoint(x, y); if (t && t.closest('.m')) return [x, y]; }
            return null; }""", sor_sel)
        if takart:
            lap.mouse.move(*takart); lap.mouse.click(*takart); lap.wait_for_timeout(150)
        allas = lap.evaluate("""(sel) => { const a = document.activeElement; return { szerkeszt: !!a && a.isContentEditable && !!a.closest(sel),
            madzag_kijelolve: document.querySelectorAll('g.m.kij').length }; }""", sor_sel)
        lap.keyboard.press("Escape")
        self.lep("a madzag nem takar: a kártya fölött átfutó madzag alatt a kártya sora kapja a kattintást", bool(takart) and allas["szerkeszt"]
                 and allas["madzag_kijelolve"] == 0, f"madzag a sor fölött (előfeltétel): {bool(takart)} · {json.dumps(allas)}")

        # 35c. ALPONT MÁSIK KÁRTYÁRA: a pöttyénél fogva áthúzva a leszármazottjával együtt átköltözik, a beszúrás helyére
        lap.mouse.dblclick(900, 560)
        lap.keyboard.type("Forrás"); lap.keyboard.press("Enter"); lap.keyboard.type("egy"); lap.keyboard.press("Enter")
        lap.keyboard.type("kettő"); lap.keyboard.press("Enter"); lap.keyboard.press("Tab"); lap.keyboard.type("kettő-a"); lap.keyboard.press("Escape")
        lap.mouse.dblclick(1180, 700)
        lap.keyboard.type("Cél"); lap.keyboard.press("Enter"); lap.keyboard.type("régi"); lap.keyboard.press("Escape")
        d = doc()
        forras = next(x for x in d["kartyak"] if x["cim"] == "Forrás")
        celk = next(x for x in d["kartyak"] if x["cim"] == "Cél")
        ketto = next(p for p in forras["pontok"] if p["szoveg"] == "kettő")
        regi_b = lap.locator(f'.k[data-id="{celk["id"]}"] .p').first.bounding_box()
        huz(kozep(f'.p[data-id="{ketto["id"]}"] .p-potty'), (regi_b["x"] + regi_b["width"] / 2, regi_b["y"] + 3))   # a „régi” sor felső felére: elé kerül
        mentve()
        lemez = tarolo.olvas(mappa, "ingatlan-otletek")[0]
        sorok = lambda t, cim: [(p["szoveg"], p["szint"]) for p in next(x for x in t["kartyak"] if x["cim"] == cim)["pontok"]]  # noqa: E731
        self.lep("alpont áthúzva másik kártyára: a leszármazottjával együtt, a beszúrás helyére (a lemezen is)",
                 sorok(lemez, "Forrás") == [("egy", 0)] and sorok(lemez, "Cél") == [("kettő", 0), ("kettő-a", 1), ("régi", 0)],
                 f"Forrás: {sorok(lemez, 'Forrás')} · Cél: {sorok(lemez, 'Cél')}")

        # 35d. GYEREK-KÁRTYA VISSZA A SZÜLŐBE: a kihúzott alpont kártyája a helyi menüből visszahúzható
        egy = next(p for p in next(x for x in doc()["kartyak"] if x["cim"] == "Forrás")["pontok"] if p["szoveg"] == "egy")
        pb = lap.locator(f'.p[data-id="{egy["id"]}"] .p-potty').bounding_box()
        huz((pb["x"] + pb["width"] / 2, pb["y"] + pb["height"] / 2), (pb["x"] - 150, pb["y"] + 170))
        d = doc()
        gyerekek = [m["b"]["kartya"] for m in d["madzagok"] if m.get("fajta") == "ag" and m["a"] == {"kartya": forras["id"], "pont": egy["id"]}]
        if gyerekek:
            lap.keyboard.press("Escape")
            lap.locator(f'.k[data-id="{gyerekek[0]}"] .k-cim').click(button="right")
            lap.locator("#menu .menu-tetel", has_text="Visszahúzás a szülő kártyába").click()
            lap.wait_for_timeout(150)
        d = doc()
        self.lep("gyerek-kártya visszahúzva a szülőbe: a kártya és az ága megszűnt, az alpont megmaradt", bool(gyerekek)
                 and all(x["id"] != gyerekek[0] for x in d["kartyak"]) and not [m for m in d["madzagok"] if m.get("fajta") == "ag"]
                 and sorok(d, "Forrás") == [("egy", 0)], f"gyerek lett: {bool(gyerekek)} · ágak: {[m for m in d['madzagok'] if m.get('fajta') == 'ag']} · Forrás: {sorok(d, 'Forrás')}")
        mentve()

        # 36–42. Strings 3
        self._v3(lap, mappa, alap, cli, doc, mentve, kozep, huz)

        # 42. zárás: nincs konzolhiba
        kep("vege")
        self.lep("konzolhiba: 0", not self.konzol, "; ".join(self.konzol[:5]))


    # ── Strings 3 lépései (36–42) ─────────────────────────────────────────────────────────────────────────
    def _v3(self, lap, mappa: Path, alap: str, cli: list, doc, mentve, kozep, huz) -> None:
        import urllib.error
        import urllib.request

        le = lambda t: json.dumps({**t, "nezet": None}, sort_keys=True, ensure_ascii=False)  # noqa: E731
        k_cimek = lambda t: [x["cim"] for x in t["kartyak"]]  # noqa: E731

        def var(js: str, timeout: int = 9000) -> bool:
            try:
                lap.wait_for_function(js, timeout=timeout)
                return True
            except Exception:  # noqa: BLE001
                return False

        def ertesites_van(szoveg: str, timeout: int = 6000) -> bool:
            return var("(() => { const e = document.querySelector('#ertesites'); return !!e && !e.hidden && e.textContent.includes("
                       + json.dumps(szoveg) + "); })()", timeout)

        def kep(nev: str) -> None:
            if self.kepek:
                self.kepek.mkdir(parents=True, exist_ok=True)
                lap.screenshot(path=str(self.kepek / f"{self.motor}-{nev}.png"))

        def ertesites() -> str:
            return lap.locator("#ertesites").inner_text()

        def menu(szoveg: str) -> None:
            lap.locator("#menu .menu-tetel", has_text=szoveg).click()

        def uj_tabla_lemezre(nev: str, cim: str, kartyak=(), tuk=(), madzagok=()) -> None:
            t = tarolo.ures_tabla(cim)
            t["nezet"] = {"kx": 560, "ky": 330, "nagyitas": 1}      # a vászon közepe a világ (560, 330): a 0…1100 × -100…760 sáv látszik
            t["kartyak"], t["tuk"], t["madzagok"] = list(kartyak), list(tuk), list(madzagok)
            tarolo.ir(mappa, nev, tarolo.ervenyesit(t), None)

        def megnyit(nev: str, cim: str) -> None:
            mentve()
            lap.goto(f"{alap}/?t={nev}")
            lap.wait_for_selector("html.kesz")
            lap.wait_for_function(f"window.redstring.allapot().cim === {json.dumps(cim)}", timeout=9000)

        def latoba(sel: str) -> None:
            b = lap.locator(sel).first.bounding_box()
            lap.evaluate("([x, y]) => window.redstring.nezetTol(x, y)", [b["x"] - 480, b["y"] - 300])
            lap.wait_for_timeout(200)

        def csatol(ertek: str, kid: str) -> None:
            lap.locator(f'.k[data-id="{kid}"] .k-cim').click(button="right")
            menu("Link vagy mappa csatolása")
            lap.locator(".link-ker input").fill(ertek)
            lap.keyboard.press("Enter")

        def madzag_pont(mid: str) -> tuple[float, float]:
            """A madzag egy olyan képernyőpontja, ahol tényleg a madzag a legfelső elem (nem a jel, nem egy kártya)."""
            pont = lap.evaluate("""(id) => { const g = document.querySelector(`g.m[data-id="${id}"]`); const u = g && g.querySelector('.m-fogo');
                if (!u) return null; const L = u.getTotalLength(); const m = u.getScreenCTM();
                for (const f of [0.3, 0.25, 0.35, 0.7, 0.65, 0.4, 0.6, 0.2, 0.8]) { const q = u.getPointAtLength(L * f);
                  const x = m.a * q.x + m.c * q.y + m.e, y = m.b * q.x + m.d * q.y + m.f; const t = document.elementFromPoint(x, y);
                  if (t && t.closest('g.m') === g) return [x, y]; }
                return null; }""", mid)
            assert pont, f"nincs szabad pont a madzagon: {mid}"
            return pont[0], pont[1]

        def olvas(nev: str) -> str:
            return subprocess.run(cli + ["olvas", "--tabla", nev], cwd=REPO, capture_output=True, text=True, timeout=30).stdout

        # ── 36. KAPCSOLAT-FAJTA (zárópont 2) ───────────────────────────────────────────────────────────────────
        ja, jb, jm = "k-jelleg000a", "k-jelleg000b", "m-jelleg0001"
        uj_tabla_lemezre("v3-jelleg", "V3 jelleg", [kartya_obj(ja, 120, 150, "Első állítás"), kartya_obj(jb, 640, 150, "Második állítás")],
                         madzagok=[{"id": jm, "a": {"kartya": ja}, "b": {"kartya": jb}}])
        megnyit("v3-jelleg", "V3 jelleg")
        lap.wait_for_selector(f'g.m[data-id="{jm}"]')
        mad = lambda: next((m for m in doc()["madzagok"] if m["id"] == jm), {})  # noqa: E731
        lemez_mad = lambda: next((m for m in tarolo.olvas(mappa, "v3-jelleg")[0]["madzagok"] if m["id"] == jm), {})  # noqa: E731
        sor_vegei = lambda sz: [s for s in olvas("v3-jelleg").splitlines() if s.rstrip().endswith(sz)]  # noqa: E731

        lap.mouse.click(*madzag_pont(jm), button="right")
        menu("Jelleg: feltevés")
        mentve()
        self.lep("36a kapcsolat-fajta: „Jelleg: feltevés” → doc, lemez, DOM (j-felteves + ?-jel)",
                 mad().get("jelleg") == "felteves" and lemez_mad().get("jelleg") == "felteves"
                 and lap.locator(f'g.m.j-felteves[data-id="{jm}"]').count() == 1
                 and lap.locator(f'g.m[data-id="{jm}"] .m-jel text').text_content() == "?",
                 f"doc: {mad()} · lemez: {lemez_mad()} · DOM: {lap.locator('g.m.j-felteves').count()}")
        lap.reload(); lap.wait_for_selector("html.kesz")
        lap.wait_for_selector(f'g.m[data-id="{jm}"]')
        self.lep("36b kapcsolat-fajta: újratöltés után is feltevés (doc + DOM)", mad().get("jelleg") == "felteves"
                 and lap.locator(f'g.m.j-felteves[data-id="{jm}"]').count() == 1, f"doc: {mad()}")
        v = sor_vegei("[feltevés]")
        self.lep("36c `redstring olvas`: a madzag sorának végén [feltevés]", len(v) == 1 and "Első állítás" in v[0] and "Második állítás" in v[0], olvas("v3-jelleg"))
        lap.mouse.click(*madzag_pont(jm), button="right")
        menu("Jelleg: ellentmond")
        mentve()
        self.lep("36d kapcsolat-fajta: „Jelleg: ellentmond” → lemez, DOM (j-ellentmond, ≠-jel), a kivonatban [ellentmond]",
                 lemez_mad().get("jelleg") == "ellentmond" and lap.locator(f'g.m.j-ellentmond[data-id="{jm}"]').count() == 1
                 and lap.locator(f'g.m.j-felteves[data-id="{jm}"]').count() == 0
                 and lap.locator(f'g.m[data-id="{jm}"] .m-jel text').text_content() == "≠" and len(sor_vegei("[ellentmond]")) == 1 and not sor_vegei("[feltevés]"),
                 f"lemez: {lemez_mad()}")
        lap.mouse.click(*madzag_pont(jm), button="right")
        menu("Jelleg: kapcsolat")
        mentve()
        self.lep("36e kapcsolat-fajta: „Jelleg: kapcsolat” → a mező eltűnik (doc, lemez), nincs j- osztály, a kivonatban nincs jelölő",
                 "jelleg" not in mad() and "jelleg" not in lemez_mad() and lap.locator("g.m.j-felteves, g.m.j-ellentmond").count() == 0
                 and not sor_vegei("[feltevés]") and not sor_vegei("[ellentmond]") and mad().get("a") == {"kartya": ja},
                 f"doc: {mad()} · lemez: {lemez_mad()}")

        # ── 37. KERET (zárópont 3) ─────────────────────────────────────────────────────────────────────────────
        ka, kb, kc = "k-keret000a", "k-keret000b", "k-keret000c"
        uj_tabla_lemezre("v3-keret", "V3 keret", [kartya_obj(ka, 100, 140, "Alfa kártya"), kartya_obj(kb, 460, 140, "Béta kártya"),
                                                   kartya_obj(kc, 840, 400, "Gamma kártya")])
        megnyit("v3-keret", "V3 keret")
        lap.locator(f'.k[data-id="{ka}"] .k-fej').click(position={"x": 4, "y": 4})
        lap.locator(f'.k[data-id="{kb}"] .k-fej').click(position={"x": 4, "y": 4}, modifiers=["Shift"])
        lap.locator(f'.k[data-id="{kb}"] .k-cim').click(button="right")
        menu("Keret a kijelöltek köré (2)")
        lap.locator(".link-ker input").fill("Őszi csoport")
        lap.keyboard.press("Enter")
        lap.wait_for_selector(".cs")
        mentve()
        d = doc()
        lemez = tarolo.olvas(mappa, "v3-keret")[0]
        self.lep("37a keret: két kijelölt kártya köré, névvel — a doc-ban és a lemezen egy keret",
                 len(d.get("keretek", [])) == 1 and d["keretek"][0]["cim"] == "Őszi csoport" and len(lemez.get("keretek", [])) == 1
                 and lemez["keretek"][0]["cim"] == "Őszi csoport" and lap.locator(".cs .cs-fej").text_content() == "Őszi csoport",
                 json.dumps(d.get("keretek"), ensure_ascii=False))
        cid = d["keretek"][0]["id"]

        def helyek() -> dict:
            dd = doc()
            h = {x["id"]: (x["x"], x["y"]) for x in dd["kartyak"]}
            c = next(x for x in dd["keretek"] if x["id"] == cid)
            h["keret"] = (c["x"], c["y"])
            return h

        h0 = helyek()
        huz(kozep(f'.cs[data-id="{cid}"] .cs-fej'), (kozep(f'.cs[data-id="{cid}"] .cs-fej')[0] + 70, kozep(f'.cs[data-id="{cid}"] .cs-fej')[1] + 45))
        mentve()
        h1 = helyek()
        dl = {n: (round(h1[n][0] - h0[n][0], 1), round(h1[n][1] - h0[n][1], 1)) for n in h0}
        egyutt = all(abs(dl[n][0] - dl["keret"][0]) <= 1 and abs(dl[n][1] - dl["keret"][1]) <= 1 for n in (ka, kb))
        self.lep("37b keret: a fejlécénél húzva a keret ÉS a két tag-kártya ugyanannyit mozdul (világ-koordináta), a kívüli kártya nem",
                 egyutt and abs(dl["keret"][0]) >= 40 and abs(dl["keret"][1]) >= 25 and dl[kc] == (0.0, 0.0), f"elmozdulások: {dl}")
        lemez = tarolo.olvas(mappa, "v3-keret")[0]
        le_k = {x["id"]: (x["x"], x["y"]) for x in lemez["kartyak"]}
        self.lep("37c keret: a mozgatás a lemezen is megvan (keret + tagok), a kívüli kártya a helyén", le_k[ka] == h1[ka] and le_k[kb] == h1[kb] and le_k[kc] == h0[kc]
                 and (lemez["keretek"][0]["x"], lemez["keretek"][0]["y"]) == h1["keret"], f"lemez: {le_k} · keret: {lemez['keretek']}")
        c0 = next(x for x in doc()["keretek"] if x["id"] == cid)
        mf = kozep(f'.cs[data-id="{cid}"] .cs-meret')
        huz(mf, (mf[0] + 80, mf[1] + 60))
        mentve()
        c1 = next(x for x in doc()["keretek"] if x["id"] == cid)
        lc = tarolo.olvas(mappa, "v3-keret")[0]["keretek"][0]
        self.lep("37d keret: a méret-fogó húzására nő a szélesség (sz) és a magasság (m), a lemezen is",
                 c1["sz"] >= c0["sz"] + 60 and c1["m"] >= c0["m"] + 40 and (lc["sz"], lc["m"]) == (c1["sz"], c1["m"]), f"{c0} → {c1} · lemez: {lc}")
        kartyak_elott = sorted(x["id"] for x in doc()["kartyak"])
        lap.locator(f'.cs[data-id="{cid}"] .cs-fej').dblclick()
        lap.wait_for_timeout(400)
        nevbekero = lap.locator(".link-ker input").count() == 1
        if nevbekero:
            lap.locator(".link-ker input").fill("Átnevezett csoport")
            lap.keyboard.press("Enter")
        uj_kartya = sorted(x["id"] for x in doc()["kartyak"]) != kartyak_elott
        self.lep("37e keret: dupla kattintás a fejlécen → névbekérő, átnevezés (doc, DOM, lemez), és NEM jön létre új kártya",
                 nevbekero and not uj_kartya and doc()["keretek"][0]["cim"] == "Átnevezett csoport"
                 and lap.locator(f'.cs[data-id="{cid}"] .cs-fej').text_content() == "Átnevezett csoport",
                 f"névbekérő: {nevbekero} · új kártya jött létre: {uj_kartya} · keret: {json.dumps(doc()['keretek'], ensure_ascii=False)}")
        lap.keyboard.press("Escape")
        for _ in range(3):      # a hibás dupla kattintás mellékhatását (véletlen új kártya) visszavonjuk, hogy a további lépések tiszta terepen menjenek
            if sorted(x["id"] for x in doc()["kartyak"]) == kartyak_elott:
                break
            lap.mouse.click(1250, 760)
            lap.keyboard.press("Meta+z")
            lap.wait_for_timeout(200)
        if not nevbekero:
            lap.locator(f'.cs[data-id="{cid}"] .cs-fej').click(button="right")
            menu("Átnevezés")
            lap.locator(".link-ker input").fill("Átnevezett csoport")
            lap.keyboard.press("Enter")
        mentve()
        self.lep("37e2 keret: átnevezés a helyi menüből („Átnevezés…”) — doc, DOM, lemez",
                 doc()["keretek"][0]["cim"] == "Átnevezett csoport" and tarolo.olvas(mappa, "v3-keret")[0]["keretek"][0]["cim"] == "Átnevezett csoport"
                 and lap.locator(f'.cs[data-id="{cid}"] .cs-fej').text_content() == "Átnevezett csoport", json.dumps(doc()["keretek"], ensure_ascii=False))
        ki = olvas("v3-keret")
        reszek = ki.split("## Keretek", 1)[1] if "## Keretek" in ki else ""
        sor = next((s for s in reszek.splitlines() if "Átnevezett csoport" in s), "")
        self.lep("37f `redstring olvas`: `## Keretek` rész a keret nevével és a két tag-kártya címével (a harmadik nélkül)",
                 "Alfa kártya" in sor and "Béta kártya" in sor and "Gamma kártya" not in sor, ki)
        lap.locator(f'.cs[data-id="{cid}"] .cs-fej').click(button="right")
        menu("Keret törlése")
        mentve()
        lemez = tarolo.olvas(mappa, "v3-keret")[0]
        self.lep("37g keret törlése (helyi menü): a keret megszűnik (doc, lemez, DOM), a három kártya megmarad",
                 not doc().get("keretek") and not lemez.get("keretek") and lap.locator(".cs").count() == 0
                 and sorted(x["id"] for x in doc()["kartyak"]) == sorted([ka, kb, kc]) and sorted(x["id"] for x in lemez["kartyak"]) == sorted([ka, kb, kc]),
                 f"doc keretek: {doc().get('keretek')} · kártyák: {k_cimek(doc())}")

        # ── 38. ÚJ TÁBLA A KIJELÖLTEKBŐL (zárópont 3) ──────────────────────────────────────────────────────────
        xa, xb, xc = "k-ujtabla00a", "k-ujtabla00b", "k-ujtabla00c"
        uj_tabla_lemezre("v3-ujtabla", "V3 új tábla", [kartya_obj(xa, 100, 150, "Forrás kártya"), kartya_obj(xb, 520, 150, "Cél kártya"), kartya_obj(xc, 520, 420, "Kimaradó kártya")],
                         madzagok=[{"id": "m-ujtabla001", "a": {"kartya": xa}, "b": {"kartya": xb}, "cimke": "köztük"},
                                   {"id": "m-ujtabla002", "a": {"kartya": xb}, "b": {"kartya": xc}}])
        megnyit("v3-ujtabla", "V3 új tábla")
        mentve()
        eredeti = le(tarolo.olvas(mappa, "v3-ujtabla")[0])

        def kivag(nev: str) -> None:
            lap.locator(f'.k[data-id="{xa}"] .k-fej').click(position={"x": 4, "y": 4})
            lap.locator(f'.k[data-id="{xb}"] .k-fej').click(position={"x": 4, "y": 4}, modifiers=["Shift"])
            lap.locator(f'.k[data-id="{xb}"] .k-cim').click(button="right")
            menu("Új tábla a kijelöltekből")
            lap.locator(".link-ker input").fill(nev)
            lap.keyboard.press("Enter")

        kivag("Kivágott tábla")
        van_ertesites = ertesites_van("Elkészült az új tábla")
        uj_fajl = mappa / "tablak" / "kivagott-tabla.json"
        fajlok = sorted(p.name for p in (mappa / "tablak").glob("*.json"))
        uj_t = tarolo.olvas(mappa, "kivagott-tabla")[0] if uj_fajl.is_file() else {"kartyak": [], "madzagok": []}
        self.lep("38a új tábla a kijelöltekből: értesítés, a lemezen az új tábla-fájl a két kártyával ÉS a köztük lévő madzaggal (a harmadik nélkül)",
                 van_ertesites and uj_fajl.is_file() and sorted(x["id"] for x in uj_t["kartyak"]) == sorted([xa, xb])
                 and [(m["a"], m["b"], m.get("cimke")) for m in uj_t["madzagok"]] == [({"kartya": xa}, {"kartya": xb}, "köztük")] and uj_t.get("cim") == "Kivágott tábla",
                 f"értesítés: {van_ertesites} {ertesites()[:80]} · fájlok: {fajlok} · kártyák: {[x['id'] for x in uj_t['kartyak']]} · madzagok: {uj_t['madzagok']}")
        mentve()
        self.lep("38b új tábla a kijelöltekből: az eredeti tábla tartalma (lemez és felület) nem változott",
                 le(tarolo.olvas(mappa, "v3-ujtabla")[0]) == eredeti and len(doc()["kartyak"]) == 3 and len(doc()["madzagok"]) == 2, f"kártyák: {k_cimek(doc())}")
        kivag("Kivágott tábla")
        van_409 = ertesites_van("Már van „Kivágott tábla” nevű tábla")
        self.lep("38c ugyanazzal a névvel újra → „Már van … nevű tábla” értesítés (409), az új tábla érintetlen",
                 van_409 and sorted(x["id"] for x in tarolo.olvas(mappa, "kivagott-tabla")[0]["kartyak"]) == sorted([xa, xb]), f"értesítés: {ertesites()[:100]}")
        lap.keyboard.press("Escape")

        # ── 39. „KUTASD KI” (zárópont 4) ───────────────────────────────────────────────────────────────────────
        qa, qb, qc = "k-kutat0000a", "k-kutat0000b", "k-kutat0000c"
        pa1, pa2 = "p-kutat00001", "p-kutat00002"
        uj_tabla_lemezre("v3-kutat", "V3 kutat", [kartya_obj(qa, 60, 40, "Rádió-kampány", [(pa1, "őszi akció"), (pa2, "női hang")]),
                                                  kartya_obj(qb, 60, 440, "HIBÁS ötlet"), kartya_obj(qc, 60, 560, "HIBÁS gyors ötlet")])
        megnyit("v3-kutat", "V3 kutat")
        lista = lambda: json.loads(urllib.request.urlopen(f"{alap}/api/tabla/v3-kutat/kutatas", timeout=5).read().decode("utf-8"))  # noqa: E731
        lap.locator(f'.k[data-id="{qa}"] .k-cim').click(button="right")
        menu("Kártya: kutasd ki")
        folyik = var(f"document.querySelector('.k[data-id=\"{qa}\"]').getAttribute('data-kutatas') === 'fut'", 12000)
        kk = lap.evaluate("window.redstring.kutatasok()")
        self.lep("39a kutasd ki: a kártyán megjelenik a data-kutatas jelvény (fut), a kutatasok() egy elemű, a kutató megkapta a szerveren összeállított témát",
                 folyik and len(kk) == 1 and kk[0]["kartya"] == qa and kk[0]["pont"] is None and len(self.kutato.temak) == 1
                 and self.kutato.temak[0].startswith("Rádió-kampány") and "őszi akció" in self.kutato.temak[0] and "női hang" in self.kutato.temak[0],
                 f"kutatasok: {kk} · témák: {self.kutato.temak}")
        lap.locator(f'.k[data-id="{qa}"] .k-cim').click(button="right")
        menu("Kártya: kutasd ki")
        van_409 = ertesites_van("Erre már folyik kutatás")
        l = lista()
        self.lep("39b kutasd ki: ugyanarra újra kérve „Erre már folyik kutatás” (409), nem lett második kérés",
                 van_409 and len(lap.evaluate("window.redstring.kutatasok()")) == 1 and len(l["keresek"]) == 1 and l["plafon"]["ma"] == 1, f"értesítés: {ertesites()[:80]} · lista: {l}")
        self.kutato.elenged.set()
        try:
            lap.wait_for_selector(".k.javaslat", timeout=15000)
            jv = True
        except Exception:  # noqa: BLE001
            jv = False
        jel_eltunt = var("document.querySelectorAll('[data-kutatas]').length === 0", 9000)
        d = doc()
        javaslat = next((x for x in d["kartyak"] if x.get("javaslat")), {})
        mad_k = [m for m in d["madzagok"] if m.get("cimke") == "kutatás"]
        self.lep("39c kutasd ki: az Event elengedése után ≤ 15 mp-en belül megjelenik a javaslat-kártya („Kutatás: …”, link-csempe, „ÚJ”), a jelvény eltűnik",
                 jv and javaslat.get("cim") == "Kutatás: Rádió-kampány" and lap.locator(".k.javaslat .l").count() == 1 and len(javaslat.get("linkek", [])) == 1
                 and javaslat["linkek"][0]["tipus"] == "fajl" and javaslat["linkek"][0]["cim"] == "Teljes kutatás" and len(javaslat.get("pontok", [])) == 2
                 and lap.locator(".k.javaslat .l.l-fajl .l-cim").inner_text() == "Teljes kutatás"
                 and javaslat.get("uj") is True and lap.locator(".k.javaslat .k-ujjel").count() == 1 and jel_eltunt, f"javaslat: {javaslat.get('cim')} · linkek: {len(javaslat.get('linkek', []))} · jelvény eltűnt: {jel_eltunt}")
        self.lep("39d kutasd ki: „kutatás” címkéjű madzag a kérő kártyától a javaslat-kártyához",
                 len(mad_k) == 1 and mad_k[0]["a"] == {"kartya": qa} and mad_k[0]["b"] == {"kartya": javaslat.get("id")}, json.dumps(mad_k, ensure_ascii=False))
        kep("kutatas-javaslat")
        latoba(".k.javaslat")
        lap.locator(".k.javaslat .l.l-fajl .l-cim").click()                    # a „Teljes kutatás” csempe → a riport formázott előnézete
        riport_nyilt = var("!!document.querySelector('#elonezet .md h1')", 15000)
        h1 = lap.locator("#elonezet .md h1").inner_text() if riport_nyilt else ""
        forras_link = lap.locator("#elonezet .md a.md-link").evaluate_all("(a) => a.map((x) => x.getAttribute('href'))") if riport_nyilt else []
        self.lep("39d2 kutasd ki: a „Teljes kutatás” csempére kattintva az előnézetben a riport címsora és a forrás-link látszik",
                 riport_nyilt and h1 == "Kutatás: Rádió-kampány" and "https://pelda.example/cikk" in forras_link
                 and lap.locator("#elonezet .md h2").count() == 5, f"h1: {h1!r} · linkek: {forras_link}")
        lap.keyboard.press("Escape")
        var("document.querySelector('#elonezet').hidden || getComputedStyle(document.querySelector('#elonezet')).display === 'none'", 4000)
        latoba(".k.javaslat")
        lap.locator(".k.javaslat .jv-ok").click()
        mentve()
        lk = next((x for x in tarolo.olvas(mappa, "v3-kutat")[0]["kartyak"] if x["id"] == javaslat.get("id")), {})
        self.lep("39e kutasd ki: „Elfogadom” → a lemezen a kártyán nincs javaslat (és uj) mező, a DOM-ban nincs .k.javaslat",
                 bool(lk) and "javaslat" not in lk and "uj" not in lk and lap.locator(".k.javaslat").count() == 0, f"lemezen: {lk.get('cim')} · javaslat: {lk.get('javaslat')} · uj: {lk.get('uj')}")
        lap.mouse.click(1250, 760)
        latoba(f'.p[data-id="{pa1}"]')
        lap.locator(f'.p[data-id="{pa1}"] .p-szoveg').click(button="right")
        menu("Alpont: kutasd ki")
        try:
            lap.wait_for_selector(".k.javaslat", timeout=15000)
            jv2 = True
        except Exception:  # noqa: BLE001
            jv2 = False
        d = doc()
        j2 = next((x for x in d["kartyak"] if x.get("javaslat")), {})
        m2 = [m for m in d["madzagok"] if m.get("cimke") == "kutatás" and m["a"].get("pont") == pa1]
        self.lep("39f kutasd ki (alpont): javaslat-kártya, a madzag az ALPONTTÓL indul, a kutató az alpont szövegét kapta",
                 jv2 and len(m2) == 1 and m2[0]["a"] == {"kartya": qa, "pont": pa1} and m2[0]["b"] == {"kartya": j2.get("id")}
                 and len(self.kutato.temak) == 2 and "őszi akció" in self.kutato.temak[1], f"madzagok: {m2} · témák: {self.kutato.temak}")
        n_elott = len(doc()["kartyak"])
        latoba(".k.javaslat")
        lap.locator(".k.javaslat .jv-nem").click()
        eltunt = var(f"!window.redstring.allapot().kartyak.some(k => k.id === {json.dumps(j2.get('id'))})", 4000)
        lap.mouse.click(1250, 760)
        lap.keyboard.press("Meta+z")
        vissza = var(f"window.redstring.allapot().kartyak.some(k => k.id === {json.dumps(j2.get('id'))} && k.javaslat)", 4000)
        self.lep("39g kutasd ki: „Elvetem” → a kártya eltűnik; ⌘Z visszahozza (javaslatként)", eltunt and vissza and len(doc()["kartyak"]) == n_elott,
                 f"eltűnt: {eltunt} · visszajött: {vissza} · kártyaszám: {n_elott} → {len(doc()['kartyak'])}")
        mentve()
        # hibaág: a hamis kutató kivételt dob (előbb „fut” állapotot látunk, hogy az értesítés a felület szerint is átmenet legyen)
        kartya_db = len(doc()["kartyak"])
        lap.mouse.click(1250, 760)
        lap.locator(f'.k[data-id="{qb}"] .k-cim').click(button="right")
        menu("Kártya: kutasd ki")
        # pontosan EZT a kérést kell élőnek látni (a korábbi, már kész kérés elavult „fut” állapota a felületen még megmaradhat)
        fut_lathato = var(f"window.redstring.kutatasok().some(k => k.kartya === {json.dumps(qb)})", 6000)
        self.kutato.hiba_enged.set()
        van_hiba = ertesites_van("A kutatás nem sikerült", 15000)
        mentve()
        l = lista()
        hibas = [k for k in l["keresek"] if k["kartya"] == qb]
        self.lep("39h kutasd ki (hibaág): a kutató kivételt dob → „A kutatás nem sikerült” értesítés, a kérés `hiba` állapotú, a tábla kártyaszáma nem nő",
                 fut_lathato and van_hiba and len(hibas) == 1 and hibas[0]["allapot"] == "hiba" and bool(hibas[0]["hiba"]) and len(doc()["kartyak"]) == kartya_db
                 and len(tarolo.olvas(mappa, "v3-kutat")[0]["kartyak"]) == kartya_db, f"értesítés: {van_hiba} · kérés: {hibas} · kártyák: {kartya_db} → {len(doc()['kartyak'])}")
        # azonnal elbukó kérés: a hiba_enged már el van engedve, a kutató a kérés felvétele után azonnal kivételt dob — a felület a kérést
        # soha nem látja élőnek (a POST utáni első lekérdezés már `hiba`-t kap), az értesítés mégis kell
        lap.mouse.click(1250, 760)
        lap.evaluate("document.querySelector('#ertesites').hidden = true")
        lap.locator(f'.k[data-id="{qc}"] .k-cim').click(button="right")
        menu("Kártya: kutasd ki")
        van_gyors = ertesites_van("A kutatás nem sikerült", 15000)
        l = lista()
        gyors = [k for k in l["keresek"] if k["kartya"] == qc]
        self.lep("39h2 kutasd ki (azonnali hiba): a felület a kérést élőnek sosem látja, a „A kutatás nem sikerült” értesítés mégis megjelenik",
                 van_gyors and len(gyors) == 1 and gyors[0]["allapot"] == "hiba", f"értesítés: {van_gyors} · kérés: {gyors}")
        # napi plafon: a szerver 4-gyel indult (REDSTRING_KUTATAS_NAPI), eddig 4 kérés volt (A, alpont, hiba, azonnali hiba) → az ötödik 429
        lap.mouse.click(1250, 760)
        lap.locator(f'.k[data-id="{qb}"] .k-cim').click(button="right")
        menu("Kártya: kutasd ki")
        van_plafon = ertesites_van("Mára elfogyott a kutatási keret", 6000)
        try:
            req = urllib.request.Request(f"{alap}/api/tabla/v3-kutat/kutatas", data=json.dumps({"kartya": qb}).encode(), method="POST",
                                         headers={"Content-Type": "application/json", "Sec-Fetch-Site": "same-origin"})
            urllib.request.urlopen(req, timeout=5)
            kod, torzs = 201, {}
        except urllib.error.HTTPError as h:
            kod, torzs = h.code, json.loads(h.read().decode("utf-8") or "{}")
        l = lista()
        self.lep("39j kutasd ki (napi plafon): a plafon utáni kérésre „Mára elfogyott a kutatási keret” értesítés; a szerver 429-et ad plafon-adattal; nem lett 5. kérés",
                 van_plafon and kod == 429 and torzs.get("plafon", {}).get("napi") == 4 and len(l["keresek"]) == 4 and len([k for k in l["keresek"] if k["kartya"] == qb]) == 1
                 and not lap.evaluate("window.redstring.kutatasok()"), f"értesítés: {van_plafon} · kód: {kod} {torzs} · kérések: {len(l['keresek'])}")

        # ── 40. PINTEREST-TÁBLA (zárópont 6a) ──────────────────────────────────────────────────────────────────
        pk, pl = "k-pintab000a", "k-pintab000b"
        uj_tabla_lemezre("v3-pin", "V3 pin", [kartya_obj(pk, 100, 120, "Pinterest-tábla gyűjtés")])
        megnyit("v3-pin", "V3 pin")
        csatol(PIN_TABLA, pk)
        lap.wait_for_selector(f'.k[data-id="{pk}"] .l.l-pinterest-tabla')
        lk = next((x for x in doc()["kartyak"] if x["id"] == pk), {}).get("linkek", [{}])[0]
        self.lep("40a Pinterest-tábla: a csatolt link tipus „pinterest-tabla”, azon „felh/tábla”, címe a táblanév, képes csempe",
                 lk.get("tipus") == "pinterest-tabla" and lk.get("azon") == "probafelh/nyaralas-otletek" and lk.get("cim") == "Próba-tábla"
                 and lk.get("kep") == KEP_PIN and lap.locator(f'.k[data-id="{pk}"] .l.l-pinterest-tabla img.l-kep').count() == 1, json.dumps(lk, ensure_ascii=False))
        szabad_el = lap.locator(f'.k[data-id="{pk}"] .l.l-pinterest-tabla .l-cim')
        szabad_el.click()
        lap.wait_for_selector("#elonezet iframe")
        src = lap.locator("#elonezet iframe").get_attribute("src") or ""
        self.lep("40b Pinterest-tábla: kattintásra az előnézet iframe-je a …/ext/embed.html?grid=<felh>/<tábla>/ címet tölti",
                 src == "https://assets.pinterest.com/ext/embed.html?grid=probafelh/nyaralas-otletek/", src)
        lap.keyboard.press("Escape")
        # a „régi” link: tipus web, Pinterest-tábla URL (így néz ki a már mentett link) — a lemezre, a tárolón át
        mentve()
        t, ver = tarolo.olvas(mappa, "v3-pin")
        t["kartyak"].append(kartya_obj(pl, 560, 120, "Régi link", linkek=[{"id": "l-regiweb001", "url": "https://www.pinterest.com/probafelh/regi-tabla/", "tipus": "web", "cim": "pinterest.com"}]))
        tarolo.ir(mappa, "v3-pin", t, ver)
        lap.reload(); lap.wait_for_selector("html.kesz")
        lap.wait_for_selector(f'.k[data-id="{pl}"] .l.l-web')
        regi_elott = next(x for x in doc()["kartyak"] if x["id"] == pl)["linkek"][0]
        lap.locator(f'.k[data-id="{pl}"] .l.l-web .l-cim').click(button="right")
        menu("Link frissítése (cím, kép)")
        atalakult = var(f"window.redstring.allapot().kartyak.find(k => k.id === '{pl}').linkek[0].tipus === 'pinterest-tabla'", 8000)
        mentve()
        ujlk = next(x for x in doc()["kartyak"] if x["id"] == pl)["linkek"][0]
        lemez_lk = next(x for x in tarolo.olvas(mappa, "v3-pin")[0]["kartyak"] if x["id"] == pl)["linkek"][0]
        self.lep("40c Pinterest-tábla: „Link frissítése” a web-típusú tábla-linken → pinterest-tabla lesz, az id ugyanaz marad (felület és lemez)",
                 regi_elott["tipus"] == "web" and atalakult and ujlk["id"] == "l-regiweb001" and ujlk["azon"] == "probafelh/regi-tabla"
                 and lemez_lk["tipus"] == "pinterest-tabla" and lemez_lk["id"] == "l-regiweb001" and lemez_lk.get("kep") == KEP_PIN,
                 f"előtte: {regi_elott} · utána: {ujlk} · lemez: {lemez_lk}")

        # ── 41. ⌘A (zárópont 6c, a felület oldala) ─────────────────────────────────────────────────────────────
        ma, mb, mc = "k-mind0000a0", "k-mind0000b0", "k-mind0000c0"
        uj_tabla_lemezre("v3-mind", "V3 mind", [kartya_obj(ma, 100, 100, "Első", [("p-mind000001", "alpont szöveg")]), kartya_obj(mb, 480, 100, "Második"), kartya_obj(mc, 860, 100, "Harmadik")],
                         tuk=[{"id": "t-mind0000a0", "x": 200, "y": 450, "cimke": "TŰ egy"}, {"id": "t-mind0000b0", "x": 600, "y": 500, "cimke": "TŰ kettő"}])
        megnyit("v3-mind", "V3 mind")
        lap.mouse.click(1250, 760)
        elotte = lap.locator(".k.kij").count() + lap.locator(".t.kij").count()
        lap.keyboard.press("Meta+a")
        kij_k, kij_t = lap.locator(".k.kij").count(), lap.locator(".t.kij").count()
        self.lep("41a ⌘A: nem szerkesztve minden kártya (.k.kij) és tű (.t.kij) kijelölődik (az előtte nem volt kijelölve semmi)",
                 elotte == 0 and kij_k == len(doc()["kartyak"]) == 3 and kij_t == len(doc()["tuk"]) == 2, f"előtte: {elotte} · kijelölt kártya: {kij_k}/3 · tű: {kij_t}/2")
        lap.mouse.click(1250, 760)
        lap.mouse.dblclick(*kozep(f'.p[data-id="p-mind000001"] .p-szoveg'))
        lap.wait_for_function("document.activeElement && document.activeElement.isContentEditable")
        szerk_elotte = lap.locator(".k.kij").count() + lap.locator(".t.kij").count()
        hid = lap.evaluate("window.redstring.mindKijelol()")
        lap.keyboard.press("Meta+a")
        szerk_utana = lap.locator(".k.kij").count() + lap.locator(".t.kij").count()
        lap.keyboard.press("Escape")
        self.lep("41b ⌘A: szövegmező szerkesztése közben a mindKijelol() false-t ad, és a kijelölés nem terjed ki a tábla elemeire",
                 hid is False and szerk_utana == szerk_elotte and szerk_utana < 5, f"mindKijelol: {hid} · kijelölt elem {szerk_elotte} → {szerk_utana}")
        lap.mouse.click(1250, 760)
        igaz = lap.evaluate("window.redstring.mindKijelol()")
        self.lep("41c ⌘A: szerkesztés után a mindKijelol() ismét true, és mind az 5 elem kijelölt", igaz is True and lap.locator(".k.kij").count() + lap.locator(".t.kij").count() == 5,
                 f"mindKijelol: {igaz}")
        mentve()

        # ── 42. SZÍN (7. zárópont, a felület oldala) ───────────────────────────────────────────────────────────
        # A mag már ismeri a `szin` mezőt (az összefésülés óta); a lemez-lépések a REDSTRING_E2E_SZIN_MAG=1 (VAR_A_MAGRA, alapból be) alatt futnak.
        # A képesség hiányát / meglétét a próba az /api/egeszseg válaszában hamisítja (Playwright route): a „régi szerver” viselkedését
        # (44-es lépések) így a képesség hiánya szimulálja.
        VAR_A_MAGRA = os.environ.get("REDSTRING_E2E_SZIN_MAG", "1") == "1"   # a mag összefésülve: alapból BE (0 = csak a felület-oldal)
        kepesseg = {"szin": False}

        def egeszseg_route(route) -> None:
            valasz = route.fetch()
            try:
                adat = valasz.json()
            except Exception:  # noqa: BLE001
                adat = {}
            adat["kepessegek"] = ["szin"] if kepesseg["szin"] else []
            route.fulfill(response=valasz, body=json.dumps(adat), headers={**valasz.headers, "content-type": "application/json"})

        valodi = lap.evaluate("window.redstring.kepessegek ? window.redstring.kepessegek() : null")
        self.lep("42 szín: a VALÓDI szerver (hamisítás nélkül) jelzi a `szin` képességet, és a felület átvette",
                 isinstance(valodi, list) and "szin" in valodi, f"kepessegek: {valodi}")
        lap.route("**/api/egeszseg*", egeszseg_route)
        sa, sb, st, sm1, sm2 = "k-szin00000a", "k-szin00000b", "t-szin0000001", "m-szin000001", "m-szin000002"
        uj_tabla_lemezre("v3-szin", "V3 szin", [kartya_obj(sa, 120, 140, "Szín egy"), kartya_obj(sb, 700, 140, "Szín kettő")],
                         tuk=[{"id": st, "x": 420, "y": 470, "cimke": "TÉMA"}],
                         madzagok=[{"id": sm1, "a": {"tu": st}, "b": {"kartya": sa}}, {"id": sm2, "a": {"kartya": sa}, "b": {"kartya": sb}}])

        def szint_megnyit(kepes: bool) -> None:
            kepesseg["szin"] = kepes
            megnyit("v3-szin", "V3 szin")
            lap.wait_for_selector(f'g.m[data-id="{sm1}"]')
            # a híd-függvény hiánya itt NEM hiba (a felület nélküli változtatás előtti változatán is lefut): a lépések a hiányzó elemeket mérik
            var("(window.redstring.kepessegek ? window.redstring.kepessegek() : []).includes('szin') === " + ("true" if kepes else "false"), 3000)

        tu_d = lambda: next((t for t in doc()["tuk"] if t["id"] == st), {})  # noqa: E731
        m_d = lambda mid: next((m for m in doc()["madzagok"] if m["id"] == mid), {})  # noqa: E731
        tu_lemez = lambda: next((t for t in tarolo.olvas(mappa, "v3-szin")[0]["tuk"] if t["id"] == st), {})  # noqa: E731
        m_lemez = lambda mid: next((m for m in tarolo.olvas(mappa, "v3-szin")[0]["madzagok"] if m["id"] == mid), {})  # noqa: E731
        valtozo = lambda sel, nev: lap.evaluate("([s, n]) => getComputedStyle(document.querySelector(s)).getPropertyValue(n).trim().toLowerCase()", [sel, nev])  # noqa: E731
        vonal = lambda mid: lap.evaluate("(id) => getComputedStyle(document.querySelector(`g.m[data-id=\"${id}\"] .m-vonal`)).stroke", mid)  # noqa: E731
        szin_attr = lambda sel: lap.evaluate("(s) => { const e = document.querySelector(s); return e ? e.getAttribute('data-szin') : 'NINCS-ELEM'; }", sel)  # noqa: E731
        tu_fej = f'.t[data-id="{st}"] .t-fej'
        tu_cimke = f'.t[data-id="{st}"] .t-cimke'

        def mad_menu(mid: str) -> None:
            lap.mouse.click(*madzag_pont(mid), button="right")
            lap.wait_for_selector("#menu .menu-tetel")

        def tu_menu() -> None:
            lap.locator(tu_cimke).click(button="right")
            lap.wait_for_selector("#menu .menu-tetel")

        def minta(kulcs: str) -> None:
            lap.locator(f'#menu .menu-szin[data-szin="{kulcs}"]').click()

        # 42a: képesség NÉLKÜL nincs szín-sor, a letiltott sor megmondja, miért, és nem íródik szin
        szint_megnyit(False)
        tu_menu()
        tu_mintak, tu_tiltott = lap.locator("#menu .menu-szin").count(), lap.locator("#menu .menu-tetel:disabled", has_text="újraindítása").count()
        lap.keyboard.press("Escape")
        mad_menu(sm1)
        mad_mintak, mad_auto = lap.locator("#menu .menu-szin").count(), lap.locator("#menu .menu-tetel", has_text="Szín: automatikus").count()
        lap.keyboard.press("Escape")
        self.lep("42a szín: a szerver `szin` képessége nélkül a tű és a madzag menüjében nincs színminta (csak a letiltott „újraindítása után” sor), és a doc-ban nincs szin",
                 tu_mintak == 0 and mad_mintak == 0 and tu_tiltott == 1 and mad_auto == 0 and '"szin"' not in json.dumps(doc()),
                 f"tű: {tu_mintak} minta, {tu_tiltott} letiltott sor · madzag: {mad_mintak} minta, {mad_auto} automatikus sor")

        # 42b: képességgel a tű menüje 8 mintát ad, szöveges névvel, a jelenlegi (piros) jelölve
        szint_megnyit(True)
        tu_menu()
        mintak = lap.evaluate("() => Array.from(document.querySelectorAll('#menu .menu-szin')).map((b) => [b.dataset.szin, b.getAttribute('aria-label'), b.title, b.getAttribute('aria-checked')])")
        kijelolt = [m[0] for m in mintak if m[3] == "true"]
        self.lep("42b szín: a tű menüjében 8 színminta van a megadott kulcsokkal és szöveges névvel (aria-label + title), a jelölt a piros",
                 [m[0] for m in mintak] == ["piros", "narancs", "sarga", "zold", "turkiz", "kek", "lila", "szurke"]
                 and all(m[1] == f"Szín: {m[2]}" and m[2] for m in mintak) and [m[2] for m in mintak][2] == "sárga" and kijelolt == ["piros"],
                 f"{mintak}")
        kep("szin-tu-menu")

        # 42c: kék a menüből → doc, DOM, a tűre kötött madzag átveszi, a kártyák közötti madzag marad piros
        minta("kek")
        mentve()
        m1_szin = szin_attr(f'g.m[data-id="{sm1}"]')   # (3.9: f-stringben nincs backslash)
        self.lep("42c szín: a tű „kék” a menüből → doc (tű.szin = kek), a tű fején a kék token, a tűre kötött madzag örökli, a kártya–kártya madzag piros marad (nincs data-szin)",
                 tu_d().get("szin") == "kek" and szin_attr(f'.t[data-id="{st}"]') == "kek" and valtozo(tu_fej, "--madzag") == "#2f5fc0"
                 and szin_attr(f'g.m[data-id="{sm1}"]') == "kek" and vonal(sm1) == "rgb(47, 95, 192)" and "szin" not in m_d(sm1)
                 and szin_attr(f'g.m[data-id="{sm2}"]') is None and vonal(sm2) == "rgb(185, 17, 45)",
                 f"tű: {tu_d()} · m1: {m1_szin} {vonal(sm1)} · m2: {vonal(sm2)}")
        kep("szin-kek-tu")
        if VAR_A_MAGRA:
            self.lep("42d szín [VAR_A_MAGRA]: a tű színe a lemezen is megvan (szin = kek), az örökölő madzagon nincs szin", tu_lemez().get("szin") == "kek" and "szin" not in m_lemez(sm1), f"{tu_lemez()} · {m_lemez(sm1)}")

        # 42e: a madzag saját színe felülírja; a menüben az „automatikus” volt a jelölt
        mad_menu(sm1)
        auto_pipa = lap.locator("#menu .menu-tetel", has_text="Szín: automatikus").locator(".menu-ikon").inner_text()
        madzag_mintak = lap.locator("#menu .menu-szin").count()
        minta("zold")
        mentve()
        self.lep("42e szín: a madzag saját színe (zöld) felülírja a tű kékjét (doc.szin = zold, DOM zold), a tű kék marad; a madzag menüje: ✓ az „automatikus”-on, 8 minta",
                 auto_pipa == "✓" and madzag_mintak == 8 and m_d(sm1).get("szin") == "zold" and szin_attr(f'g.m[data-id="{sm1}"]') == "zold"
                 and vonal(sm1) == "rgb(31, 122, 62)" and tu_d().get("szin") == "kek" and szin_attr(f'.t[data-id="{st}"]') == "kek",
                 f"pipa: {auto_pipa!r} · {madzag_mintak} minta · m1: {m_d(sm1)} · tű: {tu_d()}")
        # 42f: „automatikus” visszaállít (a mező törlődik), a madzag újra a tű kékje
        mad_menu(sm1)
        lap.locator("#menu .menu-tetel", has_text="Szín: automatikus").click()
        mentve()
        self.lep("42f szín: „automatikus” → a madzag mezője törlődik, a madzag újra a tű színét (kék) veszi fel",
                 "szin" not in m_d(sm1) and szin_attr(f'g.m[data-id="{sm1}"]') == "kek" and vonal(sm1) == "rgb(47, 95, 192)", f"{m_d(sm1)}")
        # 42g: a madzagon a piros TÁROLT érték, és a tű kékjével szemben nyer
        mad_menu(sm1)
        minta("piros")
        mentve()
        self.lep("42g szín: a madzagon kimondott „piros” tárolódik (szin = piros), és felülírja a tű kékjét",
                 m_d(sm1).get("szin") == "piros" and szin_attr(f'g.m[data-id="{sm1}"]') == "piros" and vonal(sm1) == "rgb(185, 17, 45)", f"{m_d(sm1)}")
        mad_menu(sm1)
        lap.locator("#menu .menu-tetel", has_text="Szín: automatikus").click()
        mentve()

        # 42h: szín és jelleg független; a szín nélküli ellentmond marad sötét (mint ma), a színes a szín sötét árnyalata
        mad_menu(sm1)
        menu("Jelleg: ellentmond")
        mad_menu(sm2)
        menu("Jelleg: ellentmond")
        mentve()
        self.lep("42h szín + jelleg: az örökölten kék ellentmond a kék SÖTÉT árnyalata (≠ jellel), a szín nélküli ellentmond változatlanul a sötét tinta (rgb 43,40,35)",
                 vonal(sm1) == "rgb(29, 63, 134)" and lap.locator(f'g.m.j-ellentmond[data-id="{sm1}"] .m-jel text').text_content() == "≠"
                 and vonal(sm2) == "rgb(43, 40, 35)" and m_d(sm1).get("jelleg") == "ellentmond" and "szin" not in m_d(sm1),
                 f"m1: {vonal(sm1)} · m2: {vonal(sm2)}")
        mad_menu(sm1)
        menu("Jelleg: feltevés")
        mentve()
        self.lep("42i szín + feltevés: a szaggatott vonal a tű kékjével, a ? jel is kék",
                 vonal(sm1) == "rgb(47, 95, 192)" and lap.locator(f'g.m.j-felteves[data-id="{sm1}"] .m-vonal').evaluate("e => getComputedStyle(e).strokeDasharray") not in ("none", "")
                 and lap.locator(f'g.m[data-id="{sm1}"] .m-jel text').evaluate("e => getComputedStyle(e).fill") == "rgb(47, 95, 192)",
                 f"{vonal(sm1)}")
        mad_menu(sm1)
        menu("Jelleg: kapcsolat")
        mad_menu(sm2)
        menu("Jelleg: kapcsolat")
        mentve()

        # 42j: a tű piros → a mező törlődik (nem tárolódik); ⌘Z / ⇧⌘Z
        tu_menu()
        minta("piros")
        mentve()
        piros_utan = ("szin" not in tu_d(), szin_attr(f'.t[data-id="{st}"]'), szin_attr(f'g.m[data-id="{sm1}"]'))
        lap.mouse.click(1250, 760)
        lap.keyboard.press("Meta+z")
        mentve()
        vissza = (tu_d().get("szin"), szin_attr(f'.t[data-id="{st}"]'), szin_attr(f'g.m[data-id="{sm1}"]'))
        lap.keyboard.press("Meta+Shift+z")
        mentve()
        ujra_ = (tu_d().get("szin", "nincs"), szin_attr(f'.t[data-id="{st}"]'))
        lap.keyboard.press("Meta+z")
        mentve()
        self.lep("42j szín: a tű „piros” = a mező törlése (nincs szin, nincs data-szin, a madzag is piros); ⌘Z visszahozza a kéket, ⇧⌘Z újra pirosra, ⌘Z megint kékre",
                 piros_utan == (True, None, None) and vissza == ("kek", "kek", "kek") and ujra_ == ("nincs", None) and tu_d().get("szin") == "kek",
                 f"piros után: {piros_utan} · ⌘Z: {vissza} · ⇧⌘Z: {ujra_} · végül: {tu_d()}")

        # 42k: billentyűzettel (nyilak a menüben, Enter), a minta neve szerint
        tu_menu()
        for _ in range(12):
            if lap.evaluate("() => document.activeElement && document.activeElement.classList.contains('menu-szin')"):
                break
            lap.keyboard.press("ArrowDown")
        elso_minta = lap.evaluate("() => document.activeElement.getAttribute('aria-label')")
        lap.keyboard.press("ArrowRight")
        kovetkezo = lap.evaluate("() => document.activeElement.getAttribute('aria-label')")
        lap.keyboard.press("Enter")
        mentve()
        self.lep("42k szín: billentyűzettel — a menü nyilakkal bejárható, a színsor a kijelölt (kék) mintán áll meg, a →-ra a következő (lila), az Enter beállítja; a tű nem lett átnevezés-módban",
                 elso_minta == "Szín: kék" and kovetkezo == "Szín: lila" and tu_d().get("szin") == "lila" and lap.locator(f'{tu_cimke}[contenteditable="true"]').count() == 0,
                 f"{elso_minta!r} → {kovetkezo!r} · tű: {tu_d()}")
        # 42l: rögzített tű + kijelölés + keresés-kiemelés + fókusz mód színes elemen (gépi: a jelek megvannak; az olvashatóságot a szem dönti)
        tu_menu()
        lap.locator("#menu .menu-tetel", has_text="Rögzítés a helyén").click()   # a jobb kattintás a tűt ki is jelölte
        rogz = lap.evaluate("(s) => getComputedStyle(document.querySelector(s)).boxShadow", tu_cimke)
        kijel = lap.evaluate("(s) => getComputedStyle(document.querySelector(s)).boxShadow", tu_fej)
        kep("szin-rogzitett-kijelolt")
        self.lep("42l szín: a rögzített, kijelölt lila tű csíkja a lila (rgb 138,47,143), a kijelölés gyűrűje a tinta — a szín nem viszi el a jelöléseket",
                 "rgb(138, 47, 143)" in rogz and "rgb(43, 40, 35)" in kijel and lap.locator(f'.t.rogzitett.kij[data-id="{st}"]').count() == 1, f"csík: {rogz[:120]} · fej: {kijel[:120]}")
        tu_menu()
        lap.locator("#menu .menu-tetel", has_text="Rögzítés feloldása").click()
        mentve()

        # 42m–o: újratöltés után (a lemezről)
        if VAR_A_MAGRA:
            lap.reload(); lap.wait_for_selector("html.kesz")
            lap.wait_for_function("window.redstring.kepessegek().includes('szin')")
            lap.wait_for_selector(f'.t[data-id="{st}"]', state="attached")
            self.lep("42n szín [VAR_A_MAGRA]: újratöltés után a tű színe (lila) megvan: lemez + doc + DOM", tu_lemez().get("szin") == "lila" and tu_d().get("szin") == "lila" and szin_attr(f'.t[data-id="{st}"]') == "lila",
                     f"lemez: {tu_lemez()} · doc: {tu_d()}")
            mad_menu(sm1)
            minta("narancs")
            mentve()
            lap.reload(); lap.wait_for_selector("html.kesz")
            lap.wait_for_selector(f'g.m[data-id="{sm1}"]')
            self.lep("42o szín [VAR_A_MAGRA]: a madzag saját színe (narancs) a lemezen és újratöltés után is megvan", m_lemez(sm1).get("szin") == "narancs" and m_d(sm1).get("szin") == "narancs"
                     and szin_attr(f'g.m[data-id="{sm1}"]') == "narancs", f"lemez: {m_lemez(sm1)} · doc: {m_d(sm1)}")

        # 42p: mind a 8 szín: a tű fejének és a tűre kötött madzagnak a SZÁMÍTOTT színe a tokennel egyezik
        # (a sárga / türkiz / szürke szabálya eddig teszteletlen volt: egy törölt szabály vagy átírt token itt buktatja a próbát)
        def hex_rgb(hexa: str) -> str:
            hexa = hexa.lstrip("#")
            return f"rgb({int(hexa[0:2], 16)}, {int(hexa[2:4], 16)}, {int(hexa[4:6], 16)})"

        mad_menu(sm1)
        lap.locator("#menu .menu-tetel", has_text="Szín: automatikus").click()   # a madzag a tű színét örökli
        mentve()
        elterek = []
        for kulcs in ["piros", "narancs", "sarga", "zold", "turkiz", "kek", "lila", "szurke"]:
            tu_menu()
            minta(kulcs)
            mentve()
            token, sotet = valtozo("html", f"--szin-{kulcs}"), valtozo("html", f"--szin-{kulcs}-sotet")
            kapott = (valtozo(tu_fej, "--madzag"), valtozo(tu_fej, "--madzag-sotet"), vonal(sm1))
            if kapott != (token, sotet, hex_rgb(token)) or not token.startswith("#"):
                elterek.append(f"{kulcs}: token {token}/{sotet} ↔ számított {kapott}")
        self.lep("42p szín: mind a 8 színre a tű fejének --madzag / --madzag-sotet értéke és a tűre kötött madzag vonalszíne a tokennel egyezik (nincs elmaradt vagy átírt szabály)",
                 not elterek, " · ".join(elterek))
        lap.unroute("**/api/egeszseg*")

        # ── 43. NYITOTT MENÜ + ⌘-BILLENTYŰ ────────────────────────────────────────────
        # A döntés: a ⌘ / Ctrl-os kombináció (⌘Z, ⌘A, nagyítás) bezárja a menüt és eljut a táblához, mint menü nélkül;
        # a sima billentyű (Delete, Enter, N, T…) a menüé marad (nem töröl, nem nevez át).
        ta, tb, tt = "k-menu00000a", "k-menu00000b", "t-menu0000001"
        uj_tabla_lemezre("v3-menu", "V3 menü", [kartya_obj(ta, 120, 140, "Menü egy"), kartya_obj(tb, 700, 140, "Menü kettő")],
                         tuk=[{"id": tt, "x": 420, "y": 470, "cimke": "MENÜ-TÉMA"}])
        megnyit("v3-menu", "V3 menü")
        lap.wait_for_selector(f'.t[data-id="{tt}"]', state="attached")
        var("window.redstring.kepessegek().includes('szin')", 4000)
        mt_d = lambda: next((t for t in doc()["tuk"] if t["id"] == tt), {})  # noqa: E731
        menu_nyitva = lambda: lap.evaluate("() => !document.querySelector('#menu').hidden")  # noqa: E731

        def mt_menu() -> None:
            if menu_nyitva():
                lap.keyboard.press("Escape")     # egy előző lépés nyitva hagyott menüje ne akassza meg a következőt
            lap.locator(f'.t[data-id="{tt}"] .t-cimke').click(button="right")
            lap.wait_for_selector("#menu .menu-tetel")

        mt_menu()
        minta("kek")
        mentve()
        mt_menu()
        lap.keyboard.press("Meta+z")
        self.lep("43a menü + ⌘Z: a menü bezárul, és a visszavonás megtörténik (a tű színe visszaáll)", not menu_nyitva() and "szin" not in mt_d(), f"menü nyitva: {menu_nyitva()} · tű: {mt_d()}")
        mt_menu()
        lap.keyboard.press("Meta+a")
        kij = lap.locator(".k.kij").count() + lap.locator(".t.kij").count()
        self.lep("43b menü + ⌘A: a menü bezárul, és mindhárom elem (2 kártya + tű) kijelölt", not menu_nyitva() and kij == 3, f"menü nyitva: {menu_nyitva()} · kijelölt: {kij}")
        lap.keyboard.press("Escape")
        z0 = lap.evaluate("window.redstring.nezet().z")
        mt_menu()
        lap.keyboard.press("Meta+=")
        nagyobb = var(f"window.redstring.nezet().z > {z0}", 3000)
        self.lep("43c menü + ⌘+: a menü bezárul, és a nagyítás megtörténik", not menu_nyitva() and nagyobb, f"menü nyitva: {menu_nyitva()} · z: {z0} → {lap.evaluate('window.redstring.nezet().z')}")
        mt_menu()
        lap.keyboard.press("Delete")
        self.lep("43d menü + Delete (sima billentyű): a menü nyitva marad, és a tű nem törlődik (a menü védi a kijelölt elemet)", menu_nyitva() and bool(mt_d()), f"menü nyitva: {menu_nyitva()} · tű: {mt_d()}")
        lap.keyboard.press("Escape")

        # ── 44. CSAK OLVASHATÓ: a régi szerver némán eldobná a színeket ───────────────
        # A „régi szervert” itt a képesség hiánya adja (a valódi, új mag a színt megtartaná): a lépések azt mérik, hogy a felület
        # képesség nélkül SEMMIT nem ír ki (nincs PUT), a lemezen a fájl bájtra változatlan, a jelzés tartós és igaz.
        mentve()
        lap.wait_for_timeout(400)         # a 43. lépés utolsó (késleltetett) mentése ne számítson bele
        irasok: list[str] = []
        figyel_iras = lambda r: irasok.append(f"{r.method} {r.url}") if r.method not in ("GET", "HEAD") and "/api/" in r.url else None  # noqa: E731
        lap.on("request", figyel_iras)
        rt, rk, rm = "t-regi0000001", "k-regi00000a", "m-regi0000001"
        regi_fajl = mappa / "tablak" / "v3-regi.json"
        uj_tabla_lemezre("v3-regi", "V3 régi", [kartya_obj(rk, 120, 140, "Régi egy")],
                         tuk=[{"id": rt, "x": 420, "y": 470, "cimke": "RÉGI-TÉMA", "szin": "kek"}],
                         madzagok=[{"id": rm, "a": {"tu": rt}, "b": {"kartya": rk}, "szin": "zold"}])
        elotte = regi_fajl.read_bytes()
        lemez_szin = lambda: (json.loads(regi_fajl.read_text(encoding="utf-8"))["tuk"][0].get("szin"), json.loads(regi_fajl.read_text(encoding="utf-8"))["madzagok"][0].get("szin"))  # noqa: E731

        def szerkeszt_regi(szoveg: str, y: int = 700) -> None:
            lap.mouse.dblclick(1250, y)
            lap.keyboard.type(szoveg)
            lap.keyboard.press("Escape")

        kepesseg["szin"] = False
        lap.route("**/api/egeszseg*", egeszseg_route)
        megnyit("v3-regi", "V3 régi")
        var("window.redstring.csakOlvashato && window.redstring.csakOlvashato() === true", 6000)
        jelzes = lap.evaluate("() => { const e = document.querySelector('#csak-olvashato'); return e && !e.hidden ? e.textContent : null; }")
        jelzo_s = lap.evaluate("document.querySelector('#allapot').dataset.s")
        self.lep("44a csak olvasható: képesség nélküli szerverrel tartós jelzés áll a felületen (csak olvasható + ⌘Q, a Terminal-út), az állapotjelző nem „mentve”",
                 bool(jelzes) and "csak olvasható" in jelzes and "⌘Q" in jelzes and "Terminal" in jelzes and jelzo_s == "olvas",
                 f"jelzés: {jelzes!r} · állapot: {jelzo_s}")
        kep("szin-csak-olvashato")
        szerkeszt_regi("Szerkesztés régi szerveren")
        lap.wait_for_timeout(1800)        # a késleltetett (700 ms) mentés ideje bőven letelt
        kenyszer = lap.evaluate("window.redstring.azonnalMent()")
        lap.evaluate("window.dispatchEvent(new Event('pagehide'))")
        lap.evaluate("() => { Object.defineProperty(document, 'hidden', { value: true, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); delete document.hidden; }")
        lap.locator("#g-export").click()
        export_uzenet = ertesites_van("csak olvasható")
        lap.wait_for_timeout(300)
        self.lep("44b csak olvasható: szerkesztés után SEM automatikus mentés, sem azonnalMent / pagehide / visibilitychange / export nem küld írást; a tábla fájlja bájtra változatlan (a lemezen kék tű + zöld madzag)",
                 irasok == [] and regi_fajl.read_bytes() == elotte and lemez_szin() == ("kek", "zold") and kenyszer is False and export_uzenet,
                 f"írások: {irasok} · azonnalMent: {kenyszer} · fájl azonos: {regi_fajl.read_bytes() == elotte} · lemez: {lemez_szin()} · export-üzenet: {export_uzenet}")
        self.lep("44c csak olvasható: a szerkesztés a felületen megtörtént (nem tiltjuk), de a jelző nem hazudik „mentve”-t, és a mentve() hamis",
                 len(doc()["kartyak"]) == 2 and lap.evaluate("document.querySelector('#allapot').dataset.s") == "olvas" and lap.evaluate("window.redstring.mentve()") is False,
                 f"kártyák: {len(doc()['kartyak'])} · mentve: {lap.evaluate('window.redstring.mentve()')}")
        for _ in range(8):
            if lap.evaluate("window.redstring.mentve()"):
                break
            lap.evaluate("window.redstring.visszavon()")
        tiszta = lap.evaluate("window.redstring.azonnalMent()")
        self.lep("44d csak olvasható: ha nincs nem mentett változás (visszavonás után), a kilépés-kérés (azonnalMent) igazat ad — az app ⌘Q-ja nem akad meg", tiszta is True and irasok == [], f"azonnalMent: {tiszta} · írások: {irasok}")

        # 44e: képességgel a mentés megy, a jelzés eltűnik, a lemezen a szín megmarad
        kepesseg["szin"] = True
        megnyit("v3-regi", "V3 régi")
        var("window.redstring.kepessegek().includes('szin')", 4000)
        szerkeszt_regi("Szerkesztés új szerveren")
        mentve()
        sav_rejtett = lap.evaluate("(() => { const e = document.querySelector('#csak-olvashato'); return !e || e.hidden; })()")
        self.lep("44e képességgel: a mentés megy (PUT), a „csak olvasható” jelzés nincs, a lemezen a szín megmarad, és az új kártya is mentve",
                 any(i.startswith("PUT ") for i in irasok) and sav_rejtett and lemez_szin() == ("kek", "zold")
                 and len(json.loads(regi_fajl.read_text(encoding="utf-8"))["kartyak"]) == 2,
                 f"írások: {irasok} · sáv rejtett: {sav_rejtett} · lemez: {lemez_szin()}")
        lap.unroute("**/api/egeszseg*")

        # 44f: a válasz megérkezéséig sincs ablak: a lassú /api/egeszseg alatt a szerkesztés NEM megy ki, a válasz után igen
        irasok.clear()
        zart: list = []
        lap.route("**/api/egeszseg*", lambda route: zart.append(route))
        lap.goto(f"{alap}/?t=v3-regi")
        lap.wait_for_selector("html.kesz")
        for _ in range(40):
            if zart:
                break
            lap.wait_for_timeout(100)
        szerkeszt_regi("Szerkesztés a válasz előtt", 580)
        lap.wait_for_timeout(1800)
        elozetes = list(irasok)
        allapot_mid = lap.evaluate("document.querySelector('#allapot').dataset.s")
        kepesseg["szin"] = True
        if zart:
            egeszseg_route(zart[0])
        mentve()
        self.lep("44f a válasz előtt nincs ablak: a lassú /api/egeszseg alatt a szerkesztés nem megy ki és a jelző nem „mentve”; a (képességes) válasz után a mentés elmegy",
                 bool(zart) and elozetes == [] and allapot_mid != "mentve" and any(i.startswith("PUT ") for i in irasok) and "Szerkesztés a válasz előtt" in regi_fajl.read_text(encoding="utf-8"),
                 f"elfogott kérés: {len(zart)} · válasz előtti írások: {elozetes} · jelző: {allapot_mid} · válasz utáni írások: {irasok}")
        lap.unroute("**/api/egeszseg*")

        # 44g: ha az /api/egeszseg kérés HIBÁZIK (nincs válasz), az nem tesz örökre csak olvashatóvá: újrapróbálja, a mentés addig vár, majd elmegy
        irasok.clear()
        proba_db = {"n": 0}

        def hibas_egeszseg(route) -> None:
            proba_db["n"] += 1
            if proba_db["n"] <= 2:
                route.abort()
            else:
                egeszseg_route(route)

        lap.route("**/api/egeszseg*", hibas_egeszseg)
        lap.goto(f"{alap}/?t=v3-regi")
        lap.wait_for_selector("html.kesz")
        szerkeszt_regi("Szerkesztés hibás válasz alatt", 460)
        lap.wait_for_timeout(1500)
        elozetes = list(irasok)
        allapot_mid = lap.evaluate("document.querySelector('#allapot').dataset.s")
        csak_olv_mid = lap.evaluate("window.redstring.csakOlvashato ? window.redstring.csakOlvashato() : null")
        mentve()
        self.lep("44g hibázó /api/egeszseg: nem lesz örökre csak olvasható (újrapróbálja), a képesség előtt nincs írás és a jelző nem „mentve”, a válasz után a mentés elmegy",
                 elozetes == [] and allapot_mid != "mentve" and csak_olv_mid is False and proba_db["n"] >= 3 and any(i.startswith("PUT ") for i in irasok)
                 and "Szerkesztés hibás válasz alatt" in regi_fajl.read_text(encoding="utf-8"),
                 f"próbák: {proba_db['n']} · előtte írások: {elozetes} · jelző: {allapot_mid} · csak olvasható: {csak_olv_mid} · utána: {irasok}")
        lap.unroute("**/api/egeszseg*")
        lap.remove_listener("request", figyel_iras)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--motor", default="mind", choices=["chromium", "webkit", "mind"])
    ap.add_argument("--kepek", type=Path, default=None, help="képernyőképek mappája (elhagyható)")
    ap.add_argument("--csak-v3", action="store_true", help="csak a Strings 3 lépései (36–42), gyors mutációs ellenőrzéshez")
    a = ap.parse_args()
    motorok = ["chromium", "webkit"] if a.motor == "mind" else [a.motor]
    hibas = 0
    kezd = time.time()
    for motor in motorok:
        print(f"== {motor} ==", flush=True)
        p = Proba(motor, a.kepek, a.csak_v3)
        try:
            p.fut()
        except Exception as e:  # noqa: BLE001
            print(f"  A PRÓBA MEGSZAKADT: {type(e).__name__}: {str(e)[:600]}", flush=True)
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
