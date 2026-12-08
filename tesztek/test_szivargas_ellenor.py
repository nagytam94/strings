"""scripts/szivargas_ellenor.py: az általános (név nélküli) szivárgás-ellenőrző fail-closed viselkedése."""
import bz2
import gzip
import importlib.util
import io
import lzma
import os
import struct
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

import pytest

GYOKER = Path(__file__).resolve().parents[1]
UT = GYOKER / "scripts" / "szivargas_ellenor.py"
_spec = importlib.util.spec_from_file_location("szivargas_ellenor_teszt", UT)
E = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(E)

GEP = "/Us" + "ers/kiss/Dokumentumok/titkos.json"
POSTA = "kiss@" + "cegem.hu"


def png(*chunkok):
    ki = b"\x89PNG\r\n\x1a\n"
    for tipus, test in chunkok:
        ki += struct.pack(">I", len(test)) + tipus + test + b"\0\0\0\0"
    return ki


IHDR = (b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
IDAT = (b"IDAT", zlib.compress(b"\0\xff\xff\xff"))
IEND = (b"IEND", b"")


def zipbe(szoveg):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("x/y.txt", szoveg)
    return b.getvalue()


LELETES = {
    "kontroll.txt": GEP.encode(),
    "tEXt.png": png(IHDR, (b"tEXt", b"Comment\0" + GEP.encode()), IDAT, IEND),
    "zTXt.png": png(IHDR, (b"zTXt", b"Comment\0\0" + zlib.compress(GEP.encode())), IDAT, IEND),
    "iTXt.png": png(IHDR, (b"iTXt", b"Comment\0\x01\0\0\0" + zlib.compress(GEP.encode())), IDAT, IEND),
    "kep.jpg": b"\xff\xd8\xff\xfe" + struct.pack(">H", len(GEP) + 2) + GEP.encode() + b"\xff\xd9",
    "le.txt": b"\xff\xfe" + GEP.encode("utf-16-le"),
    "be.txt": b"\xfe\xff" + GEP.encode("utf-16-be"),
    "paratlan.dat": b"\0\1\2" + GEP.encode("utf-16-le") + b"\0\0",
    "nul.dat": b"\0\0\0" + GEP.encode() + b"\0",
    "a.zip": zipbe(GEP),
    "a.gz": gzip.compress(GEP.encode()),
    "a.bz2": bz2.compress(GEP.encode()),
    "a.xz": lzma.compress(GEP.encode()),
    "url.txt": ("https://pelda.hu/?email=" + POSTA).encode(),
    "url_ut.txt": ("https://pelda.hu/" + POSTA + "/x").encode(),
    "titok16.dat": ("k = 'ghp" + "_abcdef'").encode("utf-16-le"),
    "x.7z": b"7z\xbc\xaf\x27\x1c\0\4abcdef",
    "csonka.png": b"\x89PNG\r\n\x1a\n\0\0\xff\xffzTXt",
    "rossz.gz": b"\x1f\x8b\x08\0garbage",
}


@pytest.mark.parametrize("nev", sorted(LELETES))
def test_megkerules_lelet(tmp_path, nev):
    (tmp_path / nev).write_bytes(LELETES[nev])
    assert any(x[0] == nev for x in E.fa_vizsgal(str(tmp_path))), nev


def test_tiszta_fa_es_tiszta_binarisok_nem_leletek(tmp_path):
    (tmp_path / "a.txt").write_text("semmi különös\nkep = 'icon_16x16@2x.png'\nu = 'https://user:jelszo@www.pelda.hu/a'\n")
    (tmp_path / "v.dat").write_bytes(bytes((i * 73 + 11) % 251 for i in range(4096)))
    (tmp_path / "t.png").write_bytes(png(IHDR, (b"tEXt", b"Software\0Strings"), IDAT, IEND))
    (tmp_path / "t.zip").write_bytes(zipbe("rendben"))
    assert E.fa_vizsgal(str(tmp_path)) == []


def test_szimlink_maga_lelet(tmp_path):
    os.symlink("/nincs/ilyen", tmp_path / "torott")
    os.mkdir(tmp_path / "mappa")
    os.symlink("mappa", tmp_path / "mappalink")
    os.symlink("hova.txt", tmp_path / "ok")
    talalt = {x[0] for x in E.fa_vizsgal(str(tmp_path)) if x[2] == "szimlink"}
    assert talalt == {"torott", "mappalink", "ok"}


def test_nem_szabalyos_es_olvashatatlan_fajl(tmp_path):
    os.mkfifo(tmp_path / "cso")
    zart = tmp_path / "zart.txt"
    zart.write_text("x\n")
    os.chmod(zart, 0)
    try:
        talalt = {x[0]: x[2] for x in E.fa_vizsgal(str(tmp_path))}
    finally:
        os.chmod(zart, 0o600)
    assert talalt["cso"] == "nem-vizsgalhato"
    if os.geteuid() != 0:
        assert talalt["zart.txt"] == "olvashatatlan"


def test_tul_nagy_fajl_nem_tiszta(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "MAX_FAJL", 1000)
    (tmp_path / "nagy.bin").write_bytes(b"\0" * 2000)
    assert any(x[2] == "nem-vizsgalhato" for x in E.fa_vizsgal(str(tmp_path)))


def test_fajlnev_is_lelet(tmp_path):
    (tmp_path / (GEP.replace("/", "_") + ".txt")).write_text("x\n")
    (tmp_path / ("a" + POSTA + ".txt")).write_text("x\n")
    assert any(x[2].endswith("(fájlnév)") for x in E.fa_vizsgal(str(tmp_path)))


def test_parancssor(tmp_path):
    (tmp_path / "a.txt").write_text("rendben\n")
    futtat = lambda *a: subprocess.run([sys.executable, str(UT), *a], capture_output=True, text=True)
    assert futtat(str(tmp_path)).returncode == 0
    (tmp_path / "b.txt").write_bytes(GEP.encode("utf-16-le"))
    assert futtat(str(tmp_path)).returncode == 1
    assert futtat().returncode == 2 and futtat("/nincs/ilyen").returncode == 2
