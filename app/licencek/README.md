# Harmadik fél licencei (a beépített Python)

A letölthető csomagba beépített Python a python-build-standalone `install_only_stripped` változata, amelyből a licencmappa hiányzik.
Ide kerül a hozzá tartozó, RÖGZÍTETT licenctartalom:

- `LICENSE.*.txt` — a `github.com/astral-sh/python-build-standalone` repó `20261201` címkéjének gyökeréből (OpenSSL, Tcl/Tk, SQLite,
  libffi, zlib, bzip2, xz, mpdecimal, expat, …), a `letolt.sh` tölti le egyszer;
- `MANIFEST.sha256` — a fájlok sha256-ja (a `letolt.sh` írja; az `epit.sh` a bundle-be másolás előtt ellenőrzi);
- `THIRD-PARTY-NOTICES.txt` — az összetevők jegyzéke (a `letolt.sh` írja).

Az `app/epit.sh` ezeket a bundle `Contents/Resources/LICENSES/` és `Contents/Resources/THIRD-PARTY-NOTICES.txt` helyére másolja
(a `LICENSE`-szel együtt), az aláírás előtt; a `scripts/build-release.sh` a zip gyökerébe is teszi a `LICENSE`-t és a
`THIRD-PARTY-NOTICES.txt`-t. Ha beépített Python kerülne a bundle-be, de a `MANIFEST.sha256` vagy a jegyzék hiányzik / nem egyezik,
az építés megáll.

Frissítés (új python-build-standalone címkénél, a `scripts/build-release.sh` rögzített bemeneteivel együtt): a `CIMKE` átírása a
`letolt.sh`-ban, futtatás, a keletkezett fájlok commitolása.
