"""`redstring parancs-telepites` — a Claude-skill ága (ideiglenes HOME-mal)."""
from __future__ import annotations

from tesztek.test_cli import fut, kornyezet


def _telepit(tmp_path, home):
    return fut("parancs-telepites", "--cel", str(tmp_path / "bin"), env=kornyezet({"HOME": str(home)}))


def test_skill_felkerul_ha_van_claude_es_frissul_a_sajat(tmp_path):
    home = tmp_path / "h"
    (home / ".claude").mkdir(parents=True)
    r = _telepit(tmp_path, home)
    cel = home / ".claude" / "skills" / "strings" / "SKILL.md"
    assert r.returncode == 0 and cel.is_file() and cel.read_text().startswith("---\nname: strings"), r.stdout + r.stderr
    cel.write_text("régi saját változat")                          # a jelző miatt a mienk: frissíthető
    assert _telepit(tmp_path, home).returncode == 0 and cel.read_text().startswith("---\nname: strings")


def test_skill_kimarad_claude_nelkul(tmp_path):
    home = tmp_path / "h"
    home.mkdir()
    r = _telepit(tmp_path, home)
    assert r.returncode == 0 and "kimarad" in r.stdout and not (home / ".claude").exists()


def test_idegen_skillt_nem_ir_felul(tmp_path):
    home = tmp_path / "h"
    mappa = home / ".claude" / "skills" / "strings"
    mappa.mkdir(parents=True)
    (mappa / "SKILL.md").write_text("valaki másé")
    r = _telepit(tmp_path, home)
    assert r.returncode == 0 and "nem a miénk" in r.stderr
    assert (mappa / "SKILL.md").read_text() == "valaki másé"
