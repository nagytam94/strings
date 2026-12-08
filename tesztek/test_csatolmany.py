"""A csatolmányok tesztjei az API-magon át (`api.kezel`, szállító nélkül): a képtár (tárolás, olvasás, típus a
tartalomból, határok, symlink-védelem) és — a legérzékenyebb rész — az OLVASÁSI ENGEDÉLY (`/api/fajl`, `/api/fajl/nyers`,
`/api/mappa`: csak a táblán csatolt út, illetve a csatolt mappa alatti út; `realpath`-tal).

Ideiglenes mappán fut; a valódi `~/RedString`-hez nem nyúl, hálózatra nem megy, Finder-ablakot nem nyit."""
from __future__ import annotations

import os
import stat
import threading
from pathlib import Path
from urllib import parse

import pytest

from redstring import api, csatolmany, tarolo
from redstring.api import ApiHiba, Kornyezet, Nyers, kezel

PNG = b"\x89PNG\r\n\x1a\n" + b"png-tartalom" * 4
JPG = b"\xff\xd8\xff\xe0" + b"jpg-tartalom" * 4
GIF = b"GIF89a" + b"gif-tartalom" * 4
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"webp-tartalom" * 2
SAME = {"sec-fetch-site": "same-origin"}


def hiv(korny, metodus, ut, lekerdezes="", torzs=None, fejlecek=None):
    """(kód, válasz) — az `ApiHiba` is ilyen párrá alakítva: (kód, {"hiba": …})."""
    try:
        return kezel(korny, metodus, ut, lekerdezes, torzs, fejlecek)
    except ApiHiba as hiba:
        return hiba.kod, {"hiba": hiba.uzenet}


def fel(korny, bajtok, nev="fo", tipus="image/png"):
    return hiv(korny, "POST", f"/tabla/{nev}/csatolmany", torzs=bajtok, fejlecek={"Content-Type": tipus})


def kerdes(**kv) -> str:
    return parse.urlencode(kv)


def tabla_linkekkel(linkek: list, cim: str = "T") -> dict:
    t = tarolo.ures_tabla(cim)
    t["kartyak"] = [{"id": "k-1", "x": 0, "y": 0, "cim": "K", "linkek": [
        {"id": f"l-{i}", "tipus": tipus, "url": url} for i, (tipus, url) in enumerate(linkek)]}]
    return t


@pytest.fixture
def korny(tmp_path):
    k = Kornyezet(tmp_path / "adat")
    tarolo.biztosit_alap(k.mappa)
    return k


@pytest.fixture
def vilag(tmp_path, korny):
    """Egy kis fájlrendszer: a `fo` táblán csatolt fájlok és mappa, mellettük csatolatlan titkok."""
    gyoker = (tmp_path / "vilag").resolve()
    mappa = gyoker / "mappa"
    (mappa / "alk" / "mely").mkdir(parents=True)
    kulso = gyoker / "kulso"
    kulso.mkdir()
    (gyoker / "jegyzet.md").write_text("# Cím\nszöveg ő", encoding="utf-8")
    (gyoker / "szoveg.txt").write_text("sima szöveg", encoding="utf-8")
    (gyoker / "kep.png").write_bytes(PNG)
    (gyoker / "titok.txt").write_text("CSATOLATLAN TITOK", encoding="utf-8")
    (gyoker / "mappa2").mkdir()
    (gyoker / "mappa2" / "x.txt").write_text("a szomszéd mappa", encoding="utf-8")
    (mappa / "alma.txt").write_text("alma", encoding="utf-8")
    (mappa / ".rejtett").write_text("rejtett", encoding="utf-8")
    (mappa / "alk" / "mely" / "m.txt").write_text("mély", encoding="utf-8")
    (kulso / "kulso.txt").write_text("KÜLSŐ", encoding="utf-8")
    (mappa / "ki-fajl").symlink_to(gyoker / "titok.txt")                      # symlink kifelé (fájl)
    (mappa / "ki-mappa").symlink_to(kulso, target_is_directory=True)           # symlink kifelé (mappa)
    (mappa / "be-fajl").symlink_to(mappa / "alma.txt")                         # symlink befelé
    tarolo.ir(korny.mappa, "fo", tabla_linkekkel([
        ("fajl", str(gyoker / "jegyzet.md")), ("fajl", str(gyoker / "szoveg.txt")), ("fajl", str(gyoker / "kep.png")),
        ("mappa", str(mappa))]), tarolo.aktualis_verzio(korny.mappa, "fo"))
    tarolo.ir(korny.mappa, "masik", tabla_linkekkel([("fajl", str(gyoker / "titok.txt"))], "Másik"), None)
    return gyoker


