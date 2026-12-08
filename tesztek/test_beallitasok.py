"""A Beállítások-panel szerver-oldala: a beállítások írása-olvasása, a Kutasd ki kapcsolója (és a környezeti változó
elsőbbsége), a mappa-csere (MÁSOL, nem töröl, meglévőt nem ír felül, idegen utat elutasít), a Finder-megnyitás csak a
saját mappára, az idegen eredet elutasítása. Ideiglenes HOME és mappa — az élő adathoz nem nyúl."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import threading
from pathlib import Path

import pytest

from redstring import api, beallitasok, kutatas, szerver, tarolo
from redstring.api import ApiHiba, Kornyezet, kezel


@pytest.fixture
def kor(tmp_path, monkeypatch):
    """(korny, home, mappa, hamis_megnyito_hivasai): HOME és az adatmappa ideiglenes; a REDSTRING_MAPPA nincs beállítva."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("REDSTRING_MAPPA", raising=False)
    mappa = home / "RS"
    tarolo.biztosit_alap(mappa)
    hivasok: list = []
    korny = Kornyezet(mappa, elerheto=lambda: (True, ""), mappa_megnyito=hivasok.append)
    return korny, home, mappa, hivasok


def hiv(korny, metodus, ut, torzs=None, fejlecek=None):
    return kezel(korny, metodus, ut, "", json.dumps(torzs).encode() if torzs is not None else None,
                 fejlecek if fejlecek is not None else {"sec-fetch-site": "same-origin"})


def hiba(korny, metodus, ut, torzs=None, fejlecek=None) -> ApiHiba:
    with pytest.raises(ApiHiba) as e:
        hiv(korny, metodus, ut, torzs, fejlecek)
    return e.value


