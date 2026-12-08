"""bin/redstring: a PYTHONDONTWRITEBYTECODE a beépített Python MINDEN hívása előtt él (a verzió-ellenőrző hívás előtt is),
különben a futás __pycache__-t ír a bundle Python-mappájába, és az ad-hoc pecsét (codesign --verify) törik."""
import os
import platform
import shutil
import subprocess
from pathlib import Path

GYOKER = Path(__file__).resolve().parents[1]


def test_a_bundle_python_minden_hivasa_bajtkod_iras_nelkul_megy(tmp_path):
    res = tmp_path / "Strings.app" / "Contents" / "Resources"
    bin_ = res / "app" / "bin"
    bin_.mkdir(parents=True)
    shutil.copy(GYOKER / "bin" / "redstring", bin_ / "redstring")
    py = res / ("python-" + platform.machine()) / "bin" / "python3"
    py.parent.mkdir(parents=True)
    naplo = tmp_path / "hivasok.txt"
    py.write_text('#!/bin/sh\nprintf "%%s\\n" "${PYTHONDONTWRITEBYTECODE:-URES}" >> "%s"\nexit 0\n' % naplo)
    py.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
    p = subprocess.run([str(bin_ / "redstring"), "olvas"], capture_output=True, text=True, env=env, timeout=30)
    assert p.returncode == 0, p.stderr
    sorok = naplo.read_text().split()
    assert len(sorok) >= 2, "a verzió-ellenőrző és a tényleges hívás is látszik"
    assert set(sorok) == {"1"}, sorok
