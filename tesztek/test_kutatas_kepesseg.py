"""A kutatás opcionális képessége: `kutatas.elerheto()`, az `/api/egeszseg` jelzése és a 503 (nem kerül a sorba).
Hamis `claude` szkripttel — a gép valódi belépés-állapotához nem nyúl."""
from __future__ import annotations

import json
import stat

import pytest

from redstring import api, kutatas, tarolo
from redstring.api import ApiHiba, Kornyezet, kezel


@pytest.fixture(autouse=True)
def _tiszta(monkeypatch):
    monkeypatch.delenv("REDSTRING_KUTATAS", raising=False)   # a conftest „ki”-jét itt felülírjuk
    kutatas.elerheto_torol()
    yield
    kutatas.elerheto_torol()


def hamis_claude(tmp_path, torzs: str, monkeypatch, nev="claude"):
    ut = tmp_path / nev
    ut.write_text("#!/bin/sh\n" + torzs + "\n")
    ut.chmod(ut.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(kutatas, "claude_keres", lambda: str(ut))
    return ut


def test_nincs_claude(monkeypatch):
    monkeypatch.setattr(kutatas, "claude_keres", lambda: None)
    van, ok = kutatas.elerheto()
    assert van is False and "nincs telepítve" in ok


def test_van_de_nincs_belepve(tmp_path, monkeypatch):
    hamis_claude(tmp_path, 'echo \'{"loggedIn": false}\'', monkeypatch)
    van, ok = kutatas.elerheto()
    assert van is False and "bejelentkezve" in ok


def test_van_es_belepve(tmp_path, monkeypatch):
    hamis_claude(tmp_path, 'echo \'{"loggedIn": true, "authMethod": "claude.ai"}\'', monkeypatch)
    assert kutatas.elerheto() == (True, "")


def test_nem_json_kimenet(tmp_path, monkeypatch):
    hamis_claude(tmp_path, "echo Not logged in", monkeypatch)
    van, ok = kutatas.elerheto()
    assert van is False and "nem JSON" in ok


def test_nem_objektum_es_nem_igaz_ertek(tmp_path, monkeypatch):
    hamis_claude(tmp_path, "echo '[true]'", monkeypatch)
    assert kutatas.elerheto()[0] is False
    kutatas.elerheto_torol()
    hamis_claude(tmp_path, 'echo \'{"loggedIn": "true"}\'', monkeypatch)   # csak a valódi igaz számít
    assert kutatas.elerheto()[0] is False


def test_idotullepes(tmp_path, monkeypatch):
    hamis_claude(tmp_path, "sleep 30", monkeypatch)
    monkeypatch.setattr(kutatas, "AUTH_IDOKORLAT", 0.5)
    van, ok = kutatas.elerheto()
    assert van is False and "időtúllépés" in ok


def test_kikapcsolva_env(tmp_path, monkeypatch):
    hamis_claude(tmp_path, 'echo \'{"loggedIn": true}\'', monkeypatch)
    monkeypatch.setenv("REDSTRING_KUTATAS", "ki")
    van, ok = kutatas.elerheto()
    assert van is False and "ki van kapcsolva" in ok


def test_tisztitott_kornyezet(tmp_path, monkeypatch):
    """Az `auth status` a kutató tisztított környezetével fut: a fizetős kulcs-változó nem látszik benne."""
    hamis_claude(tmp_path, 'if [ -n "$ANTHROPIC_API_KEY" ]; then echo \'{"loggedIn": false}\'; '
                           'else echo \'{"loggedIn": true}\'; fi', monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "nem-valodi")
    assert kutatas.elerheto()[0] is True


def test_gyorsitotar(tmp_path, monkeypatch):
    szamlalo = tmp_path / "hivasok"
    hamis_claude(tmp_path, f'echo x >> "{szamlalo}"; echo \'{{"loggedIn": true}}\'', monkeypatch)
    t = [100.0]
    ora = lambda: t[0]
    assert kutatas.elerheto(ora)[0] is True
    t[0] = 150.0                                  # 50 s: még a tárból
    assert kutatas.elerheto(ora)[0] is True
    assert len(szamlalo.read_text().split()) == 1
    t[0] = 161.0                                  # 61 s: újra kérdez
    assert kutatas.elerheto(ora)[0] is True
    assert len(szamlalo.read_text().split()) == 2


# --------------------------------------------------------------------------------------------- az API

def _korny(tmp_path, van: bool):
    k = Kornyezet(tmp_path / "adat", elerheto=lambda: (van, "" if van else "a Claude Code (`claude`) nincs telepítve"))
    tarolo.biztosit_alap(k.mappa)
    return k


def test_egeszseg_kepesseg_nelkul(tmp_path):
    kod, adat = kezel(_korny(tmp_path, False), "GET", "/egeszseg")
    assert kod == 200 and adat["kepessegek"] == ["szin"] and "nincs telepítve" in adat["kutatas_ok"]


def test_egeszseg_kepesseggel(tmp_path):
    kod, adat = kezel(_korny(tmp_path, True), "GET", "/egeszseg")
    assert kod == 200 and adat["kepessegek"] == ["szin", "kutatas"] and "kutatas_ok" not in adat


def _kartyas(tmp_path, van: bool):
    k = Kornyezet(tmp_path / "adat", elerheto=lambda: (van, "" if van else "a Claude Code (`claude`) nincs telepítve"))
    t = tarolo.ures_tabla("Kutatás")
    t["kartyak"] = [{"id": "k-a", "x": 0, "y": 0, "szel": 260, "cim": "Rádió-kampány"}]
    tarolo.ir(k.mappa, "fo", tarolo.ervenyesit(t), None)
    return k


def test_kutatas_503_es_ures_sor(tmp_path):
    k = _kartyas(tmp_path, False)
    indult = []
    k.munkas_indit = lambda mappa: indult.append(mappa)
    with pytest.raises(ApiHiba) as e:
        kezel(k, "POST", "/tabla/fo/kutatas", "", json.dumps({"kartya": "k-a"}).encode())
    assert e.value.kod == 503 and "Claude Code" in e.value.uzenet
    assert indult == [] and not kutatas.van_var(k.mappa)
    assert kezel(k, "GET", "/tabla/fo/kutatas")[1]["keresek"] == []


def test_kutatas_201_ha_elerheto(tmp_path):
    """Pozitív kontroll: ugyanez a kérés elérhető kutatónál bekerül a sorba."""
    k = _kartyas(tmp_path, True)
    indult = []
    k.munkas_indit = lambda mappa: indult.append(mappa)
    kod, _ = kezel(k, "POST", "/tabla/fo/kutatas", "", json.dumps({"kartya": "k-a"}).encode())
    assert kod == 201 and indult and kutatas.van_var(k.mappa)


# ------------------------------------------- az /egeszseg SOHA nem vár a `claude`-ra

def test_egeszseg_nem_var_a_lassu_claude_ra(tmp_path, monkeypatch):
    """Alvó hamis `claude` mellett az `/egeszseg` < 1 s alatt válaszol (`ellenorzes`), az ellenőrzés háttérben fut,
    és a végén a pillanatnyi állapot `van`."""
    import time
    hamis_claude(tmp_path, 'sleep 2; echo \'{"loggedIn": true}\'', monkeypatch)   # a teszt 2 s-ig vár (a valóságban 9)
    k = Kornyezet(tmp_path / "adat")            # alap: a valódi (háttérszálas) ellenőrzés
    tarolo.biztosit_alap(k.mappa)
    t0 = time.monotonic()
    kod, adat = kezel(k, "GET", "/egeszseg")
    kod2, adat2 = kezel(k, "GET", "/egeszseg")
    eltelt = time.monotonic() - t0
    assert kod == 200 and adat["kutatas_allapot"] == "ellenorzes" and "kutatas" not in adat["kepessegek"]
    assert adat2["kutatas_allapot"] == "ellenorzes" and "kutatas_ok" not in adat2
    assert eltelt < 1.0, f"az /egeszseg várt a claude-ra: {eltelt:.2f} s"
    for _ in range(100):                        # a háttér-ellenőrzés végeztével az állapot átbillen
        adat = kezel(k, "GET", "/egeszseg")[1]
        if adat["kutatas_allapot"] != "ellenorzes":
            break
        time.sleep(0.1)
    assert adat["kutatas_allapot"] == "van" and "kutatas" in adat["kepessegek"]


def test_egeszseg_nincs_allapot_okkal(tmp_path, monkeypatch):
    import time
    hamis_claude(tmp_path, 'echo \'{"loggedIn": false}\'', monkeypatch)
    k = Kornyezet(tmp_path / "adat")
    tarolo.biztosit_alap(k.mappa)
    kezel(k, "GET", "/egeszseg")
    for _ in range(100):
        adat = kezel(k, "GET", "/egeszseg")[1]
        if adat["kutatas_allapot"] != "ellenorzes":
            break
        time.sleep(0.1)
    assert adat["kutatas_allapot"] == "nincs" and "bejelentkezve" in adat["kutatas_ok"]


def test_injektalt_elerheto_allapota(tmp_path):
    assert kezel(_korny(tmp_path, True), "GET", "/egeszseg")[1]["kutatas_allapot"] == "van"
    assert kezel(_korny(tmp_path, False), "GET", "/egeszseg")[1]["kutatas_allapot"] == "nincs"


# ------------------------------------------- nvm-claude: a login-shell PATH-ja (Finderből indított app)

@pytest.fixture
def shell_kornyezet(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".nvm" / "bin").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr("pathlib.Path.home", classmethod(lambda cls: home))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.delenv("REDSTRING_SHELL_KERES", raising=False)
    monkeypatch.setattr(kutatas, "_ismert_helyek", lambda: [])
    kutatas.elerheto_torol()
    return home


def _hamis_nvm_claude(home):
    c = home / ".nvm" / "bin" / "claude"
    c.write_text("#!/bin/sh\necho x\n")
    c.chmod(0o755)
    return c


@pytest.mark.skipif(not __import__("os").path.exists("/bin/zsh"), reason="zsh kell")
def test_claude_a_login_shell_zprofile_bol(shell_kornyezet, monkeypatch):
    home = shell_kornyezet
    c = _hamis_nvm_claude(home)
    (home / ".zprofile").write_text('export PATH="%s/.nvm/bin:$PATH"\n' % home)
    monkeypatch.setenv("SHELL", "/bin/zsh")
    assert kutatas.claude_keres() == str(c)


@pytest.mark.skipif(not __import__("os").path.exists("/bin/zsh"), reason="zsh kell")
def test_claude_a_zshrc_bol_is(shell_kornyezet, monkeypatch):
    home = shell_kornyezet
    c = _hamis_nvm_claude(home)
    (home / ".zshrc").write_text('export PATH="%s/.nvm/bin:$PATH"\n' % home)
    monkeypatch.setenv("SHELL", "/bin/zsh")
    # a `-lc` a `.zshrc`-t nem olvassa; az interaktív ág igen (a teljes keresés a gépen talált valódi claude-ot is adhatja)
    assert kutatas._shell_egyszer("/bin/zsh", "-lic") == str(c)


@pytest.mark.skipif(not __import__("os").path.exists("/bin/zsh"), reason="zsh kell")
def test_loggo_shell_idokorlattal_nem_akad_el(shell_kornyezet, monkeypatch):
    import time
    home = shell_kornyezet
    (home / ".zprofile").write_text("sleep 30\n")
    monkeypatch.setenv("SHELL", "/bin/zsh")
    monkeypatch.setattr(kutatas, "SHELL_IDOKORLAT", 0.5)
    t0 = time.monotonic()
    assert kutatas.claude_keres() is None
    assert time.monotonic() - t0 < 5


@pytest.mark.skipif(not __import__("os").path.exists("/bin/zsh"), reason="zsh kell")
def test_burkolo_ut_a_shellbol_sem_kell(shell_kornyezet, monkeypatch):
    home = shell_kornyezet
    monkeypatch.setenv(kutatas.BURKOLO_ENV, "wraptool")
    burkolo = "wraptool-bin"
    (home / burkolo).mkdir()
    c = home / burkolo / "claude"
    c.write_text("#!/bin/sh\n")
    c.chmod(0o755)
    (home / ".zprofile").write_text('export PATH="%s/%s:$PATH"\n' % (home, burkolo))
    monkeypatch.setenv("SHELL", "/bin/zsh")
    assert kutatas.claude_keres() is None


def test_az_egeszseg_nem_var_a_lassu_shellre(tmp_path, monkeypatch):
    """A shell-keresés a háttérszálban fut: lassú shell mellett sem vár az /egeszseg."""
    import time

    def lassu():
        time.sleep(2)
        return None
    monkeypatch.setattr(kutatas, "claude_keres", lassu)
    k = Kornyezet(tmp_path / "adat")
    tarolo.biztosit_alap(k.mappa)
    t0 = time.monotonic()
    adat = kezel(k, "GET", "/egeszseg")[1]
    assert adat["kutatas_allapot"] == "ellenorzes" and time.monotonic() - t0 < 1.0