def fajl(korny, ut, tabla="fo", nyers=False, fejlecek=None):
    return hiv(korny, "GET", "/fajl/nyers" if nyers else "/fajl", kerdes(tabla=tabla, ut=ut), fejlecek=fejlecek)


def mappa_lista(korny, ut, tabla="fo", fejlecek=None):
    return hiv(korny, "GET", "/mappa", kerdes(tabla=tabla, ut=ut), fejlecek=fejlecek)


def idokorlattal(fuggveny, mp=8):
    """A hívás egy szálon fut; ha `mp` alatt nem tér vissza (pl. FIFO-n akadna), a teszt bukik."""
    eredmeny: list = []
    szal = threading.Thread(target=lambda: eredmeny.append(fuggveny()), daemon=True)
    szal.start()
    szal.join(mp)
    assert not szal.is_alive(), "a hívás elakadt (nem közönséges fájl olvasása?)"
    return eredmeny[0]


# ===================================================================================== képtár

def test_feltoltes_es_letoltes_bajtra_azonos(korny):
    kod, v = fel(korny, PNG)
    assert kod == 201
    assert set(v) == {"azon", "url", "meret", "tipus"} and v["tipus"] == "image/png" and v["meret"] == len(PNG)
    assert tarolo.KEP_AZON_MINTA.fullmatch(v["azon"]) and v["azon"].endswith(".png") and v["url"] == "csatolmany/" + v["azon"]
    kod, le = hiv(korny, "GET", f"/tabla/fo/csatolmany/{v['azon']}", fejlecek=SAME)
    assert kod == 200 and isinstance(le, Nyers) and le.bajtok == PNG and le.tipus == "image/png"
    assert le.fejlecek["Cache-Control"] == "private, max-age=31536000, immutable"
    assert le.fejlecek["X-Content-Type-Options"] == "nosniff"
    assert le.fejlecek["Content-Security-Policy"] == "default-src 'none'; sandbox; frame-ancestors 'none'"


def test_a_tar_mappa_0700_a_fajl_0600(korny):
    _, v = fel(korny, PNG)
    gyoker = korny.mappa / "csatolmanyok"
    assert stat.S_IMODE(gyoker.stat().st_mode) == 0o700 and stat.S_IMODE((gyoker / "fo").stat().st_mode) == 0o700
    assert stat.S_IMODE((gyoker / "fo" / v["azon"]).stat().st_mode) == 0o600
    assert sorted(p.name for p in (gyoker / "fo").iterdir()) == [v["azon"]]          # nem marad ideiglenes fájl


@pytest.mark.parametrize("bajtok,kiterjesztes,tipus", [
    (PNG, "png", "image/png"), (JPG, "jpg", "image/jpeg"), (GIF, "gif", "image/gif"), (WEBP, "webp", "image/webp")])
def test_a_kiterjesztes_a_tartalombol_dol_el(korny, bajtok, kiterjesztes, tipus):
    kod, v = fel(korny, bajtok, tipus="image/png")                      # a kliens mindig „image/png”-ot állít
    assert kod == 201 and v["azon"].endswith("." + kiterjesztes) and v["tipus"] == tipus
    _, le = hiv(korny, "GET", f"/tabla/fo/csatolmany/{v['azon']}")
    assert le.tipus == tipus and le.bajtok == bajtok


@pytest.mark.parametrize("bajtok", [
    b"<html><script>alert(1)</script>", b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"#!/bin/sh\nrm -rf /\n",
    b"%PDF-1.4 ...", b"BM" + b"\x00" * 30, b"RIFF\x24\x00\x00\x00WAVEfmt ", b"GIF8", b"\x89PNG", b"PK\x03\x04zip",
    b"x" * 100])
def test_nem_kep_tartalom_415_akarmit_allit_a_kliens(korny, bajtok):
    for tipus in ("image/png", "image/jpeg", "application/octet-stream"):
        kod, v = fel(korny, bajtok, tipus=tipus)
        assert kod == 415 and "hiba" in v, (bajtok, tipus)
    assert not (korny.mappa / "csatolmanyok").exists()                    # semmi nem íródott


