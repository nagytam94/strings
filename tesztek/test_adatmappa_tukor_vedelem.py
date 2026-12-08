"""A kiadás-záró ellenőrzés egyik körének javításai: az ellenőrzés és az írás UGYANAZON a (feloldott) úton megy, a tükör tulajdonjoga,
os.link nélküli kötet, foglalt nevű régi tükör, export-cél, napi számláló fsync-hibánál, futás közben betett mély szimlink.
Minden vizsgálat pozitív kontrollal; minden teszt ideiglenes HOME-mal fut (conftest)."""
from __future__ import annotations

import errno
import os
from pathlib import Path

import pytest

from redstring import tarolo
from tesztek.test_kutatas import alap_tabla


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.delenv("REDSTRING_MAPPA", raising=False)
    return h
 # ------------------------------------------------------------------------------------------ (az adatmappa egyszeri feloldása)

def test_home_alias_pont_pont_rejtett_gyermekre_mutat(tmp_path, monkeypatch):
    """HOME=`…/alias/..`, az alias egy rejtett mappa gyermekére mutat: az OS a `.hid`-et látja, nem a szöveges `..`-kiejtést."""
    gyerek = tmp_path / ".hid" / "child"
    gyerek.mkdir(parents=True)
    (tmp_path / "alias").symlink_to(gyerek, target_is_directory=True)
    monkeypatch.delenv("REDSTRING_MAPPA", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "alias" / ".."))
    with pytest.raises(tarolo.RejtettMappaHiba):
        tarolo.alap_mappa()
    assert not (tmp_path / ".hid" / "RedString").exists()      # semmi nem íródott
    # pozitív kontroll: ugyanez nem rejtett cél mellett átmegy, és a FELOLDOTT úton jön vissza
    jo = tmp_path / "jo" / "child"
    jo.mkdir(parents=True)
    (tmp_path / "alias2").symlink_to(jo, target_is_directory=True)
    monkeypatch.setenv("HOME", str(tmp_path / "alias2" / ".."))
    assert tarolo.alap_mappa() == (tmp_path / "jo" / "RedString").resolve()


