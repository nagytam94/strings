"""A link-felismerő és a YouTube-adat tesztjei (hálózat nélkül: a lekérő hamis; az alap lekérő helyi szerverrel)."""
from __future__ import annotations

import http.server
import json
import os
import threading

import pytest

from redstring import linkek
from redstring.linkek import LinkHiba, felismer, youtube_adat

VID = "dQw4w9WgXcQ"
KEP = f"https://i.ytimg.com/vi/{VID}/hqdefault.jpg"
EMB = f"https://www.youtube-nocookie.com/embed/{VID}"
LISTA = "PLabcdefghijk123456"
FID = "1AbCdEfGhIjKlMnOpQr"


def yt(azon=VID, beagyaz=None, kep=KEP):
    return {"tipus": "youtube", "azon": azon, "cim": None, "kep": kep, "beagyaz": beagyaz or f"https://www.youtube-nocookie.com/embed/{azon}"}


def web(host):
    return {"tipus": "web", "azon": None, "cim": host, "kep": None, "beagyaz": None}


def mappa(ut):
    return {"tipus": "mappa", "azon": ut, "cim": None, "kep": None, "beagyaz": None}


ELFOGADOTT = [
    # YouTube: minden hoszt és útvonal-alak
    (f"https://www.youtube.com/watch?v={VID}", yt()),
    (f"https://youtube.com/watch?v={VID}", yt()),
    (f"https://m.youtube.com/watch?v={VID}", yt()),
    (f"https://music.youtube.com/watch?v={VID}", yt()),
    (f"http://www.youtube.com/watch?v={VID}", yt()),
    (f"HTTPS://WWW.YOUTUBE.COM/watch?v={VID}", yt()),
    (f"https://youtu.be/{VID}", yt()),
    (f"https://youtu.be/{VID}?si=abcdef", yt()),
    (f"https://www.youtube.com/shorts/{VID}", yt()),
    (f"https://www.youtube.com/embed/{VID}", yt()),
    (f"https://www.youtube.com/live/{VID}", yt()),
    (f"https://www.youtube.com/v/{VID}", yt()),
    (f"https://www.youtube-nocookie.com/embed/{VID}", yt()),
    (f"https://youtube-nocookie.com/embed/{VID}", yt()),
    (f"https://www.youtube.com/watch?feature=share&v={VID}&ab_channel=X", yt()),
    (f"  https://youtu.be/{VID}\n", yt()),                                          # a körülvevő szóköz levágva
    # kezdőidő
    (f"https://youtu.be/{VID}?t=90", yt(beagyaz=EMB + "?start=90")),
    (f"https://youtu.be/{VID}?t=90s", yt(beagyaz=EMB + "?start=90")),
    (f"https://youtu.be/{VID}?t=1m30s", yt(beagyaz=EMB + "?start=90")),
    (f"https://youtu.be/{VID}?t=1h2m3s", yt(beagyaz=EMB + "?start=3723")),
    (f"https://youtu.be/{VID}?t=2h", yt(beagyaz=EMB + "?start=7200")),
    (f"https://www.youtube.com/watch?v={VID}&start=45", yt(beagyaz=EMB + "?start=45")),
    (f"https://www.youtube.com/watch?v={VID}&t=12s", yt(beagyaz=EMB + "?start=12")),
    (f"https://youtu.be/{VID}?t=0", yt()),                                          # a 0 nem kezdőidő
    (f"https://youtu.be/{VID}?t=xyz", yt()),                                        # értelmezhetetlen: nincs start
    (f"https://youtu.be/{VID}?t=1m2x", yt()),
    # lejátszási lista
    (f"https://www.youtube.com/playlist?list={LISTA}",
     yt(azon=f"list:{LISTA}", kep=None, beagyaz=f"https://www.youtube-nocookie.com/embed/videoseries?list={LISTA}")),
    (f"https://www.youtube.com/watch?list={LISTA}",
     yt(azon=f"list:{LISTA}", kep=None, beagyaz=f"https://www.youtube-nocookie.com/embed/videoseries?list={LISTA}")),
    (f"https://www.youtube.com/embed/videoseries?list={LISTA}",
     yt(azon=f"list:{LISTA}", kep=None, beagyaz=f"https://www.youtube-nocookie.com/embed/videoseries?list={LISTA}")),
    (f"https://www.youtube.com/watch?v={VID}&list={LISTA}", yt()),                  # a videó az erősebb
    # Google Drive: fájl
    (f"https://drive.google.com/file/d/{FID}/view?usp=sharing",
     {"tipus": "drive-fajl", "azon": FID, "cim": None, "kep": f"https://drive.google.com/thumbnail?id={FID}&sz=w400",
      "beagyaz": f"https://drive.google.com/file/d/{FID}/preview"}),
    (f"https://drive.google.com/file/d/{FID}",
     {"tipus": "drive-fajl", "azon": FID, "cim": None, "kep": f"https://drive.google.com/thumbnail?id={FID}&sz=w400",
      "beagyaz": f"https://drive.google.com/file/d/{FID}/preview"}),
    (f"https://drive.google.com/file/u/1/d/{FID}/view",
     {"tipus": "drive-fajl", "azon": FID, "cim": None, "kep": f"https://drive.google.com/thumbnail?id={FID}&sz=w400",
      "beagyaz": f"https://drive.google.com/file/d/{FID}/preview"}),
    (f"https://drive.google.com/open?id={FID}",
     {"tipus": "drive-fajl", "azon": FID, "cim": None, "kep": f"https://drive.google.com/thumbnail?id={FID}&sz=w400",
      "beagyaz": f"https://drive.google.com/file/d/{FID}/preview"}),
    (f"https://drive.google.com/uc?id={FID}&export=download",
     {"tipus": "drive-fajl", "azon": FID, "cim": None, "kep": f"https://drive.google.com/thumbnail?id={FID}&sz=w400",
      "beagyaz": f"https://drive.google.com/file/d/{FID}/preview"}),
    # Google Drive: mappa
    (f"https://drive.google.com/drive/folders/{FID}",
     {"tipus": "drive-mappa", "azon": FID, "cim": None, "kep": None,
      "beagyaz": f"https://drive.google.com/embeddedfolderview?id={FID}#grid"}),
    (f"https://drive.google.com/drive/u/0/folders/{FID}?usp=sharing",
     {"tipus": "drive-mappa", "azon": FID, "cim": None, "kep": None,
      "beagyaz": f"https://drive.google.com/embeddedfolderview?id={FID}#grid"}),
    # Google-dokumentumok
    (f"https://docs.google.com/document/d/{FID}/edit",
     {"tipus": "google-doc", "azon": f"document:{FID}", "cim": None, "kep": None,
      "beagyaz": f"https://docs.google.com/document/d/{FID}/preview"}),
    (f"https://docs.google.com/spreadsheets/d/{FID}/edit#gid=0",
     {"tipus": "google-doc", "azon": f"spreadsheets:{FID}", "cim": None, "kep": None,
      "beagyaz": f"https://docs.google.com/spreadsheets/d/{FID}/preview"}),
    (f"https://docs.google.com/presentation/d/{FID}/edit",
     {"tipus": "google-doc", "azon": f"presentation:{FID}", "cim": None, "kep": None,
      "beagyaz": f"https://docs.google.com/presentation/d/{FID}/preview"}),
    (f"https://docs.google.com/forms/d/{FID}/edit",
     {"tipus": "google-doc", "azon": f"forms:{FID}", "cim": None, "kep": None, "beagyaz": None}),
    # helyi mappa
    ("/Users/valaki/Desktop", mappa("/Users/valaki/Desktop")),
    ("/Users/valaki/Desktop/", mappa("/Users/valaki/Desktop")),
    ("/Users/valaki/a/../b", mappa("/Users/valaki/b")),
    ("file:///Users/valaki/Doc%20uments", mappa("/Users/valaki/Doc uments")),
    ("file://localhost/tmp/x", mappa("/tmp/x")),
    # egyéb web
    ("https://example.com/a?b=1", web("example.com")),
    ("http://www.example.com", web("example.com")),
    ("https://www.youtube.com/@csatorna", web("youtube.com")),                      # nem videó: web
    ("https://drive.google.com/drive/my-drive", web("drive.google.com")),
]


