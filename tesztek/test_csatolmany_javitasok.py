"""A csatolmány-védelem javításai — mindegyikhez piros–zöld teszt.

Az engedélyezés és az olvasás / írás ugyanahhoz a MEGNYITOTT leíróhoz kötött; az ellenőrzés és a használat közé
a teszt determinisztikusan fecskendezi be az útvonal-cserét (köztes mappa → kifelé mutató symlink), nem valódi versenyre
épít. A fájlrendszer-objektum azonossága dönt (NFC / NFD, kis-nagybetű). A „pontos cím” pontos. A csatolt
mappa alatti rejtett (ponttal kezdődő) elem nem olvasható és nem listázható."""
from __future__ import annotations

import os
import unicodedata
from pathlib import Path
from urllib import parse

import pytest

from redstring import csatolmany, muveletek, tarolo
from redstring.api import ApiHiba, Kornyezet, kezel
from redstring.tarolo import TablaHiba

PNG = b"\x89PNG\r\n\x1a\n" + b"belso-kep" * 4
KULSO_PNG = b"\x89PNG\r\n\x1a\n" + b"OUTSIDE_SECRET" * 4
JPG = b"\xff\xd8\xff\xe0" + b"jpg" * 20


def hiv(korny, metodus, ut, lekerdezes="", torzs=None, fejlecek=None):
    try:
        return kezel(korny, metodus, ut, lekerdezes, torzs, fejlecek)
    except ApiHiba as hiba:
        return hiba.kod, {"hiba": hiba.uzenet}


def fajl(korny, ut, tabla="fo", nyers=False):
    return hiv(korny, "GET", "/fajl/nyers" if nyers else "/fajl", parse.urlencode({"tabla": tabla, "ut": str(ut)}))


def lista(korny, ut, tabla="fo"):
    return hiv(korny, "GET", "/mappa", parse.urlencode({"tabla": tabla, "ut": str(ut)}))


def tabla_linkekkel(linkek: list, cim: str = "T") -> dict:
    t = tarolo.ures_tabla(cim)
    t["kartyak"] = [{"id": "k-1", "x": 0, "y": 0, "cim": "K", "linkek": [
        {"id": f"l-{i}", "tipus": tipus, "url": str(url)} for i, (tipus, url) in enumerate(linkek)]}]
    return t


@pytest.fixture
def korny(tmp_path):
    k = Kornyezet(tmp_path / "adat")
    tarolo.biztosit_alap(k.mappa)
    return k


def tabla_ir(korny, linkek, nev="fo"):
    tarolo.ir(korny.mappa, nev, tabla_linkekkel(linkek), tarolo.aktualis_verzio(korny.mappa, nev))


def egyszeri(fuggveny):
    """Burkoló: az első hívásnál lefuttatja a beadott cserét, utána már nem."""
    allapot = {"kesz": False}

    def csere():
        if not allapot["kesz"]:
            allapot["kesz"] = True
            fuggveny()
    return csere, allapot


def mappa_csere(mappa: Path, nev: str, kulso: Path):
    """`mappa/nev` → `mappa/nev.eredeti`, a helyén symlink a `kulso`-re (a „köztes mappa kicserélése”)."""
    def csinal():
        os.rename(mappa / nev, mappa / (nev + ".eredeti"))
        os.symlink(kulso, mappa / nev, target_is_directory=True)
    return csinal


@pytest.fixture
def vilag(tmp_path, korny):
    gyoker = (tmp_path / "vilag").resolve()
    m = gyoker / "mappa"
    (m / "alk").mkdir(parents=True)
    (m / "alk" / "in.txt").write_text("INSIDE", encoding="utf-8")
    (m / "alk" / "k.png").write_bytes(PNG)
    kulso = gyoker / "kulso"
    kulso.mkdir()
    (kulso / "in.txt").write_text("OUTSIDE_SECRET", encoding="utf-8")
    (kulso / "k.png").write_bytes(KULSO_PNG)
    (kulso / "OUT.txt").write_text("OUTSIDE_SECRET", encoding="utf-8")
    tabla_ir(korny, [("mappa", m)])
    return gyoker


# ===================================================================== olvasás közbeni útvonal-csere

