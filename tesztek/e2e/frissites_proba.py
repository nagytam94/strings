#!/usr/bin/env python3
"""Frissítés a Beállításokban: a VALÓDI szerver + a felület fej nélküli Chromiumban (nincs ablak, nincs .app).

Ideiglenes adat- és app-állapot-mappán fut; a „kiadás-szerver” egy helyi http.server (127.0.0.1, véletlen port) — a GitHubot nem hívja.
A Swift-hidat egy hamis `window.webkit.messageHandlers.redstring` helyettesíti, amely csak rögzíti az üzenetet (a valódi csere nem fut).
Mért pontok: induláskor egyszeri GET + háttérkeresés → pötty a fogaskeréken (aria-label) · Névjegy: állapot, jegyzet-link, parancs + Másolás
híd nélkül · az auto kikapcsolása → újratöltéskor 0 hálózati kérés · híddal: „Frissítés és újraindítás” → letöltés (sha ok), a híd tette
{tett: "frissites", verzio} · a napló-eredmény egyszer látszik, nyugtázható · megszakadás-jelzés (`frissitesMegszakadt`) → a gomb újra él + „A frissítés elmaradt” sor · futó Kutasd ki → tiltott gomb + 409 · belső buildben semmi nem jelenik meg · nincs konzolhiba.

    python3 tesztek/e2e/frissites_proba.py [--kepek <mappa>]

Kilépőkód: 0 = minden lépés rendben; 1 = van hiba; 2 = a próba nem tudott lefutni.
"""
from __future__ import annotations

import argparse
import hashlib
import http.server
import fcntl
import json
import os
import signal
import sys
import tempfile
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from redstring import szerver  # noqa: E402
from redstring.frissites import Frissito  # noqa: E402

KIADAS = "0.4.4.0"
ZIP = b"proba-zip-" * 1000


