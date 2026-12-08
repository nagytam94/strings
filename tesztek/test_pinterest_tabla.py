"""Strings 3, Pinterest-tábla: felismerés (ország-aldomain, foglalt szavak, pin ≠ tábla), a lekérés-lánc
(pidgets JSON → oEmbed → név a címből) hamis lekérővel, a kép csak `pinimg.com`. Hálózat nincs."""
from __future__ import annotations

import json
from urllib import parse

import pytest

from redstring import linkek, muveletek, tarolo
from redstring.api import Kornyezet, kezel
from redstring.linkek import felismer, pinterest_tabla_adat

PIDGETS = "https://widgets.pinterest.com/v3/pidgets/boards/pinterest/official-news/pins/"
OEMBED = "https://www.pinterest.com/oembed.json?url=" + parse.quote("https://www.pinterest.com/pinterest/official-news/", safe="")
KEP = "https://i.pinimg.com/236x/32/68/65/3268658fe7973644e6e6e5be15266517.jpg"
KEP564 = "https://i.pinimg.com/564x/dc/59/c7/dc59c78056607f0250deb7611d387731.jpg"
BEAGYAZ = "https://assets.pinterest.com/ext/embed.html?grid=pinterest/official-news/"


@pytest.fixture(autouse=True)
def tiszta_gyorsitotar():
    linkek._gyorsitotar.clear()
    yield
    linkek._gyorsitotar.clear()


def pidgets_json(**kv) -> bytes:
    adat = {"status": "success", "code": 0, "message": "ok", "endpoint_name": "v3_pidget_get_board_pins",
            "data": {"board": {"name": "Official news", "pin_count": 50, "url": "/pinterest/official-news/",
                               "image_thumbnail_url": "https://i.pinimg.com/upload/123_board_thumbnail_x.jpg"},
                     "pins": [{"id": "1", "images": {"236x": {"url": KEP, "width": 236, "height": 400},
                                                     "564x": {"url": KEP564}}},
                              {"id": "2", "images": {"236x": {"url": "https://i.pinimg.com/236x/aa/bb.jpg"}}}]}}
    adat["data"].update(kv)
    return json.dumps(adat).encode()


class Leker:
    """Hamis lekérő: URL → bájtok | kivétel. Rögzíti a hívásokat (url, időkorlát)."""

    def __init__(self, **valaszok):
        self.valaszok = {}
        for url, v in valaszok.items():
            self.valaszok[url] = v
        self.hivasok: list = []

    def tegyen(self, url, valasz):
        self.valaszok[url] = valasz
        return self

    def __call__(self, url, idokorlat):
        self.hivasok.append((url, idokorlat))
        v = self.valaszok.get(url, OSError("nincs háló"))
        if isinstance(v, BaseException):
            raise v
        return v


# =========================================================================================== felismerés

@pytest.mark.parametrize("url,azon", [
    ("https://www.pinterest.com/pinterest/official-news/", "pinterest/official-news"),
    ("https://www.pinterest.com/pinterest/official-news", "pinterest/official-news"),
    ("https://pinterest.com/valaki/tabla-neve/", "valaki/tabla-neve"),
    ("https://hu.pinterest.com/valaki/tabla-neve/", "valaki/tabla-neve"),
    ("https://www.pinterest.co.uk/valaki/tabla/", "valaki/tabla"),
    ("https://www.pinterest.com.au/valaki/tabla/", "valaki/tabla"),
    ("https://de.pinterest.com/valaki/tabla/?utm_source=x&a=b#f", "valaki/tabla"),
    ("https://www.pinterest.fr/valaki/tabla/", "valaki/tabla"),
    ("https://WWW.PINTEREST.COM/Valaki/Tabla/", "Valaki/Tabla"),
    ("https://www.pinterest.com/user_1.x-y/b%C3%BAtor-%C3%B6tletek/", "user_1.x-y/b%C3%BAtor-%C3%B6tletek"),
])
def test_tabla_felismeres(url, azon):
    f = felismer(url)
    assert f["tipus"] == "pinterest-tabla" and f["azon"] == azon
    felh, tabla = azon.split("/")
    assert f["beagyaz"] == f"{BEAGYAZ.split('grid=')[0]}grid={azon}/" and f["kep"] is None
    assert f["cim"] == linkek.tabla_nev_cimbol(azon) and f["cim"]


