// A három színkészlet egyezése: Python (redstring.tarolo.SZINEK) ↔ JS (modell.js SZINEK / SZIN_NEVEK) ↔ CSS (tokens.css, kinezet.css).
// A Pythont VALÓDI python3 hívással olvassuk ki (nem szövegből találgatunk); a CSS-t a fájlokból elemezzük.
// Futtatás: node --test tesztek/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import * as M from '../../web/js/modell.js';

const REPO = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const PYTHON = process.env.PYTHON || (existsSync('/opt/homebrew/bin/python3') ? '/opt/homebrew/bin/python3' : 'python3');
// A saját REPO kerül a keresési út elejére, és a betöltött modul helyét ellenőrizzük (hogy ne egy másik példány készletét mérjük).
const KOD = `
import json, os, sys
repo = os.path.realpath(sys.argv[1])
sys.path.insert(0, repo)
from redstring import tarolo
hol = os.path.realpath(tarolo.__file__)
if not hol.startswith(repo + os.sep):
    sys.exit('NEM a saját példány töltődött be: ' + hol)
json.dump(list(tarolo.SZINEK.items()), sys.stdout, ensure_ascii=False)
`;

function pythonKeszlet() {
  const f = spawnSync(PYTHON, ['-c', KOD, REPO], {
    cwd: REPO, encoding: 'utf8', timeout: 30000, env: { ...process.env, PYTHONPATH: REPO, PYTHONDONTWRITEBYTECODE: '1' },
  });
  if (f.status !== 0) throw new Error(`a Python-készlet nem olvasható ki (rc=${f.status}): ${f.stderr || f.error}`);
  return JSON.parse(f.stdout);   // [[kulcs, magyar név], …] a Python sorrendjében
}

const olvas = (ut) => readFileSync(join(REPO, 'web', ut), 'utf8');
const CSS_FAJLOK = readdirSync(join(REPO, 'web')).filter((f) => f.endsWith('.css'));

/** A CSS szabályai: [{szelektor, torzs}] (a megjegyzések nélkül; a szerkezet lapos, nincs @media-beágyazott színszabály). */
function szabalyok(szoveg) {
  const tiszta = szoveg.replace(/\/\*[\s\S]*?\*\//g, '');
  const ki = [];
  for (const m of tiszta.matchAll(/([^{}]+)\{([^{}]*)\}/g)) ki.push({ szelektor: m[1].trim(), torzs: m[2] });
  return ki;
}

const PY = pythonKeszlet();
const PY_KULCSOK = PY.map(([k]) => k);

test('Python ↔ JS: ugyanazok a kulcsok (ugyanabban a sorrendben) és ugyanazok a magyar nevek', () => {
  assert.equal(PY_KULCSOK.length, 8, 'a Python-készlet 8 színű');
  assert.deepEqual(M.SZINEK, PY_KULCSOK);
  assert.deepEqual(Object.keys(M.SZIN_NEVEK), PY_KULCSOK);
  assert.deepEqual(Object.entries(M.SZIN_NEVEK), PY, 'a magyar (ékezetes) nevek is egyeznek: a menü és a kivonat ugyanazt mondja');
});

test('tokens.css: minden kulcsra van --szin-<kulcs> és --szin-<kulcs>-sotet, érvényes hexszel; nincs két azonos alapszín; nincs idegen token', () => {
  const tokenek = new Map();
  for (const m of olvas('tokens.css').replace(/\/\*[\s\S]*?\*\//g, '').matchAll(/(--szin-[a-z0-9-]+)\s*:\s*([^;]+);/g)) tokenek.set(m[1], m[2].trim());
  const alap = [];
  for (const k of PY_KULCSOK) {
    for (const nev of [`--szin-${k}`, `--szin-${k}-sotet`]) {
      assert.ok(tokenek.has(nev), `hiányzik: ${nev}`);
      assert.match(tokenek.get(nev), /^#[0-9a-fA-F]{6}$/, `${nev} nem érvényes hex: ${tokenek.get(nev)}`);
    }
    alap.push(tokenek.get(`--szin-${k}`).toLowerCase());
  }
  assert.equal(new Set(alap).size, alap.length, `két azonos alapszín: ${alap.join(' ')}`);
  const megengedett = new Set(PY_KULCSOK.flatMap((k) => [`--szin-${k}`, `--szin-${k}-sotet`]));
  for (const nev of tokenek.keys()) assert.ok(megengedett.has(nev), `a készletben nem szereplő token: ${nev}`);
});

test('CSS: minden kulcsnak megvan a [data-szin="<kulcs>"] szabálya, és az a SAJÁT tokenjeire hivatkozik; idegen kulcs / token nincs', () => {
  const megengedett = new Set(PY_KULCSOK);
  const szabaly = new Map();   // kulcs → a [data-szin="kulcs"] szabályok törzsei
  for (const f of CSS_FAJLOK) {
    for (const { szelektor, torzs } of szabalyok(olvas(f))) {
      const kulcsok = Array.from(szelektor.matchAll(/\[data-szin="([^"]*)"\]/g), (m) => m[1]);
      for (const k of kulcsok) {
        assert.ok(megengedett.has(k), `${f}: [data-szin="${k}"] — a kulcs nincs a készletben`);
        if (szelektor.replace(/\s+/g, '') === `[data-szin="${k}"]`) szabaly.set(k, [...(szabaly.get(k) || []), torzs]);
        // a szabály törzsében csak a SAJÁT kulcs tokenjei állhatnak (a szürke szabálya ne a lila tokent használja)
        for (const t of torzs.matchAll(/var\(\s*--szin-([a-z0-9-]+)/g)) {
          assert.ok(t[1] === k || t[1] === `${k}-sotet`, `${f}: a(z) [data-szin="${k}"] szabály idegen tokenre hivatkozik: --szin-${t[1]}`);
        }
      }
    }
    // bárhol hivatkozott --szin-… token a készletből való
    for (const t of olvas(f).replace(/\/\*[\s\S]*?\*\//g, '').matchAll(/var\(\s*--szin-([a-z0-9-]+)/g)) {
      const kulcs = t[1].replace(/-sotet$/, '');
      assert.ok(megengedett.has(kulcs), `${f}: ismeretlen szín-token: --szin-${t[1]}`);
    }
  }
  for (const k of PY_KULCSOK) {
    const torzsek = (szabaly.get(k) || []).join('\n');
    assert.ok(torzsek, `hiányzik a [data-szin="${k}"] szabály`);
    assert.ok(torzsek.includes(`--madzag: var(--szin-${k})`), `[data-szin="${k}"]: a --madzag nem a saját alapszín`);
    assert.ok(torzsek.includes(`--madzag-sotet: var(--szin-${k}-sotet)`), `[data-szin="${k}"]: a --madzag-sotet nem a saját sötét árnyalat`);
  }
});