def kivonat(mappa: Path) -> dict:
    return {str(p.relative_to(mappa)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(mappa.rglob("*")) if p.is_file()}


# ----------------------------------------------------------------------------------------- beállítások

def test_beallitas_ir_es_olvas(kor):
    korny, _, mappa, _ = kor
    assert hiv(korny, "GET", "/beallitasok")[1]["beallitasok"] == {"kinezet": "papir", "mod": "rendszer", "kutatas": True}
    uj = hiv(korny, "POST", "/beallitasok", {"kinezet": "riport", "mod": "sotet"})[1]["beallitasok"]
    assert uj == {"kinezet": "riport", "mod": "sotet", "kutatas": True}
    assert json.loads((mappa / "beallitasok.json").read_text(encoding="utf-8")) == uj                     # lemezen van
    assert hiv(korny, "GET", "/beallitasok")[1]["beallitasok"] == uj                                      # újraolvasva is
    for rossz in ({"kinezet": "neon"}, {"mod": "sotet2"}, {"kutatas": "igen"}, {"valami": 1}, {}):
        assert hiba(korny, "POST", "/beallitasok", rossz).kod == 400
    assert hiv(korny, "GET", "/beallitasok")[1]["beallitasok"] == uj                                      # a rossz kérés nem írt


def test_serult_beallitasfajl_az_alapra_esik(kor):
    korny, _, mappa, _ = kor
    (mappa / "beallitasok.json").write_text("{nem json", encoding="utf-8")
    assert hiv(korny, "GET", "/beallitasok")[1]["beallitasok"]["kinezet"] == "papir"


# ------------------------------------------------------------------------------------- Kutasd ki kapcsoló

def test_kutatas_kapcsolo_es_kornyezeti_valtozo_elsobbsege(kor, monkeypatch):
    korny, _, _, _ = kor
    monkeypatch.delenv("REDSTRING_KUTATAS", raising=False)               # a conftest „ki”-jét itt felülírjuk
    assert hiv(korny, "GET", "/egeszseg")[1]["kutatas_allapot"] == "van"
    hiv(korny, "POST", "/beallitasok", {"kutatas": False})
    e = hiv(korny, "GET", "/egeszseg")[1]
    assert e["kutatas_allapot"] == "nincs" and "kutatas" not in e["kepessegek"] and "Beállításokban" in e["kutatas_ok"]
    assert hiba(korny, "POST", "/tabla/fo/kutatas", {"kartya": "k-x"}).kod == 503                    # kérés nem kerül a sorba
    p = hiv(korny, "GET", "/beallitasok")[1]["kutatas"]
    assert p["kapcsolo"] is False and p["allapot"] == "van"                                           # az észlelés a kapcsolótól független
    hiv(korny, "POST", "/beallitasok", {"kutatas": True})
    assert hiv(korny, "GET", "/egeszseg")[1]["kutatas_allapot"] == "van"
    # a környezeti változó erősebb: a valódi (nem beinjektált) észlelés is „nincs” rajta, a kikapcsolt beállítás mellett is a környezet
    # szövege áll, és a panel jelzi (a valódi Kornyezet env=ki mellett nem indít semmit)
    monkeypatch.setenv("REDSTRING_KUTATAS", "ki")
    valodi = Kornyezet(korny.mappa)
    e = hiv(valodi, "GET", "/egeszseg")[1]
    assert e["kutatas_allapot"] == "nincs" and "REDSTRING_KUTATAS" in e["kutatas_ok"]
    hiv(valodi, "POST", "/beallitasok", {"kutatas": False})
    assert "REDSTRING_KUTATAS" in hiv(valodi, "GET", "/egeszseg")[1]["kutatas_ok"]
    assert hiv(valodi, "GET", "/beallitasok")[1]["kutatas"]["kornyezet_ki"] is True


# ------------------------------------------------------------------------------------------ mappa-csere

def felvesz_adat(mappa: Path) -> None:
    t = tarolo.ures_tabla("Másik")
    tarolo.ir(mappa, "masik", t, None)
    (mappa / "csatolmanyok" / "masik").mkdir(parents=True)
    (mappa / "csatolmanyok" / "masik" / "kep.png").write_bytes(b"\x89PNG\r\n\x1a\nxx")
    (mappa / "kutatas").mkdir()
    (mappa / "kutatas" / "sor.json").write_text("{}", encoding="utf-8")        # a kutatás-sor NEM adat: nem másolódik


def test_mappa_csere_masol_nem_torol_es_nem_ir_felul(kor):
    korny, home, mappa, _ = kor
    felvesz_adat(mappa)
    hiv(korny, "POST", "/beallitasok", {"kinezet": "lime"})
    elotte = kivonat(mappa)
    uj = home / "UjMappa"
    uj.mkdir()
    (uj / "tablak").mkdir()
    (uj / "tablak" / "masik.json").write_text("MÁR ITT VOLT", encoding="utf-8")       # ott meglévő fájl: nem íródhat felül
    r = hiv(korny, "POST", "/beallitasok/mappa-csere", {"ut": str(uj)})[1]
    assert r["ujrainditas"] is True and r["megvolt"] == 1 and r["masolt"] >= 4
    assert (uj / "tablak" / "masik.json").read_text(encoding="utf-8") == "MÁR ITT VOLT"
    assert (uj / "tablak" / "fo.json").read_bytes() == (mappa / "tablak" / "fo.json").read_bytes()
    assert (uj / "csatolmanyok" / "masik" / "kep.png").is_file() and (uj / "beallitasok.json").is_file()
    assert not (uj / "kutatas").exists()
    assert kivonat(mappa) == elotte                                                   # a régi mappa bájtra érintetlen
    assert tarolo.mutato_kovetkezo() == os.path.realpath(str(uj))                    # a választás perzisztens (mutató), de még csak „következő”
    # a váltás az ÚJRAINDÍTÁSKOR él: a futó környezet mappája változatlan, a panel jelzi a következőt
    assert hiv(korny, "GET", "/beallitasok")[1]["adat"]["kovetkezo"] == os.path.realpath(str(uj))
    assert korny.mappa == mappa


def test_mappa_csere_idegen_utat_elutasit(kor, tmp_path):
    korny, home, mappa, _ = kor
    fajl = home / "fajl.txt"
    fajl.write_text("x", encoding="utf-8")
    cel = home / "cel"
    cel.mkdir()
    (home / "link").symlink_to(cel, target_is_directory=True)
    (home / "Library").mkdir()
    kulso = tmp_path / "kulso"           # a HOME-on kívül (nem a felhasználó saját könyvtára)
    kulso.mkdir()
    (mappa / "beagyazott").mkdir()
    rosszak = ["tablak", "~nincs-ilyen", "/usr", str(kulso), str(home), str(home / "Library"), str(fajl), str(home / "nincs"), str(home / "link"),
               str(mappa), str(mappa / "beagyazott"), "", 5, None, "/ab\x00c"]
    for ut in rosszak:
        assert hiba(korny, "POST", "/beallitasok/mappa-csere", {"ut": ut}).kod == 400, ut
    assert hiba(korny, "POST", "/beallitasok/mappa-csere", {}).kod == 400
    (home / "a" / "b").mkdir(parents=True)                                            # az új mappa a mostanit TARTALMAZZA
    with pytest.raises(beallitasok.BeallitasHiba):
        beallitasok.cel_ellenoriz(str(home / "a"), home / "a" / "b")
    assert tarolo.mutato_olvas() is None and not (cel / "tablak").exists()             # semmi nem íródott


def test_mappa_csere_kornyezeti_valtozo_mellett_tiltott(kor, monkeypatch):
    korny, home, _, _ = kor
    (home / "ujabb").mkdir()
    monkeypatch.setenv("REDSTRING_MAPPA", str(korny.mappa))
    assert hiba(korny, "POST", "/beallitasok/mappa-csere", {"ut": str(home / "ujabb")}).kod == 409
    assert tarolo.mutato_olvas() is None


# ------------------------------------------------------------------------------------- Finder, eredet, parancs

def test_finder_csak_a_sajat_adatmappat_nyitja(kor):
    korny, home, mappa, hivasok = kor
    hiv(korny, "POST", "/beallitasok/mappa-megnyit", {"ut": "/etc"})            # a kérés útja figyelmen kívül marad
    assert hivasok == [str(mappa)]
    assert hiba(korny, "GET", "/beallitasok/mappa-megnyit").kod == 405


def test_idegen_eredetu_kerest_elutasit(kor):
    korny, home, mappa, _ = kor
    idegen = {"sec-fetch-site": "cross-site"}
    assert hiba(korny, "GET", "/beallitasok", None, idegen).kod == 403
    assert hiba(korny, "POST", "/beallitasok", {"kinezet": "lime"}, idegen).kod == 403
    assert hiba(korny, "POST", "/beallitasok/mappa-megnyit", {}, idegen).kod == 403
    assert not (mappa / "beallitasok.json").exists()


def test_idegen_origin_a_szerveren_403(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("x", encoding="utf-8")
    s = szerver.epit(tmp_path / "adat", web, 0)
    szal = threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    szal.start()
    try:
        port = s.server_address[1]

        def kuld(origin):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            fejlec = {"Content-Type": "application/json"}
            if origin:
                fejlec["Origin"] = origin
            c.request("POST", "/api/beallitasok", json.dumps({"kinezet": "lime"}), fejlec)
            r = c.getresponse()
            r.read()
            c.close()
            return r.status
        assert kuld("http://evil.example") == 403
        assert not (tmp_path / "adat" / "beallitasok.json").exists()
        assert kuld(f"http://127.0.0.1:{port}") == 200
        assert json.loads((tmp_path / "adat" / "beallitasok.json").read_text(encoding="utf-8"))["kinezet"] == "lime"
    finally:
        s.shutdown()
        s.server_close()
        szal.join(10)


def test_parancs_bekotese_idempotens(kor):
    korny, home, _, _ = kor
    assert hiv(korny, "GET", "/beallitasok")[1]["ai"]["parancs"]["be"] is False
    for _ in range(2):
        r = hiv(korny, "POST", "/beallitasok/parancs", {})[1]
        assert r["ok"] is True and r["parancs"]["be"] is True
    link = home / ".local" / "bin" / "redstring"
    assert link.is_symlink() and link.resolve().name == "redstring"
