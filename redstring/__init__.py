"""Strings — nyomozófal-jellegű ötlettábla (Python-mag: tároló, műveletek, linkek, export, szerver, parancs)."""
from __future__ import annotations

from pathlib import Path


def _verzio() -> str:
    """A repó gyökerében lévő VERSION fájl tartalma (hiányában 0.0.0.0)."""
    try:
        szoveg = (Path(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "0.0.0.0"
    return szoveg or "0.0.0.0"


VERZIO = _verzio()
