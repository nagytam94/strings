// A táblák ellenőrzése a SZERVER valódi ellenőrzőjével (redstring.tarolo.ervenyesit) — a teszt így nem másolja
// le a szabályokat: amit a szerver 400-zal visszadobna (és ettől a mentés megakadna), azt itt is hibának látjuk.
import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const REPO = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const PYTHON = process.env.PYTHON || (existsSync('/opt/homebrew/bin/python3') ? '/opt/homebrew/bin/python3' : 'python3');
// A futtatás mappája megelőzné a PYTHONPATH-t (a `python -c` a mappát teszi a keresési út elejére): ha a tesztet egy
// MÁSIK példány mappájából indítják, annak az ellenőrzőjét mérnénk. Ezért a saját REPO kerül előre, és a betöltött
// modul helyét ellenőrizzük is.
const KOD = `
import json, os, sys
repo = os.path.realpath(sys.argv[1])
sys.path.insert(0, repo)
from redstring import tarolo
hol = os.path.realpath(tarolo.__file__)
if not hol.startswith(repo + os.sep):
    sys.exit('NEM a saját példány ellenőrzője töltődött be: ' + hol)
ki = []
for t in json.load(sys.stdin):
    try:
        tarolo.ervenyesit(t)
        ki.append(None)
    except tarolo.TablaHiba as h:
        ki.append(str(h))
json.dump(ki, sys.stdout)
`;

/** Minden táblához: null (a szerver elfogadja) vagy a szerver hibaüzenete. */
export function szerverHibak(tablak) {
  const f = spawnSync(PYTHON, ['-c', KOD, REPO], {
    cwd: REPO,
    input: JSON.stringify(tablak), encoding: 'utf8', timeout: 30000, maxBuffer: 64 * 1024 * 1024,
    env: { ...process.env, PYTHONPATH: REPO, PYTHONDONTWRITEBYTECODE: '1' },
  });
  if (f.status !== 0) throw new Error(`a szerver ellenőrzője nem futott le (rc=${f.status}): ${f.stderr || f.error}`);
  return JSON.parse(f.stdout);
}

export const szerverHiba = (tabla) => szerverHibak([tabla])[0];