def test_a_tabla_cime_a_nevbol_halozat_nelkul():
    assert felismer("https://www.pinterest.com/valaki/b%C3%BAtor-%C3%B6tletek/")["cim"] == "bútor ötletek"
    assert felismer("https://www.pinterest.com/pinterest/official-news/")["cim"] == "official news"
    assert linkek.tabla_nev_cimbol("a/---") == "a/---"                       # üres név: a teljes azonosító


@pytest.mark.parametrize("foglalt", ["pin", "search", "ideas", "today", "business", "explore", "_saved", "_x", "PIN", "Search"])
def test_foglalt_szavak_nem_felhasznalok(foglalt):
    f = felismer(f"https://www.pinterest.com/{foglalt}/valami/")
    assert f["tipus"] == "web" and f["azon"] is None


@pytest.mark.parametrize("url", [
    "https://www.pinterest.com/pin/99360735500167749/",                       # pin ≠ tábla
    "https://www.pinterest.com/pin/abc/", "https://www.pinterest.com/pin/123/extra/",
    "https://www.pinterest.com/search/pins/?q=x", "https://www.pinterest.com/ideas/valami/", "https://www.pinterest.com/today/x/",
    "https://www.pinterest.com/", "https://www.pinterest.com/valaki/",                  # egy szakasz: profil
    "https://www.pinterest.com/valaki/tabla/szekcio/", "https://www.pinterest.com/valaki/tabla/szekcio/12/",   # három+
    "https://www.pinterest.com/valaki/_saved/", "https://www.pinterest.com/valaki/_created/",
    "https://www.pinterest.com/valaki/pins/", "https://www.pinterest.com/valaki/boards/",
    "https://www.pinterest.com/valaki/followers/", "https://www.pinterest.com/valaki/following/",
    "http://www.pinterest.com/valaki/tabla/",                                          # nem https
    "https://pinterest.evil.com/valaki/tabla/", "https://evilpinterest.com/valaki/tabla/",
    "https://pinterest.com.evil.com/valaki/tabla/", "https://www.pinterest.evil.co.uk/valaki/tabla/",
    "https://user@www.pinterest.com/valaki/tabla/", "https://www.pinterest.com:8443/valaki/tabla/",
    "https://evil.com/pinterest.com/valaki/tabla/", "https://pin.it/valaki/tabla/",
    "https://www.pinterest.com/va laki/tabla/", "https://www.pinterest.com/valaki/ta<bla/",
    "https://www.pinterest.com/" + "a" * 61 + "/tabla/", "https://www.pinterest.com/valaki/" + "b" * 121 + "/",
])
def test_nem_tabla_marad_a_regi_besorolas(url):
    try:
        f = felismer(url)
    except linkek.LinkHiba:                                                    # a szóközös link eleve hiba
        return
    assert f["tipus"] != "pinterest-tabla", url


def test_a_pin_felismeres_valtozatlan_a_tabla_mellett():
    assert felismer("https://www.pinterest.com/pin/99360735500167749/")["tipus"] == "pinterest"
    assert felismer("https://pin.it/4xyZaBc")["tipus"] == "pinterest"


def test_a_felismert_azon_atmegy_a_tarolo_ellenorzesen():
    for url in ("https://hu.pinterest.com/pinterest/official-news/", "https://www.pinterest.com/u/b%C3%BAtor/"):
        leiro = muveletek.csatolmany_keszit(None, "fo", url)
        assert leiro["tipus"] == "pinterest-tabla" and leiro["azon"]
        t = tarolo.ures_tabla("T")
        uj, _ = muveletek.kartya_hozzaad(t, "K", linkek=[url])
        lk = uj["kartyak"][0]["linkek"][0]
        assert lk["tipus"] == "pinterest-tabla" and lk["url"] == url and lk["azon"] == leiro["azon"]