def test_ures_400_tul_nagy_413_a_hatar_pontos(korny):
    assert fel(korny, b"")[0] == 400 and hiv(korny, "POST", "/tabla/fo/csatolmany", fejlecek={})[0] == 400
    hatar = PNG + b"\x00" * (csatolmany.MAX_KEP - len(PNG))
    assert len(hatar) == 20_000_000 and fel(korny, hatar)[0] == 201       # pontosan 20 000 000: még jó
    kod, v = fel(korny, hatar + b"\x00")
    assert kod == 413 and "hiba" in v                                     # eggyel több: 413
    assert api.torzs_szabaly("POST", "/tabla/fo/csatolmany") == (20_000_000, "kep")
    assert api.torzs_szabaly("POST", "/tabla/fo/kartya") == (4_000_000, "json")
    assert api.torzs_szabaly("PUT", "/tabla/fo") == (4_000_000, "json")
    assert api.torzs_szabaly("POST", "/tabla/fo/csatolmany-utbol") == (4_000_000, "json")


def test_a_hatar_a_kepmentesben_es_az_api_retegben_is_all(korny, monkeypatch, tmp_path):
    nagy = PNG + b"\x00" * csatolmany.MAX_KEP                                              # 20 000 000-nél nagyobb
    with pytest.raises(csatolmany.CsatolmanyHiba) as hiba:
        csatolmany.kep_ment(korny.mappa, "fo", nagy)                                       # a tároló maga is 413
    assert hiba.value.kod == 413 and not (korny.mappa / "csatolmanyok").exists()
    hivva = []
    monkeypatch.setattr(csatolmany, "kep_ment", lambda *a, **k: hivva.append(a))
    assert fel(korny, nagy)[0] == 413 and hivva == []                                       # az API a mentés ELŐTT megállítja


def test_content_type_ellenorzes_a_kezelben(korny):
    for tipus in ("text/plain", "application/json", "image", "image/"):
        assert fel(korny, PNG, tipus=tipus)[0] == 415, tipus
    assert hiv(korny, "POST", "/tabla/fo/csatolmany", torzs=PNG, fejlecek={})[0] == 415          # nincs Content-Type
    for tipus in ("image/png", "image/svg+xml", "application/octet-stream", "IMAGE/PNG; charset=x"):
        assert fel(korny, PNG, tipus=tipus)[0] == 201, tipus          # a típus csak szűrő, a döntés a tartalomé
    assert hiv(korny, "POST", "/tabla/fo/csatolmany", torzs=PNG)[0] == 201                       # fejlécek nélkül (közvetlen hívó)


def test_ugyanaz_a_tartalom_ugyanaz_az_azonosito(korny):
    a = fel(korny, JPG)[1]
    kod, b = fel(korny, JPG)
    assert kod == 201 and a == b
    assert len(list((korny.mappa / "csatolmanyok" / "fo").iterdir())) == 1
    assert fel(korny, JPG + b"!")[1]["azon"] != a["azon"]


def test_tablankent_kulon_tar_es_nevellenorzes(korny):
    azon = fel(korny, PNG)[1]["azon"]
    assert hiv(korny, "GET", f"/tabla/masik/csatolmany/{azon}")[0] == 404          # másik tábla képtárában nincs
    assert fel(korny, PNG, nev="NAGY")[0] == 404 and fel(korny, PNG, nev="a.b")[0] == 404
    assert hiv(korny, "GET", f"/tabla/../csatolmany/{azon}")[0] == 404
    assert hiv(korny, "GET", "/tabla/NAGY/csatolmany/" + azon)[0] == 404
    assert hiv(korny, "GET", "/tabla/fo/csatolmany")[0] == 405 and hiv(korny, "GET", "/tabla/fo/csatolmany-utbol")[0] == 405
    assert hiv(korny, "POST", f"/tabla/fo/csatolmany/{azon}")[0] == 405 and hiv(korny, "PUT", "/tabla/fo/csatolmany")[0] == 405


@pytest.mark.parametrize("azon", [
    "ABCDEF0123456789.png", "0123456789abcdef.svg", "0123456789abcdef", "0123456789abcde.png",
    "0123456789abcdef0.png", "0123456789abcdef.PNG", "0123456789abcdeg.png", "%2e%2e", ".", "x.png", "0123456789abcdef.png.png"])
def test_rossz_alaku_azonosito_400(korny, azon):
    assert hiv(korny, "GET", f"/tabla/fo/csatolmany/{azon}")[0] == 400


def test_perjeles_azonosito_nem_utvonal(korny):
    assert hiv(korny, "GET", "/tabla/fo/csatolmany/../../etc/passwd")[0] == 404
    assert hiv(korny, "GET", "/tabla/fo/csatolmany/a/b.png")[0] == 404