@pytest.mark.parametrize("url,var", ELFOGADOTT, ids=[u[:70] for u, _ in ELFOGADOTT])
def test_felismer_elfogadott_alakok(url, var):
    assert felismer(url) == var


def test_felismer_kulcsok_mindig_ugyanazok():
    for url, _ in ELFOGADOTT:
        assert set(felismer(url)) == {"tipus", "azon", "cim", "kep", "beagyaz"}


def test_tilde_utat_a_home_ba_oldja_fel():
    assert felismer("~/Desktop") == mappa(os.path.join(os.path.expanduser("~"), "Desktop"))
    assert felismer("~") == mappa(os.path.expanduser("~"))


TEVESZTO = [   # nem YouTube / Drive / Docs, bár annak látszik → web (vagy helyes hoszt)
    ("https://evil-youtube.com/watch?v=" + VID, "evil-youtube.com"),
    ("https://youtube.com.evil.com/watch?v=" + VID, "youtube.com.evil.com"),
    ("https://notyoutu.be/" + VID, "notyoutu.be"),
    ("https://www.youtube.com.evil.hu/embed/" + VID, "youtube.com.evil.hu"),
    ("https://youtube.com@evil.com/watch?v=" + VID, "evil.com"),
    ("https://www.youtube.com:8443/watch?v=" + VID, "youtube.com"),                # nem szokásos port: nem YouTube
    ("https://user:jelszo@www.youtube.com/watch?v=" + VID, "youtube.com"),         # hitelesítő adat: nem YouTube
    ("https://www.youtube.com/watch?v=rovid", "youtube.com"),                       # túl rövid azonosító
    ("https://www.youtube.com/watch?v=" + VID + "x", "youtube.com"),                # túl hosszú azonosító
    ("https://www.youtube.com/watch?v=" + "a" * 10 + "!", "youtube.com"),           # tiltott karakter
    ("https://www.youtube.com/shorts/rovid", "youtube.com"),
    ("https://www.youtube.com/watch", "youtube.com"),                               # nincs v és nincs list
    ("https://www.youtube.com/playlist?list=rovid", "youtube.com"),                 # túl rövid lista-azonosító
    ("https://youtu.be/rovid", "youtu.be"),
    ("https://youtu.be/", "youtu.be"),
    ("https://drive.google.com.evil.com/file/d/" + FID + "/view", "drive.google.com.evil.com"),
    ("https://notdrive.google.com/file/d/" + FID + "/view", "notdrive.google.com"),
    ("https://drive.google.com/file/d/rovid/view", "drive.google.com"),
    ("https://drive.google.com/open?id=rovid", "drive.google.com"),
    ("https://drive.google.com/drive/folders/rovid", "drive.google.com"),
    ("https://docs.google.com/document/d/rovid/edit", "docs.google.com"),
    ("https://docs.google.com/forms/d/e/1FAIpQLSdxxxxxxxxxxxxxxxxx/viewform", "docs.google.com"),
    ("https://docs.google.com/unknown/d/" + FID + "/edit", "docs.google.com"),
    ("https://google.com/file/d/" + FID, "google.com"),
]