def test_fajl_csere_az_engedelyezes_utan_nem_olvas_kifele(korny, vilag, monkeypatch):
    m = vilag / "mappa"
    csere, allapot = egyszeri(mappa_csere(m, "alk", vilag / "kulso"))
    eredeti = tarolo.olvas

    def olvas_csere(*a, **k):                        # az engedélyezés közepén (a tábla beolvasásakor) cserél
        csere()
        return eredeti(*a, **k)

    monkeypatch.setattr(tarolo, "olvas", olvas_csere)
    kod, v = fajl(korny, m / "alk" / "in.txt")
    assert allapot["kesz"] is True                                                       # a csere tényleg megtörtént
    assert "OUTSIDE_SECRET" not in str(v)
    assert kod == 200 and v["szoveg"] == "INSIDE"                                        # a megnyitott (belső) fájlt kapjuk


def test_nyers_csere_az_engedelyezes_utan_nem_olvas_kifele(korny, vilag, monkeypatch):
    m = vilag / "mappa"
    csere, allapot = egyszeri(mappa_csere(m, "alk", vilag / "kulso"))
    eredeti = tarolo.olvas
    monkeypatch.setattr(tarolo, "olvas", lambda *a, **k: (csere(), eredeti(*a, **k))[1])
    kod, v = fajl(korny, m / "alk" / "k.png", nyers=True)
    assert allapot["kesz"] is True and kod == 200
    assert v.bajtok == PNG and b"OUTSIDE_SECRET" not in v.bajtok


def test_lista_csere_a_lstat_es_a_listazas_kozott(korny, vilag, monkeypatch):
    m = vilag / "mappa"
    csere, allapot = egyszeri(mappa_csere(m, "alk", vilag / "kulso"))
    eredeti = os.scandir

    def scandir_csere(ut, *a, **k):                  # közvetlenül a listázás előtt cserél (str-útvonal vagy leíró)
        if isinstance(ut, int) or str(ut) == str(m / "alk"):
            csere()
        return eredeti(ut, *a, **k)

    monkeypatch.setattr(os, "scandir", scandir_csere)
    kod, v = lista(korny, m / "alk")
    assert allapot["kesz"] is True and kod == 200
    assert sorted(e["nev"] for e in v["elemek"]) == ["in.txt", "k.png"]                 # a megnyitott mappa, nem a külső
    assert "OUT.txt" not in str(v)


# ===================================================================== a képtár írása / olvasása

@pytest.mark.parametrize("szint", ["tabla", "gyoker"])
def test_kepirás_csere_a_mappa_megnyitasa_utan_nem_ir_kifele(korny, tmp_path, monkeypatch, szint):
    assert csatolmany.kep_ment(korny.mappa, "fo", PNG)["azon"]                           # a képtár létezik
    kulso = tmp_path / "kulso-kepek"
    kulso.mkdir()
    cserelendo = (korny.mappa / "csatolmanyok", "fo") if szint == "tabla" else (korny.mappa, "csatolmanyok")
    csere, allapot = egyszeri(mappa_csere(cserelendo[0], cserelendo[1], kulso))
    eredeti = csatolmany._tar_mappa

    def tar_csere(*a, **k):                          # közvetlenül a mappa megnyitása után cserél
        eredmeny = eredeti(*a, **k)
        csere()
        return eredmeny

    monkeypatch.setattr(csatolmany, "_tar_mappa", tar_csere)
    v = csatolmany.kep_ment(korny.mappa, "fo", JPG)
    assert allapot["kesz"] is True
    assert list(kulso.iterdir()) == []                                                   # kifelé nem íródott semmi
    eredeti_tar = korny.mappa / "csatolmanyok" / "fo.eredeti" if szint == "tabla" else korny.mappa / "csatolmanyok.eredeti" / "fo"
    assert (eredeti_tar / v["azon"]).read_bytes() == JPG                                 # a rögzített mappába ment
    assert not [p for p in eredeti_tar.iterdir() if p.name.endswith(".tmp")]


def test_kepolvasas_csere_nem_olvas_kifele(korny, tmp_path, monkeypatch):
    azon = csatolmany.kep_ment(korny.mappa, "fo", PNG)["azon"]
    kulso = tmp_path / "kulso-kepek"
    kulso.mkdir()
    (kulso / azon).write_bytes(KULSO_PNG)                                                # ugyanazzal a névvel kifelé
    csere, allapot = egyszeri(mappa_csere(korny.mappa / "csatolmanyok", "fo", kulso))
    eredeti = csatolmany._tar_mappa
    monkeypatch.setattr(csatolmany, "_tar_mappa", lambda *a, **k: (lambda r: (csere(), r)[1])(eredeti(*a, **k)))
    bajtok, tipus = csatolmany.kep_olvas(korny.mappa, "fo", azon)
    assert allapot["kesz"] is True and bajtok == PNG and tipus == "image/png"


