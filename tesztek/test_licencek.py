"""app/licencek/letolt.sh próbája: hamis (file://) forrással — a fájlok, a MANIFEST.sha256 és a THIRD-PARTY-NOTICES.txt elkészül."""
import json
import shutil
import subprocess
from pathlib import Path

GYOKER = Path(__file__).resolve().parents[1]


def _fut(tmp_path, nevek):
    forras = tmp_path / "forras"
    forras.mkdir()
    for n in nevek:
        (forras / n).write_text("licenc " + n + "\n")
    (forras / "README.md").write_text("nem licenc\n")
    lista = [{"name": n, "type": "file"} for n in nevek] + [{"name": "README.md", "type": "file"}, {"name": "LICENSE.mappa.txt", "type": "dir"}]
    (tmp_path / "lista.json").write_text(json.dumps(lista))
    cel = tmp_path / "licencek"
    cel.mkdir()
    shutil.copy(GYOKER / "app" / "licencek" / "letolt.sh", cel / "letolt.sh")
    env = {"PATH": "/usr/bin:/bin:/opt/homebrew/bin", "RS_LIC_LISTA_URL": "file://" + str(tmp_path / "lista.json"), "RS_LIC_RAW_ALAP": "file://" + str(forras)}
    return cel, subprocess.run(["bash", str(cel / "letolt.sh")], env=env, capture_output=True, text=True, timeout=60)


def test_letolt_elkesziti_a_manifestet_es_a_jegyzeket(tmp_path):
    nevek = ["LICENSE.cpython.txt", "LICENSE.openssl-3.txt", "LICENSE.tcl.txt"]
    cel, p = _fut(tmp_path, nevek)
    assert p.returncode == 0, p.stdout + p.stderr
    ellenorzes = subprocess.run(["shasum", "-a", "256", "-c", "MANIFEST.sha256"], cwd=cel, capture_output=True, text=True)
    assert ellenorzes.returncode == 0 and ellenorzes.stdout.count(": OK") == 3
    jegyzek = (cel / "THIRD-PARTY-NOTICES.txt").read_text(encoding="utf-8")
    assert "OpenSSL" in jegyzek and all(n in jegyzek for n in nevek) and "README.md" not in jegyzek


def test_keves_licencfajl_hiba(tmp_path):
    cel, p = _fut(tmp_path, ["LICENSE.cpython.txt"])
    assert p.returncode == 1 and "kevés" in p.stderr and not (cel / "MANIFEST.sha256").exists()
