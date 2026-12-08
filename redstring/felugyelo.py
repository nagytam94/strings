"""felugyelo — apró felügyelő folyamat a kutatónak (a munkás halálát túlélő időkorlát és kizárólagosság).

Hívás (a munkás indítja, `python -I <ez a fájl> <szülő-PID> <határidő mp> -- <parancs…>`): a parancsot SAJÁT
folyamatcsoportban indítja (a stdin / stdout / stderr öröklődik, a felügyelő maga nem olvas és nem ír semmit), és
rövid időközönként figyeli: (a) letelt-e a határidő (MONOTON órán), (b) megszűnt-e a szülője (a `getppid` megváltozott
— a munkás meghalt). Bármelyik esetén a kutató folyamatcsoportját (annak gyerekeivel együtt) megöli. Így a munkás
halála után a kutató legfeljebb ~`IDOKOZ` mp-ig él még. Kilépési kód: a kutatóé; 124 határidőnél, 125 a szülő
megszűnésénél, 127 ha a parancs nem indítható. Csak stdlib; semmit nem importál a csomagból (külön, izolált Python).
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time

IDOKOZ = 0.2
HATARIDO_RC = 124
SZULO_RC = 125
NEM_INDUL_RC = 127


def _megol(pid: int) -> None:
    """A kutató folyamatcsoportjának megölése (a csoport = a kutató PID-je: `start_new_session`)."""
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def fut(szulo: int, ido: float, parancs: list) -> int:
    """A felügyelet: lásd a modul leírását. Visszaad: a kilépési kód."""
    if os.getppid() != szulo:
        return SZULO_RC                       # a munkás már az indulás előtt meghalt: a kutatót el sem indítjuk
    hatar = time.monotonic() + ido
    try:
        p = subprocess.Popen(parancs, start_new_session=True)
    except OSError as exc:
        sys.stderr.write(f"felugyelo: a kutató nem indítható: {exc}\n")
        return NEM_INDUL_RC

    def lelo(_szam, _keret) -> None:          # a munkás leállítja (SIGTERM): a kutató is vele megy
        _megol(p.pid)
        os._exit(SZULO_RC)

    signal.signal(signal.SIGTERM, lelo)
    signal.signal(signal.SIGHUP, lelo)
    while True:
        rc = p.poll()
        if rc is not None:
            _megol(p.pid)                     # a kilépett kutató esetleg hátrahagyott gyerekeit is
            return rc if rc >= 0 else 128 - rc
        if os.getppid() != szulo:
            _megol(p.pid)
            p.wait()
            return SZULO_RC
        if time.monotonic() >= hatar:
            _megol(p.pid)
            p.wait()
            return HATARIDO_RC
        time.sleep(IDOKOZ)


def main(argv: list) -> int:
    if len(argv) < 5 or argv[3] != "--":
        sys.stderr.write("használat: felugyelo.py <szülő-PID> <határidő mp> -- <parancs…>\n")
        return 2
    try:
        szulo, ido = int(argv[1]), float(argv[2])
    except ValueError:
        sys.stderr.write("felugyelo: a szülő-PID és a határidő szám kell\n")
        return 2
    return fut(szulo, ido, argv[4:])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
