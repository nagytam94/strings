"""Közös tesztbeállítás — EGY tartalom, KÉT helyen: `tesztek/conftest.py` és `kiadas/publikus/tesztek/conftest.py` (a kiadott fában a
publikus tesztmappa a `tesztek/` fölé íródik, ezért a két fájlnak azonosnak kell lennie; ezt a `kiadas/tesztek/test_conftest_azonos.py` őrzi).

1. Minden teszt ideiglenes HOME-mal fut: se a valódi `~/.claude`, `~/RedString`, `~/Applications`, se a `~/Library` nem érintett
   (a gyerekfolyamatok — pl. `parancs-telepites` — sem).
2. A tesztek alapból NEM hívják a valódi `claude auth status`-t (a gép állapotától független eredmény) — a kutatás képessége
   kikapcsolt; a kutatás-képesség tesztjei és a beinjektált kutatós tesztek felülírják.
3. GÉPI GÁT: `.app/Contents/MacOS/` alatti programot (egy telepített / kicsomagolt app futtatható fájlját) a tesztek alapból NEM
   indíthatnak — egy módosított, ad-hoc aláírt bundle indításakor a macOS „sérült” ablakot dob a gép képernyőjére. A gát a
   `subprocess.Popen` (és így a `run` / `check_output` / `call`) indításait vizsgálja: ha a program (`args[0]` / `executable`) vagy a
   relatív program munkakönyvtára `.app/Contents/MacOS` elemre mutat, `GazdaIndulasTiltva`-t dob, és a folyamat NEM indul. Feloldás
   kizárólag kifejezett kéréssel: `STRINGS_GAZDA_INDITAS=1` (csak olyan gépen, ahol ez nem zavar: pl. a VM-próba).
   Az ág fedése: a hamis `ps` / `lsof` tesztek (test_bootstrap.py), amelyek semmit nem indítanak.
   Korlát: a gát a Python-szintű indítást fogja (Popen); a shell-szkriptek saját gyerekfolyamatait (pl. a bootstrap.sh `open`
   hívását) nem — ezeket a tesztek `--nem-indit`-tel futtatják."""
from __future__ import annotations

import os
import subprocess

import pytest

try:                                   # a csonka próba-fában (kiadó tesztje) nincs `redstring.kutatas`: a kutatás-fixture ott kimarad
    from redstring import kutatas
except ImportError:
    kutatas = None

ENGEDELY_ENV = "STRINGS_GAZDA_INDITAS"
_APP_FUTTATHATO = ".app/contents/macos"


class GazdaIndulasTiltva(RuntimeError):
    """Egy teszt `.app/Contents/MacOS/` alatti programot próbált indítani a gazdán (STRINGS_GAZDA_INDITAS=1 nélkül)."""


def gazda_inditas_engedett() -> bool:
    return os.environ.get(ENGEDELY_ENV) == "1"


def _app_futtathatora_mutat(args, executable=None, cwd=None) -> str | None:
    """A gyanús elem (szöveg), ha az indítás `.app/Contents/MacOS` útra mutat; különben None. Relatív programnevet (`./Strings`)
    a `cwd` szerint is megnézi."""
    elemek: list = []
    if isinstance(args, (str, bytes, os.PathLike)):
        elemek.append(args)                       # shell-szöveg / egyetlen út: az egészet vizsgáljuk
    elif args:
        elemek.append(args[0])                    # a PROGRAM (nem az argumentumai: `lipo -archs …/MacOS/Strings` csak olvas)
    if executable is not None:
        elemek.append(executable)
    for elem in elemek:
        szoveg = os.fsdecode(elem) if isinstance(elem, (bytes, os.PathLike)) else str(elem)
        if _APP_FUTTATHATO in szoveg.lower().replace("\\", "/"):
            return szoveg
    if cwd is not None and elemek and _APP_FUTTATHATO in os.fsdecode(cwd).lower().replace("\\", "/"):
        return f"{os.fsdecode(cwd)} (munkakönyvtár)"
    return None


def gat_csomagol(eredeti_init):
    """A Popen `__init__` köré tett gát (külön függvény, hogy a gát maga is tesztelhető legyen)."""
    def __init__(self, args, *a, **k):
        if not gazda_inditas_engedett():
            gyanus = _app_futtathatora_mutat(args, k.get("executable"), k.get("cwd"))
            if gyanus:
                raise GazdaIndulasTiltva(
                    f"tiltott indítás a gazdán: {gyanus} — egy `.app/Contents/MacOS/` alatti program indítása „sérült” "
                    f"ablakot dobhat a képernyőre. Csak {ENGEDELY_ENV}=1 mellett engedett (VM-próba).")
        return eredeti_init(self, args, *a, **k)
    return __init__


@pytest.fixture(autouse=True)
def _ideiglenes_home(monkeypatch, tmp_path_factory):
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))


@pytest.fixture(autouse=True)
def _kutatas_alapbol_ki(monkeypatch):
    monkeypatch.setenv("REDSTRING_KUTATAS", "ki")
    monkeypatch.setenv("REDSTRING_SHELL_KERES", "ki")   # a valódi login-shell kérdezése a gép állapotától függ
    if kutatas is not None:
        kutatas.elerheto_torol()
    yield
    if kutatas is not None:
        kutatas.elerheto_torol()


@pytest.fixture(autouse=True)
def _gazda_inditas_gat(monkeypatch):
    monkeypatch.setattr(subprocess.Popen, "__init__", gat_csomagol(subprocess.Popen.__init__))
    yield


def pytest_report_header(config):
    return f"gazda-indítás gát: {'FELOLDVA (' + ENGEDELY_ENV + '=1)' if gazda_inditas_engedett() else 'aktív'}"