@pytest.mark.parametrize("url,host", TEVESZTO, ids=[u[:70] for u, _ in TEVESZTO])
def test_felismer_tevesztok_nem_kapnak_kulonleges_tipust(url, host):
    r = felismer(url)
    assert r["tipus"] == "web" and r["cim"] == host
    assert r["azon"] is None and r["beagyaz"] is None and r["kep"] is None


ELUTASITOTT = [
    "javascript:alert(1)", "JavaScript:alert(1)", "data:text/html,<b>x</b>", "vbscript:x", "ftp://example.com/f",
    "mailto:valaki@example.com", "blob:https://example.com/x", "", "   ", "\n", "https://", "http:///nincs-hoszt",
    "https://exa mple.com", "https://example.com/a b", "https://example.com/\nx", "https://example.com/\x00",
    "//evil.com/x", "file://evil.com/etc/passwd", "file:relativ", "~nincsilyenfelhasznalo99/x", "relativ/ut",
    "youtube.com/watch?v=" + VID, "https://[::1", "https://example.com:notaport/", "https://example.com/" + "x" * 2000,
    "/ut/\x07vezerlo", "file:///tmp/%00x", "file:///tmp/%0Ax",
]


@pytest.mark.parametrize("url", ELUTASITOTT, ids=[repr(u)[:50] for u in ELUTASITOTT])
def test_felismer_elutasitott(url):
    with pytest.raises(LinkHiba):
        felismer(url)