def test_hianyzo_kep_404(korny):
    assert hiv(korny, "GET", "/tabla/fo/csatolmany/0123456789abcdef.png")[0] == 404          # nincs képtár sem
    fel(korny, PNG)
    assert hiv(korny, "GET", "/tabla/fo/csatolmany/0123456789abcdef.png")[0] == 404          # van képtár, a kép nincs


def test_symlinkelt_kep_fajl_nem_szolgalhato_ki(korny, tmp_path):
    kulso = tmp_path / "kulso.png"
    kulso.write_bytes(PNG + b"KULSO")
    _, v = fel(korny, JPG)
    cel = korny.mappa / "csatolmanyok" / "fo" / "aaaaaaaaaaaaaaaa.png"
    cel.symlink_to(kulso)
    assert hiv(korny, "GET", "/tabla/fo/csatolmany/aaaaaaaaaaaaaaaa.png")[0] == 404
    cso = korny.mappa / "csatolmanyok" / "fo" / "bbbbbbbbbbbbbbbb.png"
    os.mkfifo(cso)
    assert idokorlattal(lambda: hiv(korny, "GET", "/tabla/fo/csatolmany/bbbbbbbbbbbbbbbb.png"))[0] == 404


def test_symlinkelt_kepmappa_nem_terelheto_el(korny, tmp_path):
    kulso = tmp_path / "kulso-mappa"
    kulso.mkdir()
    (korny.mappa / "csatolmanyok").mkdir(parents=True)
    (korny.mappa / "csatolmanyok" / "fo").symlink_to(kulso, target_is_directory=True)
    kod, v = fel(korny, PNG)
    assert kod == 500 and list(kulso.iterdir()) == []                      # a képtár-mappa symlink: nem ír kifelé
    (korny.mappa / "csatolmanyok" / "fo").unlink()
    (korny.mappa / "csatolmanyok").rmdir()
    (korny.mappa / "csatolmanyok").symlink_to(kulso, target_is_directory=True)
    assert fel(korny, PNG)[0] == 500 and list(kulso.iterdir()) == []


def test_sec_fetch_site_a_kepen(korny):
    azon = fel(korny, PNG)[1]["azon"]
    ut = f"/tabla/fo/csatolmany/{azon}"
    for ertek in ("cross-site", "same-site", "none", "", "Cross-Site"):
        kod, v = hiv(korny, "GET", ut, fejlecek={"Sec-Fetch-Site": ertek})
        assert kod == 403 and "hiba" in v, ertek
    assert hiv(korny, "GET", ut, fejlecek={"Sec-Fetch-Site": "same-origin"})[0] == 200
    assert hiv(korny, "GET", ut, fejlecek={"Sec-Fetch-Site": " Same-Origin "})[0] == 200
    assert hiv(korny, "GET", ut, fejlecek={"Accept": "*/*"})[0] == 200 and hiv(korny, "GET", ut)[0] == 200    # nincs fejléc: nem tiltjuk


# ------------------------------------------------------------------------------- csatolmany-utbol

def utbol(korny, ut, nev="fo"):
    import json
    return hiv(korny, "POST", f"/tabla/{nev}/csatolmany-utbol", torzs=json.dumps({"ut": ut}).encode(),
               fejlecek={"Content-Type": "application/json"})


def test_utbol_kep_a_kepbe_nevvel(korny, vilag):
    kod, v = utbol(korny, str(vilag / "kep.png"))
    assert kod == 201 and v["nev"] == "kep.png" and v["azon"].endswith(".png") and v["meret"] == len(PNG)
    assert hiv(korny, "GET", f"/tabla/fo/csatolmany/{v['azon']}")[1].bajtok == PNG
    assert utbol(korny, str(vilag / "kep.png"))[1] == v                      # ugyanaz a tartalom: ugyanaz az azonosító


def test_utbol_nem_kep_415_nincs_nem_rendes_fajl_404(korny, vilag):
    assert utbol(korny, str(vilag / "szoveg.txt"))[0] == 415
    (vilag / "hamis.png").write_text("ez szöveg", encoding="utf-8")
    assert utbol(korny, str(vilag / "hamis.png"))[0] == 415                  # a kiterjesztés nem számít
    assert utbol(korny, str(vilag / "nincs.png"))[0] == 404
    assert utbol(korny, str(vilag / "mappa"))[0] == 404                      # könyvtár
    os.mkfifo(vilag / "cso.png")
    assert idokorlattal(lambda: utbol(korny, str(vilag / "cso.png")))[0] == 404          # FIFO: nem akad el
    assert utbol(korny, "/dev/null")[0] == 404 and utbol(korny, "/dev/zero")[0] == 404


