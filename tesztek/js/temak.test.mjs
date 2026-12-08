// A kinézetek (web/temak.css) és a választó logikája (web/js/temak.js): minden változat minden módban megadja a kötelező
// tokeneket; a Papír értékei azonosak a tokens.css-ével (az alap változatlan); a kontraszt elég (kis szöveg 4,5:1, a madzag és
// a tűk 3:1 a vásznon — sötéten is); a mód feloldása; a tema-elo.js (klasszikus szkript) ugyanazokat a kulcsokat és értékeket használja.
// A CSS-t a fájlból elemezzük (RS_TEMAK_CSS: másik fájl — a piros ág próbájához). Futtatás: node --test tesztek/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { KINEZETEK, MODOK, KULCS, ervenyes, modFeloldas, mentettBetolt, mentettIr } from '../../web/js/temak.js';

const REPO = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const CSS = readFileSync(process.env.RS_TEMAK_CSS || join(REPO, 'web', 'temak.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
const TOKENS = readFileSync(join(REPO, 'web', 'tokens.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

function tokenek(szoveg) {
  const t = {};
  for (const m of szoveg.matchAll(/(--[a-z0-9-]+)\s*:\s*([^;]+);/g)) t[m[1]] = m[2].trim().replace(/\s+/g, ' ');
  return t;
}
function blokk(valaszto) {
  const i = CSS.indexOf(`${valaszto} {`);
  assert.ok(i >= 0, `hiányzó blokk: ${valaszto}`);
  return tokenek(CSS.slice(i, CSS.indexOf('}', i)));
}
const lin = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
const lum = (h) => { const [r, g, b] = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)); return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b); };
const kontraszt = (a, b) => { const [x, y] = [lum(a), lum(b)]; return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
const HEX = /^#[0-9A-Fa-f]{6}$/;

const KOTELEZO = ['--canvas', '--base', '--raised', '--inset', '--text', '--text-2', '--text-3', '--line', '--line-2', '--acc', '--on-acc', '--acc-vonal',
  '--acc-halvany', '--fo', '--on-fo', '--warn', '--err', '--ok', '--raise', '--raise-hi', '--sink', '--papir', '--papir-fent', '--font', '--mono',
  '--r-xs', '--r-sm', '--r-md', '--r-kartya', '--r-gomb', '--r-keret', '--madzag', '--madzag-sotet', '--madzag-feny', '--madzag-arny', '--cerna', '--racs',
  ...['piros', 'narancs', 'sarga', 'zold', 'turkiz', 'kek', 'lila', 'szurke'].flatMap((k) => [`--szin-${k}`, `--szin-${k}-sotet`])];
const SZINEK = KOTELEZO.filter((k) => /^--szin-[a-z]+$/.test(k));
const VALTOZATOK = KINEZETEK.filter((k) => k.id !== 'papir').map((k) => k.id);

test('minden változat minden módban megadja a kötelező tokeneket (a Papír is)', () => {
  assert.deepEqual(VALTOZATOK, ['lime', 'tegla', 'zsalya', 'riport']);
  const mind = [['papir', blokk('[data-kinezet="papir"]')], ...VALTOZATOK.flatMap((v) => ['vilagos', 'sotet'].map((m) => [`${v}/${m}`, blokk(`[data-kinezet="${v}"][data-mod="${m}"]`)]))];
  for (const [nev, t] of mind) {
    for (const k of KOTELEZO) assert.ok(t[k], `${nev}: hiányzik a ${k}`);
    for (const k of ['--canvas', '--base', '--raised', '--inset', '--text', '--text-2', '--text-3', '--acc', '--err', ...SZINEK, ...(nev === 'papir' ? [] : ['--acc-vonal'])]) {
      assert.match(t[k], HEX, `${nev}: a ${k} nem hex (${t[k]})`);
    }
  }
});

test('a Papír azonos a tokens.css-szel (az alap változatlan), és a madzag jele #B9112D marad', () => {
  const alap = tokenek(TOKENS.slice(TOKENS.indexOf(':root')));
  const papir = blokk('[data-kinezet="papir"]');
  for (const [k, v] of Object.entries(alap)) {
    if (k === 'color-scheme') continue;
    assert.equal(papir[k], v, `Papír ${k}: ${papir[k]} ≠ tokens.css ${v}`);
  }
  assert.equal(alap['--madzag'].toLowerCase(), '#b9112d');
  for (const v of VALTOZATOK) assert.equal(blokk(`[data-kinezet="${v}"][data-mod="vilagos"]`)['--szin-piros'].toLowerCase(), '#b9112d', `${v} világos: a madzag piros jele`);
  assert.match(readFileSync(join(REPO, 'web', 'logo-jel.svg'), 'utf8'), /B9112D/i);
});

test('kontraszt: a szöveg 4,5:1, a madzag és a tűk 3:1 a vásznon (sötéten is), a madzag sötéten világosabb a jel pirosánál', () => {
  for (const v of VALTOZATOK) {
    for (const m of ['vilagos', 'sotet']) {
      const t = blokk(`[data-kinezet="${v}"][data-mod="${m}"]`);
      const nev = `${v}/${m}`;
      const hattér = [t['--canvas'], t['--base'], t['--raised'], t['--inset']];
      for (const h of hattér) {
        assert.ok(kontraszt(t['--text'], h) >= 4.5, `${nev}: --text ${h}-en ${kontraszt(t['--text'], h).toFixed(2)}`);
        assert.ok(kontraszt(t['--text-2'], h) >= 4.5, `${nev}: --text-2 ${h}-en ${kontraszt(t['--text-2'], h).toFixed(2)}`);
      }
      assert.ok(kontraszt(t['--text-3'], t['--raised']) >= 4.5, `${nev}: --text-3 a --raised-en`);
      for (const h of [t['--canvas'], t['--base'], t['--inset']]) assert.ok(kontraszt(t['--text-3'], h) >= 3, `${nev}: --text-3 ${h}-en`);
      for (const h of [t['--canvas'], t['--base'], t['--raised']]) {
        assert.ok(kontraszt(t['--err'], h) >= 3, `${nev}: --err ${h}-en`);
        assert.ok(kontraszt(t['--acc-vonal'], h) >= 3, `${nev}: --acc-vonal ${h}-en`);
      }
      assert.ok(kontraszt(t['--on-acc'], t['--acc']) >= 4.5, `${nev}: --on-acc a --acc-n`);
      assert.ok(kontraszt(t['--on-fo'], t['--fo']) >= 4.5, `${nev}: --on-fo a --fo-n`);
      for (const k of SZINEK) assert.ok(kontraszt(t[k], t['--canvas']) >= 3, `${nev}: ${k} a vásznon ${kontraszt(t[k], t['--canvas']).toFixed(2)} < 3`);
      if (m === 'sotet') assert.ok(lum(t['--szin-piros']) > lum('#B9112D'), `${nev}: a madzag sötéten nem lett világosabb`);
    }
  }
});

test('a mód feloldása: a Papír mindig világos, „rendszer” a böngésző kérését követi, a rossz érték az alapra esik', () => {
  assert.equal(modFeloldas('papir', 'sotet', () => true), 'vilagos');
  assert.equal(modFeloldas('lime', 'sotet', () => false), 'sotet');
  assert.equal(modFeloldas('lime', 'vilagos', () => true), 'vilagos');
  assert.equal(modFeloldas('riport', 'rendszer', () => true), 'sotet');
  assert.equal(modFeloldas('riport', 'rendszer', () => false), 'vilagos');
  assert.deepEqual(ervenyes('neon', 'sotet2'), { kinezet: 'papir', mod: 'rendszer' });
  const tar = new Map();
  const mock = { getItem: (k) => tar.get(k) ?? null, setItem: (k, v) => tar.set(k, v) };
  mentettIr('zsalya', 'sotet', mock);
  assert.deepEqual(mentettBetolt(mock), { kinezet: 'zsalya', mod: 'sotet' });
  tar.set(KULCS, '{nem json');
  assert.deepEqual(mentettBetolt(mock), { kinezet: 'papir', mod: 'rendszer' });
});

test('a tema-elo.js (első kirajzolás előtti szkript) ugyanazt a kulcsot és ugyanazokat az értékeket használja', () => {
  const s = readFileSync(join(REPO, 'web', 'tema-elo.js'), 'utf8');
  assert.ok(s.includes(`'${KULCS}'`), 'a localStorage-kulcs eltér a temak.js-étől');
  const lista = (nev) => [...new RegExp(`var ${nev} = \\[([^\\]]*)\\]`).exec(s)[1].matchAll(/'([a-z]+)'/g)].map((m) => m[1]);
  assert.deepEqual(lista('K'), KINEZETEK.map((k) => k.id));
  assert.deepEqual(lista('M'), MODOK.map((m) => m.id));
  const html = readFileSync(join(REPO, 'web', 'index.html'), 'utf8');
  assert.ok(html.indexOf('tema-elo.js') < html.indexOf('tokens.css'), 'a tema-elo.js a stíluslapok ELŐTT kell betöltődjön (villanásmentes indulás)');
});