class Kiadas:
    """Helyi kiadás-szerver: SHA256SUMS + zip; a kéréseket számolja."""

    def __init__(self):
        self.szamlalo = 0
        self.zipnev = f"Strings-{KIADAS}-macos.zip"
        sums = f"{hashlib.sha256(ZIP).hexdigest()}  {self.zipnev}\n{'1' * 64}  bootstrap.sh\n".encode()
        ref = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                ref.szamlalo += 1
                adat = sums if self.path == "/SHA256SUMS" else ZIP if self.path == "/" + ref.zipnev else None
                if adat is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(adat)))
                self.end_headers()
                self.wfile.write(adat)

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.szal = threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.szal.start()

    def le(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.szal.join(5)


HAMIS_HID = """
window.__uzenetek = [];
window.webkit = { messageHandlers: { redstring: { postMessage: (u) => { window.__uzenetek.push(u); return Promise.resolve(true); } } } };
"""


class Proba:
    def __init__(self, kepek: Path | None):
        self.kepek = kepek
        self.lepesek: list[tuple[str, bool]] = []
        self.konzol: list[str] = []

    def lep(self, nev: str, ok, reszlet: str = "") -> bool:
        self.lepesek.append((nev, bool(ok)))
        print(f"  {'OK  ' if ok else 'HIBA'} {nev}" + (f" — {str(reszlet)[:300]}" if reszlet and not ok else ""), flush=True)
        return bool(ok)

    def _szerver(self, tmp: Path, publikus: bool, irhato: bool):
        web = REPO / "web"
        sz = szerver.epit(tmp / "adat", web, port=0, felfedo=lambda _ut: None)
        fajl = tmp / "Programok" / "Strings.app" / "Contents" / "Resources" / "app" / "redstring" / "frissites.py"
        fajl.parent.mkdir(parents=True, exist_ok=True)
        fajl.write_text("x")
        if not irhato:
            fajl = tmp / "klon" / "redstring" / "frissites.py"          # nem bundle, nincs telepites.json → nem írható
        sz.korny.frissito = Frissito(publikus=publikus, verzio="0.4.3.8", mappa=tmp / "as", fajl=fajl, idokorlat=5.0)
        szal = threading.Thread(target=sz.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        szal.start()
        return sz, szal

    @staticmethod
    def _kut_zar(sz) -> str:
        mappa = Path(sz.korny.mappa) / "kutatas"
        mappa.mkdir(parents=True, exist_ok=True)
        return str(mappa / ".munkas.lock")

    def fut(self) -> None:
        from playwright.sync_api import sync_playwright

        kiadas = Kiadas()
        os.environ["STRINGS_ALAP_URL"] = kiadas.url
        try:
            with tempfile.TemporaryDirectory(prefix="redstring-frissites-") as t, sync_playwright() as p:
                tmp = Path(t)
                bongeszo = p.chromium.launch()
                try:
                    self._publikus(bongeszo, tmp, kiadas)
                    self._belso(bongeszo, tmp / "belso", kiadas)
                finally:
                    bongeszo.close()
        finally:
            kiadas.le()

    def _lap(self, bongeszo, alap: str, hid: bool):
        lap = bongeszo.new_page(viewport={"width": 1360, "height": 860}, reduced_motion="reduce")
        lap.set_default_timeout(8000)
        lap.route("**/*", lambda r: r.continue_() if r.request.url.startswith(alap) else r.abort())
        lap.on("console", lambda m: self.konzol.append(f"console.{m.type}: {m.text}") if m.type == "error" and "Failed to load resource" not in m.text else None)
        lap.on("pageerror", lambda e: self.konzol.append(f"pageerror: {e}"))
        if hid:
            lap.add_init_script(HAMIS_HID)
        return lap

    def _publikus(self, bongeszo, tmp: Path, kiadas: Kiadas) -> None:
        (tmp / "pub").mkdir()
        sz, szal = self._szerver(tmp / "pub", True, True)
        alap = f"http://127.0.0.1:{sz.server_address[1]}"
        fr = sz.korny.frissito
        try:
            # 1. híd nélkül (sima böngésző): induláskori GET → háttérkeresés → pötty
            lap = self._lap(bongeszo, alap, False)
            lap.goto(alap + "/")
            lap.wait_for_selector("html.kesz")
            lap.wait_for_selector("#g-beall .beall-potty", state="attached", timeout=12000)
            self.lep("induláskor a háttérkeresés után pötty a fogaskeréken", True)
            aria = lap.get_attribute("#g-beall", "aria-label")
            self.lep("a fogaskerék aria-label-je jelzi a frissítést", "elérhető frissítés" in aria and KIADAS in aria, aria)
            self.lep("az induláskor pontosan egy keresés ment a kiadás-szerverre (SHA256SUMS)", kiadas.szamlalo == 1, kiadas.szamlalo)
            lap.click("#g-beall")
            lap.wait_for_selector('[data-f="friss-sor"]')
            sor = lap.inner_text('[data-f="friss-sor"]')
            self.lep("Névjegy: mostani verzió, új verzió, jegyzet-link", "mostani: 0.4.3.8" in sor and f"Új verzió: {KIADAS}" in sor and "Kiadási jegyzet" in sor, sor)
            self.lep("a jegyzet-link https, külső (noopener)", lap.get_attribute('[data-f="friss-sor"] a', "href").startswith("https://") and "noopener" in lap.get_attribute('[data-f="friss-sor"] a', "rel"))
            self.lep("híd nélkül nincs „Frissítés és újraindítás”, van egysoros parancs + Másolás",
                     lap.locator('[data-f="friss-indit"]').count() == 0 and lap.inner_text('[data-f="friss-parancs"]').startswith("curl --proto '=https'")
                     and lap.locator('[data-f="friss-masol"]').count() == 1)
            self.lep("az auto kapcsoló alapból be van", lap.get_attribute('[data-f="friss-auto"]', "aria-checked") == "true")
            if self.kepek:
                self.kepek.mkdir(parents=True, exist_ok=True)
                lap.evaluate("document.querySelector('[data-f=\"friss-auto\"]').scrollIntoView({block: 'end'})")
                lap.screenshot(path=str(self.kepek / "frissites-nevjegy-hid-nelkul.png"))
            # 2. az auto kikapcsolása → újratöltéskor 0 új hálózati kérés
            lap.click('[data-f="friss-auto"]')
            lap.wait_for_function("document.querySelector('[data-f=\"friss-auto\"]').getAttribute('aria-checked') === 'false'")
            self.lep("a kapcsoló kikapcsolja az automatikus keresést (a szerver állapotfájlja is)", json.loads(fr.allapot_fajl().read_text())["auto"] is False)
            elotte = kiadas.szamlalo
            lap.reload()
            lap.wait_for_selector("html.kesz")
            lap.wait_for_selector("#g-beall .beall-potty", state="attached")
            lap.wait_for_timeout(600)
            self.lep("kikapcsolt auto mellett az újratöltés 0 hálózati hívás (a pötty az eltárolt állapotból jön)", kiadas.szamlalo == elotte, f"{elotte} → {kiadas.szamlalo}")
            lap.close()

            # 3. híddal + írható hely: Frissítés és újraindítás
            lap = self._lap(bongeszo, alap, True)
            lap.goto(alap + "/")
            lap.wait_for_selector("html.kesz")
            lap.wait_for_selector("#g-beall .beall-potty", state="attached")
            lap.click("#g-beall")
            lap.wait_for_selector('[data-f="friss-indit"]')
            self.lep("híddal és írható helyen megjelenik a „Frissítés és újraindítás” gomb, parancs nélkül",
                     lap.inner_text('[data-f="friss-indit"]') == "Frissítés és újraindítás" and lap.locator('[data-f="friss-parancs"]').count() == 0)
            lap.click('[data-f="friss-indit"]')
            lap.wait_for_function("window.__uzenetek.some((u) => u.tett === 'frissites')", timeout=12000)
            uzenetek = lap.evaluate("window.__uzenetek.filter((u) => u.tett === 'frissites')")
            uz = uzenetek[0] if len(uzenetek) == 1 else uzenetek
            self.lep("a híd tette: {tett: 'frissites', verzio} — út nélkül", uz == {"tett": "frissites", "verzio": KIADAS}, uz)
            mappa = fr.letoltes_mappa() / KIADAS
            self.lep("a letöltés előbb megvolt: SHA256SUMS + zip a verzió-mappában, más semmi",
                     sorted(p.name for p in mappa.iterdir()) == sorted(["SHA256SUMS", kiadas.zipnev]), str(list(mappa.iterdir())))
            self.lep("közben/utána a gomb tiltva, „Újraindítás…”", lap.is_disabled('[data-f="friss-indit"]') and "Újraindítás" in lap.inner_text('[data-f="friss-indit"]'))
            # a kilépés elmaradt (a Swift a Mégsem után ezt hívja): a gomb újra él, egy sor kiírja
            lap.evaluate("window.redstring.frissitesMegszakadt()")
            lap.wait_for_function("!document.querySelector('[data-f=\"friss-indit\"]').disabled")
            self.lep("megszakadás-jelzés után a gomb újra engedélyezett, felirata az eredeti",
                     lap.inner_text('[data-f="friss-indit"]') == "Frissítés és újraindítás")
            self.lep("megszakadás-jelzés után kiírja: A frissítés elmaradt: a Strings nem lépett ki.",
                     "A frissítés elmaradt: a Strings nem lépett ki." in lap.inner_text(".bea-hiba"), lap.inner_text(".bea-resz"))
            lap.close()

            # 3b. fut egy „Kutasd ki” munkás: a gomb tiltva a megadott szöveggel, a szerver is 409-et ad
            fd = os.open(self._kut_zar(sz), os.O_RDWR | os.O_CREAT, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                lap = self._lap(bongeszo, alap, True)
                lap.goto(alap + "/")
                lap.wait_for_selector("html.kesz")
                lap.click("#g-beall")
                lap.wait_for_selector('[data-f="friss-kutatas-fut"]')
                self.lep("futó Kutasd ki mellett a gomb tiltva, mellette a szöveg",
                         lap.is_disabled('[data-f="friss-indit"]') and "Fut egy Kutasd ki — várd meg, vagy állítsd le." in lap.inner_text('[data-f="friss-kutatas-fut"]'))
                kod = lap.evaluate("fetch('/api/frissites/letolt', {method: 'POST', body: '{}', headers: {'Content-Type': 'application/json'}}).then(r => r.status)")
                self.lep("futó Kutasd ki mellett a letöltés 409", kod == 409, kod)
                lap.close()
            finally:
                os.close(fd)

            # 4. napló-eredmény: egyszer látszik, nyugtázható
            fr.naplo_fajl().write_text("=== 2026-12-10T10:00:00Z frissítés: 0.4.3.8 -> 0.4.4.0 ===\nStrings telepítő: letöltés...\n✅ Strings 0.4.4.0 telepítve: /x/Strings.app\n", encoding="utf-8")
            os.utime(fr.naplo_fajl(), (1, 1))
            lap = self._lap(bongeszo, alap, True)
            lap.goto(alap + "/")
            lap.wait_for_selector("html.kesz")
            lap.click("#g-beall")
            lap.wait_for_selector('[data-f="friss-eredmeny"]')
            szoveg = lap.inner_text('[data-f="friss-eredmeny"]')
            self.lep("a Névjegy tetején látszik az utolsó frissítés eredménye", "0.4.3.8 → 0.4.4.0" in szoveg and "sikerült" in szoveg, szoveg)
            self.lep("az eredmény a Névjegy első eleme (a címsor után)", lap.evaluate("""() => { const s = [...document.querySelectorAll('.bea-resz')].find(e => e.querySelector('.bea-cim')?.textContent === 'Névjegy');
                return s.children[1].getAttribute('data-f') === 'friss-eredmeny'; }"""))
            lap.click('[data-f="friss-nyugta"]')
            lap.wait_for_selector('[data-f="friss-eredmeny"]', state="detached")
            lap.reload()
            lap.wait_for_selector("html.kesz")
            lap.click("#g-beall")
            lap.wait_for_selector('[data-f="friss-sor"]')
            self.lep("nyugtázás után újraindításkor nem jön vissza", lap.locator('[data-f="friss-eredmeny"]').count() == 0)
            lap.close()
        finally:
            sz.shutdown()
            sz.server_close()
            szal.join(5)

    def _belso(self, bongeszo, tmp: Path, kiadas: Kiadas) -> None:
        tmp.mkdir()
        sz, szal = self._szerver(tmp, False, True)
        alap = f"http://127.0.0.1:{sz.server_address[1]}"
        try:
            elotte = kiadas.szamlalo
            lap = self._lap(bongeszo, alap, True)
            lap.goto(alap + "/")
            lap.wait_for_selector("html.kesz")
            lap.click("#g-beall")
            lap.wait_for_selector(".bea-resz")
            lap.wait_for_timeout(800)
            self.lep("belső buildben nincs pötty, nincs Frissítés sor, a fogaskerék felirata változatlan",
                     lap.locator(".beall-potty").count() == 0 and lap.locator('[data-f="friss-sor"]').count() == 0
                     and lap.get_attribute("#g-beall", "aria-label") == "Beállítások")
            self.lep("belső buildben 0 hálózati hívás", kiadas.szamlalo == elotte)
            lap.close()
        finally:
            sz.shutdown()
            sz.server_close()
            szal.join(5)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kepek", type=Path, default=None)
    args = ap.parse_args()
    signal.alarm(180)                                     # teljes időkorlát
    proba = Proba(args.kepek)
    try:
        proba.fut()
    except Exception as exc:  # noqa: BLE001
        print(f"A próba nem tudott lefutni: {type(exc).__name__}: {exc}", flush=True)
        return 2
    proba.lep("nincs konzolhiba / oldal-hiba", not proba.konzol, "; ".join(proba.konzol))
    rossz = [n for n, ok in proba.lepesek if not ok]
    print(f"\n{len(proba.lepesek) - len(rossz)} OK / {len(rossz)} HIBA")
    return 1 if rossz else 0


if __name__ == "__main__":
    sys.exit(main())