def test_utbol_hibas_bemenet_400_es_nagy_kep_413(korny, vilag):
    for ut in ("relativ/kep.png", "", None, 5, "kep.png"):
        assert utbol(korny, ut)[0] == 400, ut
    assert utbol(korny, "/tmp/\x00x")[0] == 400
    nagy = vilag / "nagy.png"
    nagy.write_bytes(PNG + b"\x00" * csatolmany.MAX_KEP)
    assert utbol(korny, str(nagy))[0] == 413
    assert hiv(korny, "POST", "/tabla/fo/csatolmany-utbol", torzs=None)[0] == 400


def test_utbol_symlinkelt_kep_a_valodi_utat_olvassa(korny, vilag):
    (vilag / "link.png").symlink_to(vilag / "kep.png")
    kod, v = utbol(korny, str(vilag / "link.png"))
    assert kod == 201 and v["nev"] == "link.png"


# ================================================================================ olvasási engedély

def test_csatolt_fajl_olvashato_a_ut_es_nev_visszaadva(korny, vilag):
    kod, v = fajl(korny, str(vilag / "szoveg.txt"))
    assert kod == 200 and v["letezik"] is True and v["nev"] == "szoveg.txt" and v["ut"] == str(vilag / "szoveg.txt")
    assert v["fajta"] == "szoveg" and v["szoveg"] == "sima szöveg" and v["csonkolt"] is False
    assert v["meret"] == len("sima szöveg".encode()) and isinstance(v["modositva"], int)
    kod, md = fajl(korny, str(vilag / "jegyzet.md"))
    assert md["fajta"] == "md" and md["szoveg"] == "# Cím\nszöveg ő"


def test_csatolatlan_ut_403(korny, vilag):
    for ut in (vilag / "titok.txt", vilag / "mappa2" / "x.txt", Path("/etc/passwd"), Path("/"), vilag, vilag / "kulso" / "kulso.txt"):
        for nyers in (False, True):
            kod, v = fajl(korny, str(ut), nyers=nyers)
            assert kod == 403 and "TITOK" not in str(v) and "root:" not in str(v), (ut, nyers)
        assert mappa_lista(korny, str(ut))[0] == 403, ut


def test_a_fajl_link_csak_azt_az_egy_fajlt_engedi(korny, vilag):
    assert fajl(korny, str(vilag / "szoveg.txt"))[0] == 200
    assert fajl(korny, str(vilag / "titok.txt"))[0] == 403                           # a szomszéd fájl nem
    assert mappa_lista(korny, str(vilag))[0] == 403                                   # a szülőmappa sem
    kod, v = mappa_lista(korny, str(vilag / "szoveg.txt"))                            # engedélyezett út, de nem mappa
    assert kod == 400


def test_masik_tabla_linkje_nem_enged(korny, vilag):
    assert fajl(korny, str(vilag / "titok.txt"), tabla="fo")[0] == 403
    kod, v = fajl(korny, str(vilag / "titok.txt"), tabla="masik")
    assert kod == 200 and v["szoveg"] == "CSATOLATLAN TITOK"                         # a saját tábláján csatolva van
    assert fajl(korny, str(vilag / "szoveg.txt"), tabla="masik")[0] == 403           # és fordítva


def test_nem_letezo_tabla_403_rossz_nev_es_hianyzo_parameter_400(korny, vilag):
    assert fajl(korny, str(vilag / "szoveg.txt"), tabla="nincs-ilyen")[0] == 403
    for tabla in ("NAGY", "../fo", "", "a b", "a/b"):
        assert fajl(korny, str(vilag / "szoveg.txt"), tabla=tabla)[0] == 400, tabla
    assert hiv(korny, "GET", "/fajl", kerdes(ut=str(vilag / "szoveg.txt")))[0] == 400
    assert hiv(korny, "GET", "/fajl", kerdes(tabla="fo"))[0] == 400
    assert hiv(korny, "GET", "/fajl")[0] == 400 and hiv(korny, "GET", "/mappa")[0] == 400
    for ut in ("relativ/ut", "", "~/x", "./x", "szoveg.txt"):
        assert fajl(korny, ut)[0] == 400, ut
    assert fajl(korny, "/tmp/a\x00b")[0] == 400 and fajl(korny, "/" + "a" * 2001)[0] == 400


def test_pont_pont_kitores_403(korny, vilag):
    m = vilag / "mappa"
    for ut in (f"{m}/../titok.txt", f"{m}/alk/../../titok.txt", f"{m}/alk/mely/../../../titok.txt", f"{m}/../mappa2/x.txt",
               f"{vilag}/mappa/../kulso/kulso.txt", f"{vilag}//mappa//..//titok.txt"):
        assert fajl(korny, ut)[0] == 403, ut
    assert fajl(korny, f"{m}/alk/../alma.txt")[0] == 200                              # a mappán belül maradó `..` jó