def test_a_kepmappak_leiron_at_nyilnak_nincs_szimlink(korny, tmp_path):
    kulso = tmp_path / "kulso"
    kulso.mkdir()
    (korny.mappa / "csatolmanyok").mkdir(parents=True)
    (korny.mappa / "csatolmanyok" / "fo").symlink_to(kulso, target_is_directory=True)
    with pytest.raises(csatolmany.CsatolmanyHiba) as hiba:
        csatolmany.kep_ment(korny.mappa, "fo", PNG)
    assert hiba.value.kod == 500 and list(kulso.iterdir()) == []


# ===================================================================== objektum-azonosság (NFC / NFD, kis-nagybetű)

def _azonos_a_fajlrendszeren(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def test_nfd_nfc_nevalak_ugyanaz_a_fajl(korny, tmp_path):
    nfc = unicodedata.normalize("NFC", "példa-é.txt")
    nfd = unicodedata.normalize("NFD", nfc)
    assert nfc != nfd
    f = tmp_path / nfc
    f.write_text("tartalom", encoding="utf-8")
    if not _azonos_a_fajlrendszeren(f, tmp_path / nfd):
        pytest.skip("ez a fájlrendszer az NFC / NFD alakot különbözőnek veszi")
    tabla_ir(korny, [("fajl", f)])                                                       # a Finder NFC-t ad át
    kod, v = fajl(korny, tmp_path / nfd)                                                 # a lemezen / a listában NFD
    assert kod == 200 and v["szoveg"] == "tartalom"
    tabla_ir(korny, [("fajl", tmp_path / nfd)])
    assert fajl(korny, f)[0] == 200                                                      # és fordítva
    assert fajl(korny, tmp_path / "masik-é.txt")[0] == 403                               # más fájl továbbra sem


def test_nfd_mappanev_a_csatolt_mappa_alatt(korny, tmp_path):
    nfc = unicodedata.normalize("NFC", "álom-mappa")
    nfd = unicodedata.normalize("NFD", nfc)
    mappa = tmp_path / nfc
    mappa.mkdir()
    (mappa / "a.txt").write_text("alma", encoding="utf-8")
    if not _azonos_a_fajlrendszeren(mappa, tmp_path / nfd):
        pytest.skip("ez a fájlrendszer az NFC / NFD alakot különbözőnek veszi")
    tabla_ir(korny, [("mappa", mappa)])
    assert fajl(korny, tmp_path / nfd / "a.txt")[0] == 200
    assert lista(korny, tmp_path / nfd)[0] == 200
    assert fajl(korny, tmp_path / nfd / ".." / "kivul.txt")[0] == 403


def test_kis_nagybetus_nev_ugyanaz_a_fajl(korny, tmp_path):
    f = tmp_path / "Jegyzet.MD"
    f.write_text("x", encoding="utf-8")
    if not _azonos_a_fajlrendszeren(f, tmp_path / "jegyzet.md"):
        pytest.skip("ez a fájlrendszer kis-nagybetű érzékeny")
    tabla_ir(korny, [("fajl", f)])
    assert fajl(korny, tmp_path / "jegyzet.md")[0] == 200


# ===================================================================== pontos cím

def _kartyak(*cimek):
    t = tarolo.ures_tabla("T")
    t["kartyak"] = [{"id": f"k-{i}", "x": i, "y": 0, "cim": c} for i, c in enumerate(cimek, 1)]
    return tarolo.ervenyesit(t)


def test_a_pontos_egyezes_megelozi_a_szokozosszevont_alakot():
    t = _kartyak("A  B", "A B")
    assert muveletek.kartya_keres(t, "A B")["id"] == "k-2"                               # pontos: az egyszóközös
    assert muveletek.kartya_keres(t, "A  B")["id"] == "k-1"                              # pontos: a kétszóközös
    assert muveletek.kartya_keres(t, "k-1")["id"] == "k-1"


def test_nincs_pontos_de_az_osszevont_egy_kartyara_illik():
    t = _kartyak("A  B", "Más")
    assert muveletek.kartya_keres(t, "A B")["id"] == "k-1"


def test_tobb_pontos_vagy_tobb_osszevont_egyezes_tobbertelmu():
    for cimek, kulcs in ((("A B", "A B"), "A B"),             # két pontos egyezés
                         (("A  B", "A   B"), "A B"),         # nincs pontos, két összevont
                         (("A  B", "A  B", "A B"), "A  B")):  # két pontos (a harmadik összevont, de a pontos nyer)
        with pytest.raises(TablaHiba) as hiba:
            muveletek.kartya_keres(_kartyak(*cimek), kulcs)
        assert "k-1" in str(hiba.value) and "k-2" in str(hiba.value), (cimek, kulcs)
    assert muveletek.kartya_keres(_kartyak("A  B", "A   B"), "A  B")["id"] == "k-1"        # a pontos egyezés nem többértelmű
    with pytest.raises(TablaHiba):
        muveletek.kartya_keres(_kartyak("A B"), "a b")


# ===================================================================== rejtett elem a csatolt mappa alatt

@pytest.fixture
def rejtett_vilag(tmp_path, korny):
    gyoker = (tmp_path / "rejtett").resolve()
    m = gyoker / "mappa"
    (m / ".git").mkdir(parents=True)
    (m / "alk" / ".titkos").mkdir(parents=True)
    (m / ".env").write_text("TITOK=1", encoding="utf-8")
    (m / ".git" / "config").write_text("[core]", encoding="utf-8")
    (m / ".kep.png").write_bytes(PNG)
    (m / "alk" / ".titkos" / "x.txt").write_text("rejtett", encoding="utf-8")
    (m / "alk" / ".rej").write_text("rejtett", encoding="utf-8")
    (m / "alk" / "ok.txt").write_text("rendben", encoding="utf-8")
    (m / "lnk").symlink_to(m / ".env")                                                   # belső symlink rejtett fájlra
    (m / "alk" / "lnk-ok").symlink_to(m / "alk" / "ok.txt")
    tabla_ir(korny, [("mappa", m)])
    return gyoker


def test_rejtett_fajl_es_mappa_a_csatolt_mappa_alatt_403(korny, rejtett_vilag):
    m = rejtett_vilag / "mappa"
    for ut in (m / ".env", m / ".git" / "config", m / "alk" / ".titkos" / "x.txt", m / "alk" / ".rej", m / "lnk",
               m / ".nincs", m / "alk" / ".nincs" / "x.txt"):
        for nyers in (False, True):
            kod, v = fajl(korny, ut, nyers=nyers)
            assert kod == 403 and "TITOK" not in str(v) and "[core]" not in str(v), (ut, nyers)
    assert fajl(korny, m / ".kep.png", nyers=True)[0] == 403
    for ut in (m / ".git", m / "alk" / ".titkos"):
        assert lista(korny, ut)[0] == 403, ut
    assert fajl(korny, f"{m}/alk/../.env")[0] == 403                                     # `..`-on át sem


def test_a_nem_rejtett_ut_olvashato_es_a_lista_nem_mutatja_a_rejtettet(korny, rejtett_vilag):
    m = rejtett_vilag / "mappa"
    assert fajl(korny, m / "alk" / "ok.txt")[1]["szoveg"] == "rendben"
    assert fajl(korny, m / "alk" / "lnk-ok")[0] == 200
    kod, v = lista(korny, m)
    assert kod == 200 and [e["nev"] for e in v["elemek"]] == ["alk", "lnk"]
    assert lista(korny, m / "alk")[0] == 200


def test_a_kozvetlenul_fajlkent_csatolt_rejtett_fajl_olvashato(korny, rejtett_vilag):
    m = rejtett_vilag / "mappa"
    tabla_ir(korny, [("mappa", m), ("fajl", m / ".env")])
    kod, v = fajl(korny, m / ".env")
    assert kod == 200 and v["szoveg"] == "TITOK=1"
    assert fajl(korny, m / "lnk")[0] == 200                                              # ugyanaz az objektum: a link is ugyanaz
    assert fajl(korny, m / ".git" / "config")[0] == 403                                  # a többi rejtett továbbra sem


def test_a_csatolt_mappa_sajat_utjaban_levo_pontos_elem_nem_szamit(korny, tmp_path):
    m = (tmp_path / ".config" / "valami").resolve()
    (m / "alk").mkdir(parents=True)
    (m / "alk" / "f.txt").write_text("konfig", encoding="utf-8")
    (m / ".rejtett").write_text("x", encoding="utf-8")
    tabla_ir(korny, [("mappa", m)])
    assert fajl(korny, m / "alk" / "f.txt")[1]["szoveg"] == "konfig"
    assert lista(korny, m)[0] == 200
    assert fajl(korny, m / ".rejtett")[0] == 403