def test_env_rejtett_komponens_pont_pont_elott(tmp_path, monkeypatch):
    """`…/.skip/../adat`: a rejtett komponens a `..` kiejtése után sem tűnhet el (akkor sem, ha a `.skip` nem is létezik)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    for letezik in (False, True):
        if letezik:
            (tmp_path / ".skip").mkdir()
        monkeypatch.setenv("REDSTRING_MAPPA", str(tmp_path / ".skip" / ".." / "adat"))
        with pytest.raises(tarolo.RejtettMappaHiba):
            tarolo.alap_mappa()
        with pytest.raises(tarolo.RejtettMappaHiba):
            tarolo.kifejezett_mappa(str(tmp_path / ".skip" / ".." / "adat"))
    monkeypatch.setenv("REDSTRING_MAPPA", str(tmp_path / "x" / ".." / "adat"))     # pozitív kontroll
    assert tarolo.alap_mappa() == (tmp_path / "adat").resolve()


def test_az_iras_a_feloldott_uton_megy(tmp_path):
    """Az alias→valódi mappa útján megadott adatmappa: a tároló a feloldott helyre ír, a mutató a feloldott utat kapja."""
    valodi = tmp_path / "valodi" / "lent"
    valodi.mkdir(parents=True)
    (tmp_path / "al").symlink_to(valodi, target_is_directory=True)
    nyers = tmp_path / "al" / ".." / "adat"
    r = tarolo.adatmappa_ellenoriz(nyers)
    assert r == (tmp_path / "valodi" / "adat").resolve()
    tarolo.biztosit_alap(nyers)
    assert (tmp_path / "valodi" / "adat" / "tablak" / "fo.json").is_file()
    assert not (tmp_path / "adat").exists()
    tarolo.mutato_ir(nyers)
    assert tarolo.mutato_kovetkezo() == str((tmp_path / "valodi" / "adat").resolve())
 # ------------------------------------------------------------------------- (a Markdown-tükör)

def _fejlec(nev: str, ver: str = "0123") -> str:
    return f"# Régi\n{tarolo.TUKOR_JELZO} · forrás: {nev}.json · változat: {ver} -->\n"


def _jegyzet(mappa: Path) -> tuple[Path, str]:
    tarolo.ir(mappa, "fo", tarolo.ures_tabla("Első"), None)
    _, ver = tarolo.olvas(mappa, "fo")
    return mappa / "tablak" / "fo.md", ver


def test_masik_tabla_azonositoju_tukor_nem_ir_felul(tmp_path):
    """Az előtag önmagában nem tulajdonjog: a `fo.md` fejléce MÁSIK tábla azonosítóját hordozza → nem a miénk."""
    md, ver = _jegyzet(tmp_path)
    md.write_text(_fejlec("masik") + "\nidegen tartalom\n")
    r = tarolo.ir(tmp_path, "fo", tarolo.ures_tabla("Második"), ver)
    assert r["tukor_hiba"] and "nem a Strings tükre" in r["tukor_hiba"]
    assert "idegen tartalom" in md.read_text()
    md.write_text(_fejlec("fo") + "\nsajat\n")                              # pozitív kontroll: a teljes azonosító felülírható
    _, ver = tarolo.olvas(tmp_path, "fo")
    r = tarolo.ir(tmp_path, "fo", tarolo.ures_tabla("Harmadik"), ver)
    assert r["tukor_hiba"] is None and md.read_text().startswith("# Harmadik\n")


def test_inode_csere_az_ellenorzes_es_a_csere_kozott_hangos_hiba(tmp_path, monkeypatch):
    """Az ellenőrzés után, a csere előtt másik fájl kerül a tükör helyére (új inode): a `lstat`-újraellenőrzés elkapja."""
    md, ver = _jegyzet(tmp_path)
    ervenyes_lstat = os.lstat
    csere = {"megtortent": False}

    def lstat(ut, *a, **k):
        if not csere["megtortent"] and os.fspath(ut) == str(md):
            csere["megtortent"] = True
            idegen = tmp_path / "tablak" / "idegen.tmp"
            idegen.write_text("# idegen\nne bántsd\n")
            os.replace(idegen, md)                                           # új inode a tükör nevén
        return ervenyes_lstat(ut, *a, **k)

    monkeypatch.setattr(tarolo.os, "lstat", lstat)
    r = tarolo.ir(tmp_path, "fo", tarolo.ures_tabla("Második"), ver)
    monkeypatch.undo()
    assert csere["megtortent"], "a mérő nem futott le (pozitív kontroll)"
    assert r["tukor_hiba"] and "megváltozott" in r["tukor_hiba"]
    assert md.read_text() == "# idegen\nne bántsd\n"                         # az idegen fájl épen maradt
    assert not [p for p in (tmp_path / "tablak").iterdir() if p.name.endswith(".tmp")]       # ideiglenes fájl nem marad


@pytest.mark.parametrize("hiba", (45, errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP))      # Errno 45 (exFAT), EPERM, ENOTSUP, EOPNOTSUPP
def test_os_link_nelkul_is_megszuletik_az_uj_tukor(tmp_path, monkeypatch, hiba):
    def link(*a, **k):
        raise OSError(hiba, "az operáció nem támogatott")
    monkeypatch.setattr(os, "link", link)
    r = tarolo.ir(tmp_path, "fo", tarolo.ures_tabla("Első"), None)
    assert r["tukor_hiba"] is None, r
    md = tmp_path / "tablak" / "fo.md"
    assert md.read_text().startswith("# Első\n") and "forrás: fo.json" in md.read_text()
    assert (md.stat().st_mode & 0o777) == 0o600
    _, ver = tarolo.olvas(tmp_path, "fo")
    r = tarolo.ir(tmp_path, "fo", tarolo.ures_tabla("Második"), ver)          # a második mentés a meglévő saját tükröt cseréli
    assert r["tukor_hiba"] is None and md.read_text().startswith("# Második\n")
    assert not [p for p in (tmp_path / "tablak").iterdir() if p.name.endswith(".tmp")]


def test_os_link_nelkul_idegen_fajlt_sem_ir_felul_es_ismeretlen_hiba_hangos(tmp_path, monkeypatch):
    def link(*a, **k):
        raise OSError(45, "nem támogatott")
    monkeypatch.setattr(os, "link", link)
    (tmp_path / "tablak").mkdir()
    (tmp_path / "tablak" / "fo.md").write_text("# idegen\n")
    r = tarolo.ir(tmp_path, "fo", tarolo.ures_tabla("Első"), None)
    assert r["tukor_hiba"] and (tmp_path / "tablak" / "fo.md").read_text() == "# idegen\n"
    (tmp_path / "tablak" / "fo.md").unlink()

    def link_io(*a, **k):
        raise OSError(5, "I/O hiba")                                          # nem a „nincs hardlink” család: nincs csendes tartalék
    monkeypatch.setattr(os, "link", link_io)
    _, ver = tarolo.olvas(tmp_path, "fo")
    r = tarolo.ir(tmp_path, "fo", tarolo.ures_tabla("Második"), ver)
    assert r["tukor_hiba"] and "OSError" in r["tukor_hiba"] and not (tmp_path / "tablak" / "fo.md").exists()


def _regi_claude(mappa: Path, tukor: str | None) -> Path:
    t = mappa / "tablak"
    t.mkdir(parents=True, exist_ok=True)
    (t / "claude.json").write_bytes(tarolo.sorosit(tarolo.ures_tabla("Régi")))
    if tukor is not None:
        (t / "claude.md").write_text(tukor)
    return t


def test_foglalt_nevu_tabla_irasakor_a_regi_sajat_tukor_torlodik(tmp_path):
    t = _regi_claude(tmp_path, _fejlec("claude") + "\nrégi tartalom\n")
    _, ver = tarolo.olvas(tmp_path, "claude")
    r = tarolo.ir(tmp_path, "claude", tarolo.ures_tabla("Új"), ver)
    assert r["valtozott"] and "foglalt" in (r["tukor_hiba"] or "")
    assert not (t / "claude.md").exists()


def test_foglalt_nevu_idegen_vagy_masik_azonositoju_tukor_marad(tmp_path):
    for tartalom in ("# a felhasználó memóriája\nne bántsd\n", _fejlec("masik") + "\nidegen\n"):
        t = _regi_claude(tmp_path, tartalom)
        assert tarolo.tukrok_potol(tmp_path) == []
        _, ver = tarolo.olvas(tmp_path, "claude")
        tarolo.ir(tmp_path, "claude", tarolo.ures_tabla(f"Új {len(tartalom)}"), ver)
        assert (t / "claude.md").read_text() == tartalom


def test_indulaskor_potolja_a_hianyzo_tukrot_es_takarit(tmp_path):
    t = _regi_claude(tmp_path, _fejlec("claude"))
    tarolo.ir(tmp_path, "fo", tarolo.ures_tabla("Első"), None)
    (t / "fo.md").unlink()                                                    # hiányzó tükör (pl. exFAT-on elbukott)
    tarolo.ir(tmp_path, "masodik", tarolo.ures_tabla("Más"), None)
    (t / "masodik.md").write_text("# a felhasználó fájlja\n")                 # meglévő (idegen): nem íródik felül
    uz = tarolo.tukrok_potol(tmp_path)
    assert (t / "fo.md").read_text().startswith("# Első\n")                  # pótolva
    assert not (t / "claude.md").exists()                                     # a foglalt nevű régi saját tükör törölve
    assert (t / "masodik.md").read_text() == "# a felhasználó fájlja\n"
    assert any("claude" in u for u in uz)


def test_a_szerver_induláskor_potolja_a_tukrot(tmp_path):
    from redstring import szerver
    adat = tmp_path / "adat"
    t = _regi_claude(adat, _fejlec("claude"))
    tarolo.ir(adat, "fo", tarolo.ures_tabla("Első"), None)
    (t / "fo.md").unlink()
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("x", encoding="utf-8")
    s = szerver.epit(adat, web, 0)
    try:
        assert (t / "fo.md").is_file() and not (t / "claude.md").exists()
    finally:
        s.server_close()
 # ------------------------------------------------------------------------------------------------- (export --ki)

@pytest.mark.parametrize("cel", ("CLAUDE.md", "claude.md", "Agents.md", "README.md", "skill.md"))
def test_export_foglalt_nevu_celra_nem_ir(tmp_path, cel):
    from redstring import export
    with pytest.raises(export.CelHiba) as e:
        export.kiir(tmp_path / cel, tarolo.ures_tabla(), felulir=False)
    assert "foglalt" in str(e.value) and not (tmp_path / cel).exists()
    export.kiir(tmp_path / "jegyzet.md", tarolo.ures_tabla(), felulir=False)           # pozitív kontroll
    assert (tmp_path / "jegyzet.md").is_file()


def test_export_rejtett_komponens_megadott_es_feloldott_uton(tmp_path):
    from redstring import export
    rejtett = tmp_path / ".claude"
    rejtett.mkdir()
    (tmp_path / "al").symlink_to(rejtett, target_is_directory=True)
    for cel in (rejtett / "x.canvas", tmp_path / "al" / "x.canvas",                        # megadott és feloldott
                tmp_path / ".nemletezo" / ".." / "x.canvas"):                              # `..` előtti rejtett komponens
        with pytest.raises(export.CelHiba) as e:
            export.kiir(cel, tarolo.ures_tabla(), felulir=False)
        assert "rejtett" in str(e.value)
    assert not list(rejtett.iterdir())
    (tmp_path / "jo").mkdir()
    export.kiir(tmp_path / "jo" / "x.canvas", tarolo.ures_tabla(), felulir=False)       # pozitív kontroll
    assert (tmp_path / "jo" / "x.canvas").is_file()


def test_cli_export_ki_foglalt_es_rejtett_hibakoddal(tmp_path):
    from tesztek.test_cli import fut, kornyezet
    adat = tmp_path / "adat"
    (tmp_path / "h").mkdir()
    env = kornyezet({"REDSTRING_MAPPA": str(adat), "HOME": str(tmp_path / "h")})
    assert fut("kartya", "X", "--tabla", "fo", env=env).returncode == 0
    r = fut("export", "--ki", str(tmp_path / "CLAUDE.md"), env=env)
    assert r.returncode == 1 and "foglalt" in r.stderr and not (tmp_path / "CLAUDE.md").exists()
    r = fut("export", "--ki", str(tmp_path / ".rejtett" / ".." / "x.canvas"), env=env)
    assert r.returncode == 1 and "rejtett" in r.stderr
    r = fut("export", "--ki", str(tmp_path / "ok.canvas"), env=env)                       # pozitív kontroll
    assert r.returncode == 0 and (tmp_path / "ok.canvas").is_file(), r.stderr
 # ----------------------------------------------------------------------------------------- (napi számláló, fsync-hiba)

def test_naplo_fsync_hiba_nem_novelhet_napi_szamlalot(tmp_path, monkeypatch):
    from redstring import kutatas
    tarolo.ir(tmp_path, "fo", alap_tabla(), None)
    ervenyes = os.fsync
    hivasok = []

    def fsync(fd):
        hivasok.append(fd)
        if len(hivasok) == 1:                                # a napló sorának fsync-je az első fsync a felvételben
            raise OSError(5, "I/O hiba")
        return ervenyes(fd)

    monkeypatch.setattr(os, "fsync", fsync)
    with pytest.raises(kutatas.KutatasHiba) as e:
        kutatas.kerelem_letrehoz(tmp_path, "fo", "k-a", None, most=1763460000)
    assert e.value.kod == 500
    monkeypatch.undo()
    assert hivasok, "a mérő nem futott le (pozitív kontroll)"
    assert kutatas.plafon(tmp_path, 1763460001)["ma"] == 0                 # a számláló NEM nőtt
    naplo = kutatas._naplo_ut(tmp_path)
    assert not naplo.exists() or naplo.stat().st_size == 0
    k = kutatas.kerelem_letrehoz(tmp_path, "fo", "k-a", None, most=1763460002)       # pozitív kontroll: a sikeres felvétel növeli
    assert kutatas.plafon(tmp_path, 1763460003)["ma"] == 1 and k["sorszam"] == 1
 # ---------------------------------------------------------------------------- (összefűzéssel elrejtett terminálnév)

def test_a_kod_nem_fuz_ossze_tiltott_nevet():
    """A szivárgás-gát elől összefűzéssel elrejtett név (`"x" + "y"`) a publikus kódban nem maradhat: a konstans-összefűzéseket
    kiértékeljük, és egyik eredmény sem tartalmazhatja a gát által tiltott terminálnevet."""
    import ast
    gyoker = Path(__file__).resolve().parent.parent / "redstring"
    tiltott = "cm" + "ux"

    def ertek(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            return n.value
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
            a, b = ertek(n.left), ertek(n.right)
            return None if a is None or b is None else a + b
        return None

    talalatok = []
    fajlok = sorted(gyoker.glob("*.py"))
    assert len(fajlok) >= 10                                              # pozitív kontroll: tényleg végigment a kódon
    for f in fajlok:
        for csomopont in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(csomopont, ast.BinOp):
                e = ertek(csomopont)
                if e is not None and tiltott in e.lower():
                    talalatok.append(f"{f.name}:{csomopont.lineno}")
    assert not talalatok, talalatok
    kod = (gyoker / "kutatas.py").read_text(encoding="utf-8")
    assert "BURKOLO_ENV" in kod                                           # a funkció megmaradt, a név nélkül (a felhasználó állítja be)
 # ------------------------------------------------------------------ (futás közben betett mély szimlink az érintett alfában)

def _mely_link(mappa: Path, *alfa: str) -> Path:
    """Az indulás UTÁN betett `<alfa>/a/b/link` szimlink (a mappán kívülre mutat)."""
    kinn = mappa.parent / "kinn"
    kinn.mkdir(exist_ok=True)
    mely = mappa.joinpath(*alfa, "a", "b")
    mely.mkdir(parents=True)
    (mely / "link").symlink_to(kinn, target_is_directory=True)
    return mely / "link"


def _indult(tmp_path: Path) -> Path:
    """Szerver-indulás után vagyunk (a `biztosit_alap` lefutott): a fa tiszta, a mély ellenőrzés indulási pillanata elmúlt."""
    from redstring import szerver
    adat = tmp_path / "adat"
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("x", encoding="utf-8")
    s = szerver.epit(adat, web, 0)
    s.server_close()
    return adat


def test_tabla_mentes_es_mentesek(tmp_path):
    adat = _indult(tmp_path)
    t, ver = tarolo.olvas(adat, "fo")
    tarolo.ir(adat, "fo", dict(t, cim="A"), ver)                       # pozitív kontroll: a mentés indulás után megy
    _, ver = tarolo.olvas(adat, "fo")
    _mely_link(adat, "tablak")
    with pytest.raises(tarolo.AlkonyvtarHiba):
        tarolo.ir(adat, "fo", dict(t, cim="B"), ver)
    assert tarolo.olvas(adat, "fo")[0]["cim"] == "A"


def test_mentesek_alfa(tmp_path):
    adat = _indult(tmp_path)
    t, ver = tarolo.olvas(adat, "fo")
    tarolo.ir(adat, "fo", dict(t, cim="A"), ver)
    _mely_link(adat, "mentesek", "fo")
    _, ver = tarolo.olvas(adat, "fo")
    with pytest.raises(tarolo.AlkonyvtarHiba):
        tarolo.ir(adat, "fo", dict(t, cim="B"), ver)


def test_csatolmany(tmp_path):
    from redstring import csatolmany
    adat = _indult(tmp_path)
    png = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
    csatolmany.kep_ment(adat, "fo", png)                                 # pozitív kontroll
    _mely_link(adat, "csatolmanyok", "fo")
    with pytest.raises(csatolmany.CsatolmanyHiba) as e:
        csatolmany.kep_ment(adat, "fo", png + b"x")
    assert e.value.kod == 500


def test_kutatas(tmp_path):
    from redstring import kutatas
    adat = _indult(tmp_path)
    tarolo.ir(adat, "fo", alap_tabla(), tarolo.olvas(adat, "fo")[1])
    kutatas.kerelem_letrehoz(adat, "fo", "k-a", None, most=1763460000)  # pozitív kontroll
    _mely_link(adat, "kutatas", "fo")
    with pytest.raises(tarolo.AlkonyvtarHiba):
        kutatas.kerelem_letrehoz(adat, "fo", "k-b", None, most=1763460100)


def test_export(tmp_path):
    from redstring import export
    adat = _indult(tmp_path)
    export.alap_ut(adat, "fo")                                           # pozitív kontroll
    _mely_link(adat, "export")
    with pytest.raises(tarolo.AlkonyvtarHiba):
        export.alap_ut(adat, "fo")


# ------------------------------------------------------------------------------- kártyahely: a magasság nem alul-becsül
def test_kartyahely_sokoros_alpont_utan_sincs_atfedes():
    """Egy 16 soros alpont (megbeszélési jegyzet) a felületen ≥ 16 × 13px × 1.45 ≈ 302 egység: az új kártya nem csúszhat rá."""
    from redstring import muveletek, tarolo
    jegyzet = "\n".join(f"{i}. sor a megbeszélésről" for i in range(1, 17))
    tabla = tarolo.ures_tabla("t") if hasattr(tarolo, "ures_tabla") else {"nev": "t", "kartyak": [], "madzagok": []}
    tabla, _ = muveletek.kartya_hozzaad(tabla, "Megbeszélés", [jegyzet], forras="proba")
    hosszu = "nagyon hosszú alpont, amit a kártya szélessége többször tördel, " * 6
    for i in range(6):
        tabla, _ = muveletek.kartya_hozzaad(tabla, f"Kártya {i}", [hosszu, "rövid"], forras="proba")
    for i in range(3):
        tabla, _ = muveletek.felvesz(tabla, f"Felvett {i}\nrövid", forras="proba")
    elso = tabla["kartyak"][0]
    assert muveletek.kartya_magassag(elso) >= 302 + 40, "a 16 soros alpont legalább 16 sor"
    dobozok = [muveletek._doboz(k) for k in tabla["kartyak"]]
    atfedo = [(i, j) for i in range(len(dobozok)) for j in range(i + 1, len(dobozok))
              if muveletek._atfed(dobozok[i], dobozok[j])]
    assert atfedo == [], atfedo


def test_kartyahely_becsles_nem_kisebb_a_kirajzolt_meretnel():
    """A becslés legalább akkora, mint a felület VALÓDI (ablak nélküli böngészőben mért) magassága: 361 karakteres alpont egy
    160 szélesre húzott kártyán 672, három álló kép egy alapméretű kártyán 746 egység."""
    from redstring import muveletek
    assert muveletek.kartya_magassag({"cim": "x", "szel": 160, "pontok": [{"szoveg": "a" * 361}], "linkek": []}) >= 672
    assert muveletek.kartya_magassag({"cim": "Kép", "pontok": [], "linkek": [{"tipus": "kep", "url": "x"}] * 3}) >= 746
    keskeny = muveletek.kartya_magassag({"cim": "x", "szel": 160, "pontok": ["szöveg " * 40], "linkek": []})
    szeles = muveletek.kartya_magassag({"cim": "x", "szel": 400, "pontok": ["szöveg " * 40], "linkek": []})
    assert keskeny > szeles, "a keskenyebb kártyán több sor"