@pytest.mark.parametrize("ertek", [None, 5, ["https://a.hu"], b"https://a.hu"])
def test_felismer_nem_szoveg(ertek):
    with pytest.raises(LinkHiba):
        felismer(ertek)


# --------------------------------------------------------------------------------- youtube_adat

OEMBED = ("https://www.youtube.com/oembed?format=json&url="
          "https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3D" + VID)


class HamisLeker:
    def __init__(self, valasz=None, hiba=None):
        self.valasz, self.hiba, self.hivasok = valasz, hiba, []

    def __call__(self, url, idokorlat):
        self.hivasok.append((url, idokorlat))
        if self.hiba is not None:
            raise self.hiba
        return self.valasz


def oembed_json(**kw) -> bytes:
    return json.dumps(dict({"title": "Videó címe", "author_name": "Szerző", "thumbnail_url": KEP}, **kw)).encode()


@pytest.fixture(autouse=True)
def tiszta_gyorsitotar():
    linkek._gyorsitotar.clear()
    yield
    linkek._gyorsitotar.clear()


def test_youtube_adat_sikeres_lekeres_es_gyorsitotar():
    leker = HamisLeker(oembed_json())
    assert youtube_adat(VID, leker=leker, idokorlat=2.5) == {"cim": "Videó címe", "szerzo": "Szerző", "kep": KEP}
    assert leker.hivasok == [(OEMBED, 2.5)]                      # csak a saját magunk által épített cím, az időkorlát átadva
    assert youtube_adat(VID, leker=leker)["cim"] == "Videó címe"
    assert len(leker.hivasok) == 1                               # a második hívás a gyorsítótárból jött
    visszaadott = youtube_adat(VID, leker=leker)
    visszaadott["cim"] = "ELÍRVA"
    assert youtube_adat(VID, leker=leker)["cim"] == "Videó címe"   # a gyorsítótár másolatot ad


def test_youtube_adat_a_nyers_url_nem_megy_ki():
    leker = HamisLeker(oembed_json())
    youtube_adat(VID, leker=leker)
    kert = leker.hivasok[0][0]
    assert kert.startswith("https://www.youtube.com/oembed?format=json&url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3D")
    assert kert.count("//") == 1                                   # a beágyazott cím százalékkódolt


@pytest.mark.parametrize("hiba", [OSError("hálózat"), TimeoutError("lassú"), ConnectionResetError(), ValueError("x"),
                                   TypeError("y"), KeyError("z")])
def test_youtube_adat_hiba_es_idotullepes_none(hiba):
    assert youtube_adat(VID, leker=HamisLeker(hiba=hiba)) is None


@pytest.mark.parametrize("valasz", [b"nem json", b"\xff\xfe", b"[1, 2]", b"null", b"{}", b'{"title": "   "}',
                                    b"x" * 200_001, "szöveg, nem bájt", None])