# ======================================================================================== lekérés-lánc

def test_elso_ag_pidgets_nev_es_az_elso_kep():
    leker = Leker(**{PIDGETS: pidgets_json()})
    adat = pinterest_tabla_adat("pinterest/official-news", leker=leker, idokorlat=2.5)
    assert adat == {"cim": "Official news", "kep": KEP}
    assert leker.hivasok == [(PIDGETS, 2.5)]                                   # csak a saját építésű cím, az időkorláttal


def test_pidgets_kepe_masik_meretbol_ha_nincs_236x():
    adat = json.loads(pidgets_json())
    adat["data"]["pins"][0]["images"] = {"564x": {"url": KEP564}}
    leker = Leker(**{PIDGETS: json.dumps(adat).encode()})
    assert pinterest_tabla_adat("pinterest/official-news", leker=leker)["kep"] == KEP564


def test_pidgets_idegen_hosztu_kepet_nem_fogad_el():
    adat = json.loads(pidgets_json())
    adat["data"]["pins"] = [{"images": {"236x": {"url": "https://evil.example/x.jpg"}}},
                            {"images": {"236x": {"url": "http://i.pinimg.com/236x/x.jpg"}}},
                            {"images": {"236x": {"url": "https://pinimg.com.evil.com/x.jpg"}}}]
    leker = Leker(**{PIDGETS: json.dumps(adat).encode()})
    a = pinterest_tabla_adat("pinterest/official-news", leker=leker)
    assert a["cim"] == "Official news" and a["kep"] == adat["data"]["board"]["image_thumbnail_url"]   # a tábla bélyegképe (pinimg)
    adat["data"]["board"]["image_thumbnail_url"] = "https://evil.example/t.jpg"
    linkek._gyorsitotar.clear()
    a = pinterest_tabla_adat("pinterest/official-news", leker=Leker(**{PIDGETS: json.dumps(adat).encode()}))
    assert a == {"cim": "Official news", "kep": None}                          # idegen kép sehonnan: csak a név


@pytest.mark.parametrize("rossz", [
    OSError("nincs háló"), TimeoutError("lassú"), b"nem json", b"[1, 2]", b"{}", b"", b"\xff\xfe",
    json.dumps({"status": "failure", "data": {"board": {"name": "X"}}}).encode(),
    json.dumps({"status": "success", "data": "szöveg"}).encode(),
    json.dumps({"status": "success", "data": {"board": {}, "pins": []}}).encode(),
    json.dumps({"status": "success", "data": {"board": {"name": "  "}, "pins": "x"}}).encode(),
    b"x" * (linkek.MAX_TABLA_VALASZ + 1), "szöveg-nem-bájt",
])
def test_masodik_ag_oembed_ha_a_pidgets_nem_megy(rossz):
    leker = Leker(**{PIDGETS: rossz, OEMBED: json.dumps({"title": "Official news", "author_name": "Pinterest",
                                                          "html": "<iframe>"}).encode()})
    assert pinterest_tabla_adat("pinterest/official-news", leker=leker) == {"cim": "Official news", "kep": None}
    assert [u for u, _ in leker.hivasok] == [PIDGETS, OEMBED]


def test_harmadik_ag_egyik_sem_megy_none_es_az_api_a_tabla_nevet_adja(tmp_path):
    leker = Leker()                                                            # minden hívás OSError
    assert pinterest_tabla_adat("pinterest/official-news", leker=leker) is None
    assert [u for u, _ in leker.hivasok] == [PIDGETS, OEMBED]
    linkek._gyorsitotar.clear()
    korny = Kornyezet(tmp_path / "adat", link_leker=Leker())
    kod, v = kezel(korny, "GET", "/link", "url=" + parse.quote("https://www.pinterest.com/valaki/b%C3%BAtor-%C3%B6tletek/", safe=""))
    assert kod == 200 and v == {"tipus": "pinterest-tabla", "azon": "valaki/b%C3%BAtor-%C3%B6tletek", "cim": "bútor ötletek",
                                "kep": None, "beagyaz": "https://assets.pinterest.com/ext/embed.html?grid=valaki/b%C3%BAtor-%C3%B6tletek/"}


