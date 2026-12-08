"""A csatolmány-bővítés magja: séma (`fajl` · `kep` · `pinterest` link, tű `meret`), Pinterest-felismerés és oEmbed
(hamis lekérővel), kivonat és Markdown-tükör csatolmány-sorai, `kartya_hozzaad`, `redstring csatol` / `kartya --csatol`,
JSON Canvas export, `/api/link`. Hálózat nincs, a valódi `~/RedString` érintetlen."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from redstring import api, export, linkek, muveletek, tarolo
from redstring.api import ApiHiba, Kornyezet, kezel
from redstring.linkek import LinkHiba, felismer, pinterest_adat
from redstring.tarolo import TablaHiba, ervenyesit

REPO = Path(__file__).resolve().parent.parent
PNG = b"\x89PNG\r\n\x1a\n" + b"png-tartalom" * 4
AZON = "0123456789abcdef.png"
PIN = "https://www.pinterest.com/pin/99360735500167749/"
PIN_KEP = "https://i.pinimg.com/736x/ab/cd/ef/abcdef.jpg"
PIN_OEMBED = "https://www.pinterest.com/oembed.json?url=https%3A%2F%2Fwww.pinterest.com%2Fpin%2F99360735500167749%2F"


def tabla_linkkel(**lk) -> dict:
    t = tarolo.ures_tabla("Csatolmány")
    t["kartyak"] = [{"id": "k-1", "x": 0, "y": 0, "cim": "K", "linkek": [dict({"id": "l-1"}, **lk)]}]
    return t


def link_ki(**lk) -> dict:
    return ervenyesit(tabla_linkkel(**lk))["kartyak"][0]["linkek"][0]


@pytest.fixture(autouse=True)
def tiszta_gyorsitotar():
    linkek._gyorsitotar.clear()
    yield
    linkek._gyorsitotar.clear()


# ======================================================================================== séma

def test_fajl_link_sema():
    assert link_ki(tipus="fajl", url="/Users/x/jegyzet.md", cim="jegyzet.md") == {
        "id": "l-1", "url": "/Users/x/jegyzet.md", "tipus": "fajl", "cim": "jegyzet.md"}
    assert link_ki(tipus="fajl", url="/a")["url"] == "/a"
    # `azon` és `kep` a fajl-nál nincs: a normalizált kimenetből kiesik (a /api/link `azon`-ja az út, ezt nem tároljuk)
    assert link_ki(tipus="fajl", url="/a/b", azon="/a/b", kep="https://x.hu/k.png") == {"id": "l-1", "url": "/a/b", "tipus": "fajl"}
    for rossz in ("relativ/ut", "https://x.hu/a", "~/x", "", "/a\x00b", "/" + "a" * 2000):
        with pytest.raises(TablaHiba):
            ervenyesit(tabla_linkkel(tipus="fajl", url=rossz))


def test_kep_link_sema():
    assert link_ki(tipus="kep", url="csatolmany/" + AZON, azon=AZON) == {
        "id": "l-1", "url": "csatolmany/" + AZON, "tipus": "kep", "azon": AZON}
    assert link_ki(tipus="kep", url="csatolmany/" + AZON, azon=AZON, cim="foto.png")["cim"] == "foto.png"
    rosszak = [
        dict(url="csatolmany/" + AZON),                                               # azon hiányzik
        dict(url="csatolmany/" + AZON, azon=None),
        dict(url="csatolmany/" + AZON, azon="ABCDEF0123456789.png"),                  # nagybetű
        dict(url="csatolmany/" + AZON, azon="0123456789abcdef.svg"),                  # nem a négy kiterjesztés
        dict(url="csatolmany/" + AZON, azon="0123456789abcde.png"),                   # rövid
        dict(url="csatolmany/" + AZON, azon="../0123456789abcdef.png"),
        dict(url="csatolmany/ffffffffffffffff.png", azon=AZON),                       # az url nem az azon
        dict(url="/csatolmany/" + AZON, azon=AZON), dict(url="https://x.hu/" + AZON, azon=AZON),
        dict(url="csatolmany/../" + AZON, azon=AZON), dict(url="csatolmany/" + AZON + "/", azon=AZON),
        dict(url="csatolmany/" + AZON, azon=5),
    ]
    for lk in rosszak:
        with pytest.raises(TablaHiba):
            ervenyesit(tabla_linkkel(tipus="kep", **lk))
    for kiterjesztes in ("png", "jpg", "gif", "webp"):
        azon = f"0123456789abcdef.{kiterjesztes}"
        assert link_ki(tipus="kep", url="csatolmany/" + azon, azon=azon)["azon"] == azon


def test_pinterest_link_sema():
    assert link_ki(tipus="pinterest", url=PIN) == {"id": "l-1", "url": PIN, "tipus": "pinterest"}
    ki = link_ki(tipus="pinterest", url=PIN, azon="99360735500167749", cim="Egy pin", kep=PIN_KEP)
    assert ki == {"id": "l-1", "url": PIN, "tipus": "pinterest", "cim": "Egy pin", "kep": PIN_KEP, "azon": "99360735500167749"}
    assert link_ki(tipus="pinterest", url="https://pin.it/4xyZaBc", azon=None, cim=None, kep=None)["url"] == "https://pin.it/4xyZaBc"
    for lk in (dict(url="http://www.pinterest.com/pin/1/"), dict(url="/pin/1"), dict(url=PIN, azon="12ab"),
               dict(url=PIN, azon="1" * 33), dict(url=PIN, azon=""), dict(url=PIN, kep="http://i.pinimg.com/x.jpg"),
               dict(url=PIN, kep="/x.jpg")):
        with pytest.raises(TablaHiba):
            ervenyesit(tabla_linkkel(tipus="pinterest", **lk))


def test_a_regi_tipusok_valtozatlanok_es_az_ismeretlen_tipus_hiba():
    assert link_ki(tipus="web", url="https://example.com", azon="valami-azon")["azon"] == "valami-azon"
    assert link_ki(tipus="mappa", url="/Users/x", azon="/Users/x")["azon"] == "/Users/x"
    assert link_ki(tipus="youtube", url="https://youtu.be/dQw4w9WgXcQ", kep="https://i.ytimg.com/a.jpg")["kep"]
    with pytest.raises(TablaHiba) as hiba:
        ervenyesit(tabla_linkkel(tipus="video", url="https://x.hu"))
    assert "fajl" in str(hiba.value) and "pinterest" in str(hiba.value)
    with pytest.raises(TablaHiba):
        ervenyesit(tabla_linkkel(tipus="web", url="/csak/ut"))


def test_tu_meret():
    def tu(**kv):
        t = tarolo.ures_tabla("T")
        t["tuk"] = [dict({"id": "t-1", "x": 1, "y": 2}, **kv)]
        return ervenyesit(t)["tuk"][0]

    assert tu() == {"id": "t-1", "x": 1, "y": 2, "cimke": ""}                         # hiánya: nincs `meret` a kimenetben
    assert tu(meret="fo")["meret"] == "fo" and tu(meret="jelzo")["meret"] == "jelzo"
    for rossz in ("nagy", "", "FO", None, 1, True, ["fo"]):
        with pytest.raises(TablaHiba) as hiba:
            tu(meret=rossz)
        assert "tuk[0].meret" in str(hiba.value), rossz


def test_a_regi_tabla_valtozatlanul_ervenyes_es_a_kiiras_azonos():
    regi = tabla_linkkel(tipus="web", url="https://example.com", cim="x")
    regi["tuk"] = [{"id": "t-1", "x": 1, "y": 2, "cimke": "A"}]
    tiszta = ervenyesit(regi)
    assert "meret" not in tiszta["tuk"][0]
    assert ervenyesit(tiszta) == tiszta


# ================================================================================ Pinterest-felismerés

@pytest.mark.parametrize("url,azon", [
    ("https://www.pinterest.com/pin/99360735500167749/", "99360735500167749"),
    ("https://pinterest.com/pin/1", "1"),
    ("https://hu.pinterest.com/pin/123456/", "123456"),
    ("https://www.pinterest.co.uk/pin/777/", "777"),
    ("https://www.pinterest.com.au/pin/777", "777"),
    ("https://de.pinterest.com/pin/42/?utm_source=x#f", "42"),
    ("https://www.pinterest.fr/pin/42/", "42"),
    ("https://WWW.PINTEREST.COM/pin/42/", "42"),
    ("https://pin.it/4xyZaBc", None), ("https://pin.it/AbC-12_", None), ("https://pin.it/abcde/", None),
])
def test_pinterest_felismeres(url, azon):
    f = felismer(url)
    assert f["tipus"] == "pinterest" and f["azon"] == azon and f["cim"] is None and f["kep"] is None


@pytest.mark.parametrize("url", [
    "https://www.pinterest.com/", "https://www.pinterest.com/valaki/", "https://www.pinterest.com/pin/",
    "https://www.pinterest.com/pin/abc/", "https://www.pinterest.com/pin/12ab/", "https://www.pinterest.com/pin/" + "1" * 33 + "/",
    "https://www.pinterest.com/search/pins/?q=x", "https://www.pinterest.com/pin/123/extra/",
    "https://pin.it/", "https://pin.it/a", "https://pin.it/ab/cd", "https://www.pin.it/abcd",
    "http://www.pinterest.com/pin/123/",                                      # nem https → sima web
    "https://pinterest.evil.com/pin/123/", "https://evilpinterest.com/pin/123/", "https://pinterest.com.evil.com/pin/123/",
    "https://www.pinterest.evil.co.uk/pin/123/", "https://notpinterest.com/pin/123/", "https://evil.com/pinterest.com/pin/123/",
    "https://pinterest/pin/123/", "https://www.pinterest.123/pin/123/", "https://x.pin.it/abcd",
    "https://user@www.pinterest.com/pin/123/", "https://www.pinterest.com:8443/pin/123/",
])
def test_nem_pin_vagy_idegen_host_sima_web(url):
    assert felismer(url)["tipus"] == "web", url


def test_a_pinterest_felismeres_nincs_halozaton_es_a_youtube_stb_valtozatlan():
    assert felismer("https://youtu.be/dQw4w9WgXcQ")["tipus"] == "youtube"
    assert felismer("https://drive.google.com/file/d/1AbCdEfGhIjKlMn/view")["tipus"] == "drive-fajl"
    assert felismer("https://example.com/pin/123/")["tipus"] == "web"


# ================================================================================ Pinterest oEmbed

class HamisLeker:
    def __init__(self, valasz=None, hiba=None):
        self.valasz, self.hiba, self.hivasok = valasz, hiba, []

    def __call__(self, url, idokorlat):
        self.hivasok.append((url, idokorlat))
        if self.hiba is not None:
            raise self.hiba
        return self.valasz


def pin_json(**kv) -> bytes:
    return json.dumps(dict({"title": "Egy szép pin", "author_name": "Valaki", "thumbnail_url": PIN_KEP}, **kv)).encode()


def test_pinterest_adat_sikeres_lekeres_a_sajat_epitesu_cimre_es_gyorsitotar():
    leker = HamisLeker(pin_json())
    adat = pinterest_adat("https://hu.pinterest.com/pin/99360735500167749/?utm_source=x", leker=leker, idokorlat=2.5)
    assert adat == {"cim": "Egy szép pin", "szerzo": "Valaki", "kep": PIN_KEP}
    assert leker.hivasok == [(PIN_OEMBED, 2.5)]              # a kanonikus link épül: a nyers URL (utm, aldomain) nem megy ki
    assert pinterest_adat(PIN, leker=leker)["cim"] == "Egy szép pin" and len(leker.hivasok) == 1       # gyorsítótár
    v = pinterest_adat(PIN, leker=leker)
    v["cim"] = "ELÍRVA"
    assert pinterest_adat(PIN, leker=leker)["cim"] == "Egy szép pin"


def test_pinterest_rovid_link_kanonikus_kerese():
    leker = HamisLeker(pin_json())
    assert pinterest_adat("https://pin.it/4xyZaBc", leker=leker)["cim"] == "Egy szép pin"
    assert leker.hivasok[0][0] == "https://www.pinterest.com/oembed.json?url=https%3A%2F%2Fpin.it%2F4xyZaBc"


@pytest.mark.parametrize("url", ["https://example.com/pin/123/", "https://www.pinterest.com/", "nem link", None, 5,
                                 "javascript:alert(1)", "https://pinterest.evil.com/pin/1/"])
def test_pinterest_adat_nem_pin_none_es_nincs_halozat(url):
    leker = HamisLeker(pin_json())
    assert pinterest_adat(url, leker=leker) is None and leker.hivasok == []


@pytest.mark.parametrize("hiba", [OSError("hálózat"), TimeoutError("lassú"), ConnectionResetError(), ValueError("x"),
                                  TypeError("y"), KeyError("z")])
def test_pinterest_adat_hiba_es_idotullepes_none(hiba):
    assert pinterest_adat(PIN, leker=HamisLeker(hiba=hiba)) is None


@pytest.mark.parametrize("valasz", [b"nem json", b"\xff\xfe", b"[1, 2]", b"null", b"{}", b'{"title": "  "}',
                                    b"x" * 200_001, "szöveg, nem bájt", None])
def test_pinterest_adat_ertelmezhetetlen_valasz_none(valasz):
    assert pinterest_adat(PIN, leker=HamisLeker(valasz)) is None


def test_a_kep_hoszt_szurese_csak_https_pinimg():
    for jo in ("https://i.pinimg.com/a.jpg", "https://pinimg.com/a.jpg", "https://s.pinimg.com/x/y.png"):
        assert linkek.pin_kep_rendben(jo), jo
    for rossz in ("http://i.pinimg.com/a.jpg", "https://evil.com/a.jpg", "https://pinimg.com.evil.com/a.jpg",
                  "https://evilpinimg.com/a.jpg", "https://evil.com/pinimg.com/a.jpg", "//i.pinimg.com/a.jpg", "javascript:x",
                  "https://i.pinimg.com@evil.com/a.jpg", "https://", None, 5, "https://i.pinimg.com/" + "a" * 2000):
        assert not linkek.pin_kep_rendben(rossz), rossz
    r = pinterest_adat(PIN, leker=HamisLeker(pin_json(thumbnail_url="https://evil.com/x.jpg")))
    assert r == {"cim": "Egy szép pin", "szerzo": "Valaki", "kep": None}               # a cím marad, az idegen kép nem
    linkek._gyorsitotar.clear()
    assert pinterest_adat(PIN, leker=HamisLeker(pin_json(title="", thumbnail_url="https://evil.com/x.jpg"))) is None
    linkek._gyorsitotar.clear()
    assert len(pinterest_adat(PIN, leker=HamisLeker(pin_json(title="x" * 400)))["cim"]) == 300


def test_pinterest_hibajegyzes_60_masodpercig():
    leker = HamisLeker(hiba=OSError("le"))
    assert pinterest_adat(PIN, leker=leker) is None and pinterest_adat(PIN, leker=leker) is None
    assert len(leker.hivasok) == 1                                                       # a hibát jegyzi


# ================================================================================ /api/link

@pytest.fixture
def korny(tmp_path):
    k = Kornyezet(tmp_path / "adat")
    tarolo.biztosit_alap(k.mappa)
    return k


def link_hiv(korny, url):
    from urllib import parse
    return kezel(korny, "GET", "/link", "url=" + parse.quote(url, safe=""))


def test_api_link_pinterest_cimmel_es_kepnel(tmp_path):
    leker = HamisLeker(pin_json())
    korny = Kornyezet(tmp_path / "adat", link_leker=leker)
    kod, v = link_hiv(korny, PIN)
    assert kod == 200 and v == {"tipus": "pinterest", "azon": "99360735500167749", "cim": "Egy szép pin", "kep": PIN_KEP,
                                "beagyaz": None}
    assert leker.hivasok[0][0] == PIN_OEMBED


def test_api_link_pinterest_lekeres_nelkul_is_pinterest(tmp_path):
    korny = Kornyezet(tmp_path / "adat", link_leker=HamisLeker(hiba=OSError("nincs háló")))
    kod, v = link_hiv(korny, "https://pin.it/4xyZaBc")
    assert kod == 200 and v["tipus"] == "pinterest" and v["cim"] is None and v["kep"] is None


def test_api_link_nem_pin_nem_tabla_pinterest_oldal_sima_web_es_nincs_lekeres(tmp_path):
    leker = HamisLeker(pin_json())
    korny = Kornyezet(tmp_path / "adat", link_leker=leker)
    kod, v = link_hiv(korny, "https://www.pinterest.com/valaki/")
    assert v["tipus"] == "web" and leker.hivasok == []


def test_api_link_helyi_ut_fajl_vagy_mappa(korny, tmp_path):
    f = tmp_path / "jegyzet.md"
    f.write_text("x", encoding="utf-8")
    kod, v = link_hiv(korny, str(f))
    assert kod == 200 and v["tipus"] == "fajl" and v["azon"] == str(f) and v["cim"] == "jegyzet.md" and v["kep"] is None
    kod, v = link_hiv(korny, str(tmp_path))
    assert v["tipus"] == "mappa" and v["azon"] == str(tmp_path)
    assert link_hiv(korny, "/nincs/ilyen/ut")[1]["tipus"] == "mappa"                    # nem létező: mint eddig
    assert link_hiv(korny, "file://" + str(f))[1]["tipus"] == "fajl"
    (tmp_path / "a b.txt").write_text("x", encoding="utf-8")
    kod, v = link_hiv(korny, str(tmp_path / "a b.txt"))                                  # szóközös helyi út is jó
    assert kod == 200 and v["tipus"] == "fajl" and v["cim"] == "a b.txt"
    with pytest.raises(ApiHiba):
        link_hiv(korny, "/tmp/a\nb")                                                      # vezérlőkarakter nem
    with pytest.raises(ApiHiba):
        link_hiv(korny, "https://example.com/a b")                                         # a web-linkben továbbra sem


# ============================================================ kivonat · tükör · kartya_hozzaad · export

def csatolmanyos_tabla() -> dict:
    t = tarolo.ures_tabla("Csatolmányok")
    t["kartyak"] = [{"id": "k-1", "x": 0, "y": 0, "cim": "Ötletek", "linkek": [
        {"id": "l-1", "tipus": "fajl", "url": "/Users/x/jegyzet.md", "cim": "jegyzet.md"},
        {"id": "l-2", "tipus": "fajl", "url": "/Users/x/nev nelkul.txt"},
        {"id": "l-3", "tipus": "kep", "url": "csatolmany/" + AZON, "azon": AZON, "cim": "foto.png"},
        {"id": "l-4", "tipus": "kep", "url": "csatolmany/" + "f" * 16 + ".jpg", "azon": "f" * 16 + ".jpg"},
        {"id": "l-5", "tipus": "mappa", "url": "/Users/x/Munka"},
        {"id": "l-6", "tipus": "pinterest", "url": PIN, "cim": "Egy szép pin", "azon": "99360735500167749"},
        {"id": "l-7", "tipus": "pinterest", "url": "https://pin.it/4xyZaBc"},
    ]}]
    t["tuk"] = [{"id": "t-1", "x": 0, "y": 0, "cimke": "FŐ", "meret": "fo"}, {"id": "t-2", "x": 1, "y": 1, "cimke": "kicsi", "meret": "jelzo"},
                {"id": "t-3", "x": 2, "y": 2, "cimke": "sima"}]
    return ervenyesit(t)


def test_kivonat_csatolmany_sorai_utvonallal(tmp_path):
    kep_alap = tmp_path / "adat" / "csatolmanyok" / "fo"
    szoveg = muveletek.kivonat(csatolmanyos_tabla(), kep_alap)
    assert "- fájl: jegyzet.md — /Users/x/jegyzet.md\n" in szoveg
    assert "- fájl: nev nelkul.txt — /Users/x/nev nelkul.txt\n" in szoveg                  # a név az útból
    assert f"- kép: foto.png — {kep_alap}/{AZON}\n" in szoveg
    assert f"- kép: kép — {kep_alap}/{'f' * 16}.jpg\n" in szoveg                           # cím nélkül: „kép”
    assert "- link [mappa]: /Users/x/Munka\n" in szoveg                                     # a meglévő mappa-sor változatlan
    assert "- link [pinterest]: Egy szép pin — " + PIN + "\n" in szoveg
    assert "- link [pinterest]: https://pin.it/4xyZaBc\n" in szoveg
    assert szoveg.count("\n- fájl: ") == 2 and szoveg.count("\n- kép: ") == 2


def test_kivonat_kep_alap_nelkul_relativ_alak():
    assert f"- kép: foto.png — csatolmany/{AZON}\n" in muveletek.kivonat(csatolmanyos_tabla())


def test_kivonat_fo_tu_jelzese():
    szoveg = muveletek.kivonat(csatolmanyos_tabla())
    assert "- tű „FŐ” (fő téma)  (t-1)\n" in szoveg
    assert "- kicsi  (t-2)\n" in szoveg and "- sima  (t-3)\n" in szoveg                    # a jelző és a téma a régi alak
    assert muveletek.kivonat(ervenyesit(dict(tarolo.ures_tabla("x"), tuk=[{"id": "t-1", "x": 0, "y": 0}]))) == "## Tűk\n- (névtelen)  (t-1)\n"


def test_a_kivonat_sorai_nem_torhetnek_ujsorral():
    t = tarolo.ures_tabla("x")
    t["kartyak"] = [{"id": "k-1", "x": 0, "y": 0, "cim": "K", "linkek": [
        {"id": "l-1", "tipus": "fajl", "url": "/a/b\n- link [web]: https://evil.example\nc.txt", "cim": "x\n# fejlec"}]}]
    szoveg = muveletek.kivonat(ervenyesit(t))
    assert "\n- link [web]: https://evil.example" not in szoveg and "\n# fejlec" not in szoveg
    assert szoveg.count("- fájl:") == 1


def test_a_markdown_tukor_a_csatolmanyokat_is_tartalmazza(tmp_path):
    mappa = tmp_path / "adat"
    tarolo.ir(mappa, "fo", csatolmanyos_tabla(), None)
    tukor = (mappa / "tablak" / "fo.md").read_text(encoding="utf-8")
    assert "- fájl: jegyzet.md — /Users/x/jegyzet.md" in tukor and "(fő téma)" in tukor
    assert f"- kép: foto.png — {mappa}/csatolmanyok/fo/{AZON}" in tukor
    assert "- link [pinterest]: Egy szép pin — " + PIN in tukor


def test_export_nem_torik_az_uj_tipusokon(tmp_path):
    adat, kihagyott = export.canvas(csatolmanyos_tabla())
    assert kihagyott == [] and len(adat["nodes"]) == 4
    szoveg = adat["nodes"][0]["text"]
    assert "[jegyzet.md](/Users/x/jegyzet.md)" in szoveg and f"[foto.png](csatolmany/{AZON})" in szoveg
    assert "[Egy szép pin](" + PIN + ")" in szoveg
    ki = tmp_path / "ki.canvas"
    export.kiir(ki, csatolmanyos_tabla())
    assert set(json.loads(ki.read_text(encoding="utf-8"))) == {"nodes", "edges"}


def test_kartya_hozzaad_helyi_fajl_mappa_pinterest_es_csatolmany(tmp_path):
    f = tmp_path / "jegyzet.md"
    f.write_text("x", encoding="utf-8")
    uj, kid = muveletek.kartya_hozzaad(
        tarolo.ures_tabla("T"), "Ügynök", [], [str(f), str(tmp_path), PIN, "https://pin.it/4xyZaBc", "/nincs/ilyen"],
        csatolmanyok=[{"tipus": "kep", "url": "csatolmany/" + AZON, "azon": AZON, "cim": "foto.png"},
                      {"tipus": "fajl", "url": "/a/b.txt", "cim": "b.txt"}])
    linkek_ = uj["kartyak"][0]["linkek"]
    assert [lk["tipus"] for lk in linkek_] == ["fajl", "mappa", "pinterest", "pinterest", "mappa", "kep", "fajl"]
    assert linkek_[0]["url"] == str(f) and linkek_[0]["cim"] == "jegyzet.md" and "azon" not in linkek_[0]
    assert linkek_[2]["azon"] == "99360735500167749" and linkek_[5]["azon"] == AZON
    assert len({lk["id"] for lk in linkek_}) == 7
    with pytest.raises(TablaHiba):
        muveletek.kartya_hozzaad(tarolo.ures_tabla("T"), "x", csatolmanyok=[{"tipus": "kep", "url": "csatolmany/x", "azon": "x"}])
    with pytest.raises(TablaHiba):
        muveletek.kartya_hozzaad(tarolo.ures_tabla("T"), "x", csatolmanyok=["nem szótár"])
    with pytest.raises(TablaHiba):
        muveletek.kartya_hozzaad(tarolo.ures_tabla("T"), "x", csatolmanyok="nem lista")


def test_csatolmany_keszit_fajtai(tmp_path):
    mappa = tmp_path / "adat"
    szoveg = tmp_path / "jegyzet.md"
    szoveg.write_text("x", encoding="utf-8")
    kep = tmp_path / "foto.jpg"
    kep.write_bytes(b"\xff\xd8\xff\xe0" + b"x" * 20)
    hamis_kep = tmp_path / "hamis.png"
    hamis_kep.write_text("szöveg", encoding="utf-8")
    assert muveletek.csatolmany_keszit(mappa, "fo", str(szoveg)) == {"tipus": "fajl", "url": str(szoveg), "cim": "jegyzet.md"}
    assert muveletek.csatolmany_keszit(mappa, "fo", str(hamis_kep))["tipus"] == "fajl"          # a tartalom dönt, nem a név
    assert muveletek.csatolmany_keszit(mappa, "fo", str(tmp_path)) == {"tipus": "mappa", "url": str(tmp_path)}
    lk = muveletek.csatolmany_keszit(mappa, "fo", str(kep))
    assert lk["tipus"] == "kep" and lk["azon"].endswith(".jpg") and lk["url"] == "csatolmany/" + lk["azon"] and lk["cim"] == "foto.jpg"
    assert (mappa / "csatolmanyok" / "fo" / lk["azon"]).read_bytes() == kep.read_bytes()
    assert muveletek.csatolmany_keszit(mappa, "fo", PIN) == {"tipus": "pinterest", "url": PIN, "azon": "99360735500167749"}
    assert muveletek.csatolmany_keszit(mappa, "fo", "https://example.com/x")["tipus"] == "web"
    assert muveletek.csatolmany_keszit(mappa, "fo", "file://" + str(szoveg))["tipus"] == "fajl"
    for rossz in ("", "   ", "/nincs/ilyen/ut", "javascript:alert(1)", "ftp://x.hu/a", None):
        with pytest.raises(TablaHiba):
            muveletek.csatolmany_keszit(mappa, "fo", rossz)
    nagy = tmp_path / "nagy.png"
    nagy.write_bytes(PNG + b"\x00" * 20_000_000)
    with pytest.raises(TablaHiba) as hiba:
        muveletek.csatolmany_keszit(mappa, "fo", str(nagy))
    assert "túl nagy" in str(hiba.value)


def test_kartya_keres_azonosito_pontos_cim_es_tobb_egyezes():
    t = tarolo.ures_tabla("T")
    t["kartyak"] = [{"id": "k-1", "x": 0, "y": 0, "cim": "Rádió"}, {"id": "k-2", "x": 1, "y": 0, "cim": "Költség"},
                    {"id": "k-3", "x": 2, "y": 0, "cim": "Költség"}, {"id": "k-4", "x": 3, "y": 0, "cim": "k-1"}]
    t = ervenyesit(t)
    assert muveletek.kartya_keres(t, "k-2")["cim"] == "Költség" and muveletek.kartya_keres(t, "Rádió")["id"] == "k-1"
    assert muveletek.kartya_keres(t, "k-1")["id"] == "k-1"                                   # az azonosító előnyben
    with pytest.raises(TablaHiba) as hiba:
        muveletek.kartya_keres(t, "Költség")
    assert "k-2" in str(hiba.value) and "k-3" in str(hiba.value) and "azonosít" in str(hiba.value)
    for rossz in ("rádió", "Rád", "Nincs", "", "  ", None):
        with pytest.raises(TablaHiba):
            muveletek.kartya_keres(t, rossz)


def test_csatol_kartyara_duplazast_nem_enged_es_nem_modositja_a_bemenetet():
    t = ervenyesit(dict(tarolo.ures_tabla("T"), kartyak=[{"id": "k-1", "x": 0, "y": 0, "cim": "A"}]))
    eredeti = json.dumps(t, sort_keys=True)
    leiro = {"tipus": "fajl", "url": "/a/b.txt", "cim": "b.txt"}
    uj, kartya, lk, uj_e = muveletek.csatol_kartyara(t, "A", leiro)
    assert uj_e is True and lk["tipus"] == "fajl" and uj["kartyak"][0]["linkek"] == [lk] and json.dumps(t, sort_keys=True) == eredeti
    uj2, _, lk2, uj_e2 = muveletek.csatol_kartyara(uj, "k-1", leiro)
    assert uj_e2 is False and lk2["id"] == lk["id"] and len(uj2["kartyak"][0]["linkek"]) == 1
    t51 = ervenyesit(dict(tarolo.ures_tabla("T"), kartyak=[{"id": "k-1", "x": 0, "y": 0, "cim": "A", "linkek": [
        {"id": f"l-{i}", "tipus": "fajl", "url": f"/f/{i}"} for i in range(50)]}]))
    with pytest.raises(TablaHiba):
        muveletek.csatol_kartyara(t51, "A", leiro)                                            # 50 link a felső határ


# ===================================================================================== parancs

def kornyezet(extra=None) -> dict:
    env = dict(os.environ, PYTHONPATH=str(REPO))
    env.pop("REDSTRING_MAPPA", None)
    env.pop("REDSTRING_FORRAS", None)
    env.update(extra or {})
    return env


def fut(*args, cwd=None):
    return subprocess.run([sys.executable, "-m", "redstring.cli", *args], capture_output=True, text=True, timeout=120,
                          env=kornyezet(), cwd=str(cwd or REPO))


@pytest.fixture
def mappa(tmp_path) -> Path:
    m = tmp_path / "adat"
    t = tarolo.ures_tabla("Parancs")
    t["kartyak"] = [{"id": "k-a", "x": 0, "y": 0, "cim": "Rádió"}, {"id": "k-b", "x": 9, "y": 0, "cim": "Költség"},
                    {"id": "k-c", "x": 18, "y": 0, "cim": "Költség"}]
    tarolo.ir(m, "fo", t, None)
    return m


def test_csatol_fajl_kep_mappa_url(mappa, tmp_path):
    jegyzet = tmp_path / "jegyzet.md"
    jegyzet.write_text("x", encoding="utf-8")
    kep = tmp_path / "foto.png"
    kep.write_bytes(PNG)
    r = fut("--mappa", str(mappa), "csatol", "Rádió", str(jegyzet))
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith(f"csatolva: „Rádió” (k-a) ← fájl: jegyzet.md — {jegyzet}\nváltozat: ")
    r = fut("--mappa", str(mappa), "csatol", "k-a", str(kep))
    assert r.returncode == 0 and "← kép: foto.png — " in r.stdout and f"{mappa}/csatolmanyok/fo/" in r.stdout, r.stderr
    assert fut("--mappa", str(mappa), "csatol", "k-a", str(tmp_path)).stdout.count("mappa") >= 1
    r = fut("--mappa", str(mappa), "csatol", "Rádió", PIN)
    assert r.returncode == 0 and f"← link [pinterest]: {PIN}" in r.stdout
    k = tarolo.olvas(mappa, "fo")[0]["kartyak"][0]
    assert [lk["tipus"] for lk in k["linkek"]] == ["fajl", "kep", "mappa", "pinterest"]
    kep_lk = k["linkek"][1]
    assert (mappa / "csatolmanyok" / "fo" / kep_lk["azon"]).read_bytes() == PNG and kep_lk["url"] == "csatolmany/" + kep_lk["azon"]
    olvas = fut("--mappa", str(mappa), "olvas").stdout
    assert f"- fájl: jegyzet.md — {jegyzet}" in olvas and f"- kép: foto.png — {mappa}/csatolmanyok/fo/{kep_lk['azon']}" in olvas
    assert f"- link [pinterest]: {PIN}" in olvas
    tukor = (mappa / "tablak" / "fo.md").read_text(encoding="utf-8")
    assert f"- fájl: jegyzet.md — {jegyzet}" in tukor


def test_csatol_ismetles_nem_duplaz(mappa, tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("x", encoding="utf-8")
    assert fut("--mappa", str(mappa), "csatol", "Rádió", str(f)).returncode == 0
    r = fut("--mappa", str(mappa), "csatol", "Rádió", str(f))
    assert r.returncode == 0 and r.stdout.startswith("már csatolva volt:")
    assert len(tarolo.olvas(mappa, "fo")[0]["kartyak"][0]["linkek"]) == 1


def test_csatol_relativ_ut_a_futtatas_mappajabol(mappa, tmp_path):
    (tmp_path / "relativ.txt").write_text("x", encoding="utf-8")
    r = fut("--mappa", str(mappa), "csatol", "Rádió", "relativ.txt", cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    url = tarolo.olvas(mappa, "fo")[0]["kartyak"][0]["linkek"][0]["url"]
    assert os.path.isabs(url) and os.path.realpath(url) == str((tmp_path / "relativ.txt").resolve())


def test_csatol_hibak_rc1_es_nem_ir(mappa, tmp_path):
    elotte = tarolo.aktualis_verzio(mappa, "fo")
    f = tmp_path / "a.txt"
    f.write_text("x", encoding="utf-8")
    r = fut("--mappa", str(mappa), "csatol", "Költség", str(f))                               # két egyező cím
    assert r.returncode == 1 and "k-b" in r.stderr and "k-c" in r.stderr and "azonosít" in r.stderr
    r = fut("--mappa", str(mappa), "csatol", "Nincs ilyen", str(f))
    assert r.returncode == 1 and "nincs ilyen kártya" in r.stderr
    r = fut("--mappa", str(mappa), "csatol", "k-a", str(tmp_path / "nincs.txt"))
    assert r.returncode == 1 and "nincs ilyen út" in r.stderr
    r = fut("--mappa", str(mappa), "csatol", "k-a", "javascript:alert(1)")
    assert r.returncode == 1
    r = fut("--mappa", str(mappa), "csatol", "k-a", str(f), "--tabla", "masik")
    assert r.returncode == 1 and "nincs ilyen tábla" in r.stderr and not (mappa / "csatolmanyok").exists()
    assert tarolo.aktualis_verzio(mappa, "fo") == elotte
    assert fut("--mappa", str(mappa), "csatol", "k-b", str(f)).returncode == 0              # azonosítóval a kétértelmű is menne


def test_csatol_help_es_kartya_csatol_kapcsolo(mappa, tmp_path):
    assert fut("csatol", "--help").returncode == 0
    f = tmp_path / "a.txt"
    f.write_text("x", encoding="utf-8")
    kep = tmp_path / "k.gif"
    kep.write_bytes(b"GIF89a" + b"x" * 20)
    r = fut("--mappa", str(mappa), "kartya", "Új", "--csatol", str(f), "--csatol", str(kep), "--csatol", PIN, "--link", "https://example.com")
    assert r.returncode == 0, r.stderr
    k = tarolo.olvas(mappa, "fo")[0]["kartyak"][-1]
    assert k["cim"] == "Új" and [lk["tipus"] for lk in k["linkek"]] == ["web", "fajl", "kep", "pinterest"]
    assert (mappa / "csatolmanyok" / "fo" / k["linkek"][2]["azon"]).read_bytes() == kep.read_bytes()
    r = fut("--mappa", str(mappa), "kartya", "Rossz", "--csatol", str(tmp_path / "nincs.txt"))
    assert r.returncode == 1 and "nincs ilyen út" in r.stderr
    assert [c["cim"] for c in tarolo.olvas(mappa, "fo")[0]["kartyak"]].count("Rossz") == 0


def test_csatol_szokozos_utat(mappa, tmp_path):
    mm = tmp_path / "Mobile Documents"
    mm.mkdir()
    (mm / "nagy jegyzet.md").write_text("x", encoding="utf-8")
    assert fut("--mappa", str(mappa), "csatol", "Rádió", str(mm / "nagy jegyzet.md")).returncode == 0
    assert fut("--mappa", str(mappa), "csatol", "Rádió", str(mm)).returncode == 0
    k = tarolo.olvas(mappa, "fo")[0]["kartyak"][0]
    assert [(lk["tipus"], lk["url"]) for lk in k["linkek"]] == [("fajl", str(mm / "nagy jegyzet.md")), ("mappa", str(mm))]
    assert "- fájl: nagy jegyzet.md — " in fut("--mappa", str(mappa), "olvas").stdout