def test_youtube_adat_ertelmezhetetlen_valasz_none(valasz):
    assert youtube_adat(VID, leker=HamisLeker(valasz)) is None


def test_youtube_adat_reszleges_es_veszelyes_mezok():
    r = youtube_adat(VID, leker=HamisLeker(oembed_json(thumbnail_url="http://i.ytimg.com/x.jpg")))
    assert r["cim"] == "Videó címe" and r["kep"] is None            # nem https kép nem megy tovább
    linkek._gyorsitotar.clear()
    r = youtube_adat(VID, leker=HamisLeker(oembed_json(title="x" * 400)))
    assert len(r["cim"]) == 300
    linkek._gyorsitotar.clear()
    r = youtube_adat(VID, leker=HamisLeker(json.dumps({"thumbnail_url": KEP}).encode()))
    assert r == {"cim": None, "szerzo": None, "kep": KEP}


def test_youtube_adat_hiba_60_masodpercig_jegyezve(monkeypatch):
    ora = [1000.0]
    monkeypatch.setattr(linkek, "_most", lambda: ora[0])
    rossz = HamisLeker(hiba=OSError("le"))
    assert youtube_adat(VID, leker=rossz) is None and len(rossz.hivasok) == 1
    ora[0] += 59
    assert youtube_adat(VID, leker=rossz) is None and len(rossz.hivasok) == 1      # még jegyezve: nincs új hívás
    ora[0] += 2                                                                     # 61 mp
    jo = HamisLeker(oembed_json())
    assert youtube_adat(VID, leker=jo)["cim"] == "Videó címe" and len(jo.hivasok) == 1
    ora[0] += 10_000
    assert youtube_adat(VID, leker=rossz)["cim"] == "Videó címe"                    # a siker nem évül el
    assert len(rossz.hivasok) == 1


def test_youtube_adat_lista_es_rossz_azonosito_nem_hiv():
    leker = HamisLeker(oembed_json())
    for azon in (f"list:{LISTA}", "rovid", "x" * 12, None, 5, "", VID + "!"):
        assert youtube_adat(azon, leker=leker) is None
    assert leker.hivasok == []


def test_youtube_adat_gyorsitotar_korlatos():
    leker = HamisLeker(oembed_json())
    for i in range(520):
        youtube_adat(f"{i:011d}", leker=leker)
    assert len(linkek._gyorsitotar) == linkek.GYORSITOTAR_MAX == 500
    assert f"{519:011d}" in linkek._gyorsitotar and f"{0:011d}" not in linkek._gyorsitotar


# ------------------------------------------------- az alap lekérő (helyi szerverrel, külső hálózat nélkül)

@pytest.fixture
def helyi_szerver(monkeypatch):
    for kulcs in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(kulcs, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")

    class Kezelo(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/atir"):
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:1/masik")
                self.end_headers()
            elif self.path.startswith("/nagy"):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"x" * 250_000)
            else:
                torzs = b'{"title": "ok"}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(torzs)))
                self.end_headers()
                self.wfile.write(torzs)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Kezelo)
    szal = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    szal.start()
    try:
        yield f"http://127.0.0.1:{srv.server_address[1]}"
    finally:
        srv.shutdown()
        srv.server_close()
        szal.join(5)


def test_alap_leker_valasz_atiranyitas_es_meret(helyi_szerver):
    assert linkek._alap_leker(helyi_szerver + "/ok", 3) == b'{"title": "ok"}'
    with pytest.raises(OSError):                                    # az átirányítást nem követi (HTTPError ⊂ OSError)
        linkek._alap_leker(helyi_szerver + "/atir", 3)
    with pytest.raises(ValueError):
        linkek._alap_leker(helyi_szerver + "/nagy", 3)
    # a youtube_adat a hibát None-ná alakítja, nem dobja tovább
    assert youtube_adat(VID, leker=lambda u, t: linkek._alap_leker(helyi_szerver + "/atir", t)) is None