def test_oembed_cim_nelkul_nincs_adat():
    leker = Leker(**{OEMBED: json.dumps({"type": "rich"}).encode()})
    assert pinterest_tabla_adat("pinterest/official-news", leker=leker) is None


def test_api_link_a_lanc_eredmenyevel(tmp_path):
    leker = Leker(**{PIDGETS: pidgets_json()})
    korny = Kornyezet(tmp_path / "adat", link_leker=leker)
    kod, v = kezel(korny, "GET", "/link", "url=" + parse.quote("https://hu.pinterest.com/pinterest/official-news/?x=1", safe=""))
    assert kod == 200 and v == {"tipus": "pinterest-tabla", "azon": "pinterest/official-news", "cim": "Official news",
                                "kep": KEP, "beagyaz": BEAGYAZ}
    assert [u for u, _ in leker.hivasok] == [PIDGETS]                          # a nyers URL (aldomain, utm) nem megy ki


def test_api_link_oembed_agon_kep_nelkul(tmp_path):
    korny = Kornyezet(tmp_path / "adat", link_leker=Leker(**{OEMBED: json.dumps({"title": "Hírek"}).encode()}))
    kod, v = kezel(korny, "GET", "/link", "url=" + parse.quote("https://www.pinterest.com/pinterest/official-news/", safe=""))
    assert v["cim"] == "Hírek" and v["kep"] is None and v["tipus"] == "pinterest-tabla"


def test_gyorsitotar_siker_orokre_hiba_rovid_ideig():
    leker = Leker(**{PIDGETS: pidgets_json()})
    a = pinterest_tabla_adat("pinterest/official-news", leker=leker)
    a["cim"] = "ELÍRVA"
    assert pinterest_tabla_adat("pinterest/official-news", leker=leker)["cim"] == "Official news" and len(leker.hivasok) == 1
    rossz = Leker()
    assert pinterest_tabla_adat("masik/tabla", leker=rossz) is None and len(rossz.hivasok) == 2
    assert pinterest_tabla_adat("masik/tabla", leker=rossz) is None and len(rossz.hivasok) == 2     # a hibát jegyzi (60 mp)


@pytest.mark.parametrize("azon", [None, 5, "", "csak-egy", "a/b/c", "a/ b", "a/b?x=1", "a/b#f", "a/b\nHost: x", "../x/y",
                                  "a" * 61 + "/b", "a/" + "b" * 121, "a/b/", "https://evil.example/x/y"])
def test_ervenytelen_azonosito_nem_megy_halozatra(azon):
    leker = Leker(**{PIDGETS: pidgets_json()})
    assert pinterest_tabla_adat(azon, leker=leker) is None and leker.hivasok == []


def test_az_alap_lekero_nagyobb_hataru_es_nem_koveti_az_atiranyitast():
    assert linkek.MAX_TABLA_VALASZ > linkek.MAX_VALASZ
    assert linkek._alap_leker_nagy.__defaults__ is None                        # nincs rejtett alapérték
    kezelo = linkek._NincsAtiranyitas()
    assert kezelo.redirect_request(None, None, 302, "x", {}, "https://masik.example/") is None


@pytest.mark.parametrize("azon", ["../etc", "./x", "valaki/..", "valaki/.", "..../tabla"])
def test_csupa_pont_szakasz_nem_lehet_azonosito(azon):
    """A tábla-azonosító a lekérés és a beágyazás ÚTJÁBA kerül: `..` szakasz nem térítheti el (se a sémában, se a lekérőben)."""
    assert not tarolo.PIN_TABLA_AZON_MINTA.fullmatch(azon)
    assert pinterest_tabla_adat(azon, leker=lambda *a, **k: pytest.fail("ilyen azonosítóra nem mehet ki kérés")) is None
    assert tarolo.PIN_TABLA_AZON_MINTA.fullmatch("valaki/tabla.nev") and tarolo.PIN_TABLA_AZON_MINTA.fullmatch("a.b/c")