def test_elotag_csapda_mappa2_nem_a_mappa_alatt(korny, vilag):
    assert fajl(korny, str(vilag / "mappa2" / "x.txt"))[0] == 403
    assert mappa_lista(korny, str(vilag / "mappa2"))[0] == 403
    assert not csatolmany._benne_van(str(vilag / "mappa2"), str(vilag / "mappa"))
    assert csatolmany._benne_van(str(vilag / "mappa" / "alk"), str(vilag / "mappa")) and csatolmany._benne_van("/a", "/a")
    assert csatolmany._benne_van("/akarmi", "/") and not csatolmany._benne_van("/a/bc", "/a/b")


def test_symlink_kifele_403_realpath(korny, vilag):
    m = vilag / "mappa"
    kod, v = fajl(korny, str(m / "ki-fajl"))
    assert kod == 403 and "TITOK" not in str(v)
    assert fajl(korny, str(m / "ki-fajl"), nyers=True)[0] == 403
    assert mappa_lista(korny, str(m / "ki-mappa"))[0] == 403
    assert fajl(korny, str(m / "ki-mappa" / "kulso.txt"))[0] == 403
    assert mappa_lista(korny, str(m))[0] == 200                                       # a lista maga megvan (a symlink neve látszik)


def test_symlink_befele_a_mappan_belul_jo(korny, vilag):
    kod, v = fajl(korny, str(vilag / "mappa" / "be-fajl"))
    assert kod == 200 and v["szoveg"] == "alma"


def test_symlinkelt_fajl_link_a_cel_valodi_utjat_engedi(korny, vilag):
    (vilag / "linkelt.txt").symlink_to(vilag / "titok.txt")
    tarolo.ir(korny.mappa, "harmadik", tabla_linkekkel([("fajl", str(vilag / "linkelt.txt"))], "H"), None)
    assert fajl(korny, str(vilag / "titok.txt"), tabla="harmadik")[0] == 200       # a link célja = a valódi út
    assert fajl(korny, str(vilag / "linkelt.txt"), tabla="harmadik")[0] == 200
    assert fajl(korny, str(vilag / "szoveg.txt"), tabla="harmadik")[0] == 403


def test_a_csatolt_mappa_es_alatta_minden_olvashato(korny, vilag):
    kod, v = mappa_lista(korny, str(vilag / "mappa"))
    assert kod == 200 and v["ut"] == str(vilag / "mappa") and v["csonkolt"] is False
    nevek = [e["nev"] for e in v["elemek"]]
    assert nevek == ["alk", "ki-mappa", "alma.txt", "be-fajl", "ki-fajl"]            # mappák elöl, azon belül név szerint
    assert ".rejtett" not in nevek                                                    # a ponttal kezdődő kimarad
    assert set(v["elemek"][0]) == {"nev", "fajta", "meret", "modositva"} and v["elemek"][0]["meret"] == 0
    alma = next(e for e in v["elemek"] if e["nev"] == "alma.txt")
    assert alma["meret"] == 4 and isinstance(alma["modositva"], int)
    assert mappa_lista(korny, str(vilag / "mappa" / "alk"))[0] == 200
    assert mappa_lista(korny, str(vilag / "mappa" / "alk" / "mely"))[1]["elemek"][0]["nev"] == "m.txt"
    assert fajl(korny, str(vilag / "mappa" / "alk" / "mely" / "m.txt"))[1]["szoveg"] == "mély"


def test_a_mappa_listaja_legfeljebb_500_elem(korny, vilag):
    for i in range(520):
        (vilag / "mappa" / f"f{i:04d}.txt").write_text("x", encoding="utf-8")
    kod, v = mappa_lista(korny, str(vilag / "mappa"))
    assert kod == 200 and len(v["elemek"]) == 500 and v["csonkolt"] is True
    assert v["elemek"][0]["fajta"] == "mappa"                                         # a mappák a csonkolás ELŐTT is elöl vannak


def test_mappa_hianyzo_404_es_konyvtar_fajlkent(korny, vilag):
    assert mappa_lista(korny, str(vilag / "mappa" / "nincs"))[0] == 404
    kod, v = fajl(korny, str(vilag / "mappa" / "nincs.txt"))
    assert kod == 200 and v["letezik"] is False and v["meret"] is None and v["modositva"] is None and "szoveg" not in v
    assert fajl(korny, str(vilag / "mappa" / "nincs.txt"), nyers=True)[0] == 404
    kod, v = fajl(korny, str(vilag / "mappa"))                                        # könyvtár fájlként
    assert kod == 200 and v["letezik"] is True and v["fajta"] == "egyeb" and "szoveg" not in v
    assert fajl(korny, str(vilag / "mappa"), nyers=True)[0] == 415


def test_fifo_es_eszkozfajl_nem_olvasodik_es_nem_akad_el(korny, vilag):
    os.mkfifo(vilag / "mappa" / "cso")
    kod, v = idokorlattal(lambda: fajl(korny, str(vilag / "mappa" / "cso")))
    assert kod == 200 and v["letezik"] is True and v["fajta"] == "egyeb" and "szoveg" not in v
    assert idokorlattal(lambda: fajl(korny, str(vilag / "mappa" / "cso"), nyers=True))[0] == 415
    tarolo.ir(korny.mappa, "eszkoz", tabla_linkekkel([("fajl", "/dev/zero"), ("fajl", str(vilag / "mappa" / "cso"))], "E"), None)
    for ut in ("/dev/zero", str(vilag / "mappa" / "cso")):
        kod, v = idokorlattal(lambda: fajl(korny, ut, tabla="eszkoz"))
        assert kod == 200 and v["fajta"] == "egyeb" and "szoveg" not in v, ut
        assert idokorlattal(lambda: fajl(korny, ut, tabla="eszkoz", nyers=True))[0] == 415, ut


def test_szoveg_egy_megabajt_folott_csonkolt(korny, vilag):
    hatar = vilag / "mappa" / "hatar.txt"
    hatar.write_bytes(b"a" * 1_000_000)
    kod, v = fajl(korny, str(hatar))
    assert v["csonkolt"] is False and len(v["szoveg"]) == 1_000_000 and v["meret"] == 1_000_000
    nagy = vilag / "mappa" / "nagy.txt"
    nagy.write_bytes(b"a" * 1_500_000)
    kod, v = fajl(korny, str(nagy))
    assert kod == 200 and v["csonkolt"] is True and len(v["szoveg"]) == 1_000_000 and v["meret"] == 1_500_000
    ekezetes = vilag / "mappa" / "ekezetes.txt"
    ekezetes.write_text("é" * 700_000, encoding="utf-8")                              # 1,4 MB, kétbájtos karakterek
    kod, v = fajl(korny, str(ekezetes))
    assert v["csonkolt"] is True and 499_999 <= len(v["szoveg"]) <= 500_000 and v["szoveg"].startswith("éé")
    ures = vilag / "mappa" / "ures.txt"
    ures.write_bytes(b"")
    assert fajl(korny, str(ures))[1]["szoveg"] == "" and fajl(korny, str(ures))[1]["fajta"] == "szoveg"


def test_binaris_hibas_utf8_es_a_fajta_a_tartalombol(korny, vilag):
    m = vilag / "mappa"
    (m / "bin.dat").write_bytes(b"abc\x00def" * 100)
    (m / "hibas.txt").write_bytes(b"abc\xffdef")
    (m / "nem-kep.png").write_text("ez csak szöveg", encoding="utf-8")
    (m / "kep.txt").write_bytes(PNG)
    (m / "irat.md").write_bytes(b"\x00\x01\x02")
    (m / "doku.markdown").write_text("# x", encoding="utf-8")
    (m / "veletlen.dat").write_bytes(bytes(range(128, 256)) * 4)                      # nincs NUL, de nem szöveg
    kod, v = fajl(korny, str(m / "bin.dat"))
    assert v["fajta"] == "egyeb" and "szoveg" not in v and v["meret"] == 700
    kod, v = fajl(korny, str(m / "hibas.txt"))
    assert v["fajta"] == "szoveg" and v["szoveg"] == "abc�def"                  # hibás bájt → csere-karakter
    assert fajl(korny, str(m / "nem-kep.png"))[1]["fajta"] == "szoveg"                # a kiterjesztés nem dönt
    kod, v = fajl(korny, str(m / "kep.txt"))
    assert v["fajta"] == "kep" and "szoveg" not in v
    assert fajl(korny, str(m / "veletlen.dat"))[1]["fajta"] == "egyeb"
    assert fajl(korny, str(m / "irat.md"))[1]["fajta"] == "egyeb"                     # .md, de bináris
    assert fajl(korny, str(m / "doku.markdown"))[1]["fajta"] == "md"
    kod, v = fajl(korny, str(vilag / "kep.png"))
    assert v["fajta"] == "kep" and v["meret"] == len(PNG)


def test_nyers_csak_kep_a_negy_fajtabol(korny, vilag):
    m = vilag / "mappa"
    for nev, bajtok, tipus in (("a.png", PNG, "image/png"), ("b.jpg", JPG, "image/jpeg"), ("c.gif", GIF, "image/gif"),
                               ("d.webp", WEBP, "image/webp"), ("hazudik.txt", PNG, "image/png")):
        (m / nev).write_bytes(bajtok)
        kod, v = fajl(korny, str(m / nev), nyers=True, fejlecek=SAME)
        assert kod == 200 and isinstance(v, Nyers) and v.bajtok == bajtok and v.tipus == tipus, nev
        assert v.fejlecek["Content-Security-Policy"] == "default-src 'none'; sandbox; frame-ancestors 'none'"
        assert v.fejlecek["X-Content-Type-Options"] == "nosniff" and v.fejlecek["Cache-Control"] == "no-store"
    (m / "oldal.html").write_text("<script>alert(1)</script>", encoding="utf-8")
    (m / "rajz.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    (m / "hamis.png").write_text("nem kép", encoding="utf-8")
    for nev in ("oldal.html", "rajz.svg", "hamis.png"):
        assert fajl(korny, str(m / nev), nyers=True)[0] == 415, nev
    assert fajl(korny, str(vilag / "jegyzet.md"), nyers=True)[0] == 415
    nagy = m / "nagy.png"
    nagy.write_bytes(PNG + b"\x00" * (csatolmany.MAX_KEP - len(PNG) + 1))
    assert fajl(korny, str(nagy), nyers=True)[0] == 415                                # 20 MB fölött
    hatar = m / "hatar.png"
    hatar.write_bytes(PNG + b"\x00" * (csatolmany.MAX_KEP - len(PNG)))
    assert fajl(korny, str(hatar), nyers=True)[0] == 200


def test_sec_fetch_site_a_fajl_nyers_es_mappa_veglepontokon(korny, vilag):
    keres = ((lambda f: fajl(korny, str(vilag / "szoveg.txt"), fejlecek=f)),
             (lambda f: fajl(korny, str(vilag / "kep.png"), nyers=True, fejlecek=f)),
             (lambda f: mappa_lista(korny, str(vilag / "mappa"), fejlecek=f)))
    for hivas in keres:
        for ertek in ("cross-site", "same-site", "none", "valami"):
            kod, v = hivas({"Sec-Fetch-Site": ertek})
            assert kod == 403 and "hiba" in v, ertek
        assert hivas({"Sec-Fetch-Site": "same-origin"})[0] == 200
        assert hivas({})[0] == 200 and hivas(None)[0] == 200
    assert fajl(korny, str(vilag / "titok.txt"), fejlecek={"Sec-Fetch-Site": "same-origin"})[0] == 403    # az engedély is él


def test_hibas_tabla_fajl_500_a_hivo_hibaja_nem_titok(korny, vilag):
    (korny.mappa / "tablak" / "serult.json").write_text("{nem json", encoding="utf-8")
    kod, v = fajl(korny, str(vilag / "szoveg.txt"), tabla="serult")
    assert kod == 500


def test_a_mappa_link_gyoker_mindent_engedne_de_csak_a_sajat_linkre(korny, vilag):
    tarolo.ir(korny.mappa, "gyoker", tabla_linkekkel([("mappa", "/")], "G"), None)
    assert fajl(korny, str(vilag / "titok.txt"), tabla="gyoker")[0] == 200            # a tulajdonos kifejezett linkje
    assert fajl(korny, str(vilag / "titok.txt"), tabla="fo")[0] == 403                # más tábla ettől nem kap engedélyt


def test_csak_a_fajl_es_mappa_tipusu_link_ad_engedelyt(korny, vilag):
    tarolo.ir(korny.mappa, "web", tabla_linkekkel([("web", "https://example.com/" + str(vilag / "titok.txt")),
                                                    ("drive-mappa", "https://drive.google.com/x")], "W"), None)
    assert fajl(korny, str(vilag / "titok.txt"), tabla="web")[0] == 403


def test_a_tabla_olvasasa_nem_modositja_semmit(korny, vilag):
    elotte = tarolo.aktualis_verzio(korny.mappa, "fo")
    fajl(korny, str(vilag / "szoveg.txt"))
    mappa_lista(korny, str(vilag / "mappa"))
    assert tarolo.aktualis_verzio(korny.mappa, "fo") == elotte
    assert not (korny.mappa / "csatolmanyok").exists()
