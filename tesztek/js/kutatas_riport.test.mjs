// A „Kutasd ki” riportfájl (redstring.kutatas.riport_szoveg) a VALÓDI megjelenítő-elemzővel (web/js/markdown.js):
// az ellenséges kutató-szöveg nem hozhat létre új címsort / kódblokkot / táblát / vonalat / idézetet, és nem
// törheti el vagy hamisíthatja a forrás-linket. A riport szövegét a Python generálja (a szerver valódi függvénye),
// az elemzést a böngészőben is futó modul végzi — a teszt nem másolja le egyik szabályt sem.
// Futtatás: node --test tesztek/js/
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { mdElemez } from '../../web/js/markdown.js';

const REPO = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const PYTHON = process.env.PYTHON || (existsSync('/opt/homebrew/bin/python3') ? '/opt/homebrew/bin/python3' : 'python3');
// A saját REPO kerül a keresési út elejére, és a betöltött modul helyét ellenőrizzük (mint a szerver_ellenor.mjs-ben).
const KOD = `
import json, os, sys
repo = os.path.realpath(sys.argv[1])
sys.path.insert(0, repo)
from redstring import kutatas
hol = os.path.realpath(kutatas.__file__)
if not hol.startswith(repo + os.sep):
    sys.exit('NEM a saját példány töltődött be: ' + hol)
ki = []
for e in json.load(sys.stdin):
    kimenet = kutatas.kimenet_ellenoriz(e['kimenet'])
    ki.append(kutatas.riport_szoveg(e['kerelem'], kimenet, e['kero_cim'], 1763460000))
json.dump(ki, sys.stdout)
`;

function riportok(esetek) {
  const f = spawnSync(PYTHON, ['-c', KOD, REPO], {
    cwd: REPO, input: JSON.stringify(esetek), encoding: 'utf8', timeout: 30000,
    env: { ...process.env, PYTHONPATH: REPO, PYTHONDONTWRITEBYTECODE: '1' },
  });
  if (f.status !== 0) throw new Error(`a riport-generálás nem futott le (rc=${f.status}): ${f.stderr || f.error}`);
  return JSON.parse(f.stdout);
}

// a fa összes csomópontján végigmegy
function bejar(csomo, f) {
  if (Array.isArray(csomo)) { csomo.forEach((c) => bejar(c, f)); return; }
  if (!csomo || typeof csomo !== 'object') return;
  f(csomo);
  for (const k of ['sor', 'blokkok', 'elemek', 'gyerekek', 'fej', 'sorok']) if (csomo[k]) bejar(csomo[k], f);
}
const osszes = (blokkok, tipus) => { const ki = []; bejar(blokkok, (c) => { if (c.t === tipus) ki.push(c); }); return ki; };
const lapos = (csomok) => { let s = ''; bejar(csomok, (c) => { if (c.t === 'sz') s += c.s; }); return s; };
const cimSzoveg = (b) => lapos(b.sor);

// Ellenséges sorok: mindegyiket, ahogy van (egy sorba vonva), szövegként kell viszontlátni.
const ROVID = ['# Hamis cím', '- lista elem', '+ plusz', '* csillag', '1. szám', '2) szám', '> idézet', '```kód', '~~~kód', '---', '***', '___',
  '| a | b |', '[x](javascript:alert(1))', '](javascript:alert(1))', '![kép](https://rossz.example/k.png)', '[[wiki]]', '<script>alert(1)</script>',
  '`kód` és \\ visszaper', 'A\\', '[ ] pipa', '[x] pipa', '# Zárt cím #'];
const MEGALLAPITAS = ['\n# Hamis cím', 'sor\n\n## másik cím\n- lista', '](javascript:alert(1))', '[kattints](https://rossz.example/) ide', '1. első'];
const FORRAS = { cim: 'cím ] jel [ és ( zárójel )', url: 'https://a.example/x)y(z?q=[1]&r=`"<>' };
const KERELEM = { id: 'q-abcdefghij', tabla: 'fo', tema: 'első sor\n# Hamis téma\n\n> beágyazott\n- lista\n```\nkód\n```\n---\n[x](javascript:alert(1))' };
const ESET = {
  kerelem: KERELEM, kero_cim: '# Cím [x](http://e.vil) <b>',
  kimenet: { rovid: ROVID, osszegzes: '# Hamis összegzés\n---\n- lista', megallapitasok: MEGALLAPITAS, forrasok: [FORRAS] },
};

test('az ellenséges kutató-szöveg nem hoz létre új címsort, kódblokkot, táblát, vonalat', () => {
  const [riport] = riportok([ESET]);
  const fa = mdElemez(riport).blokkok;
  const cimek = fa.filter((b) => b.t === 'cim').map((b) => [b.szint, cimSzoveg(b)]);
  assert.deepEqual(cimek.map((c) => c[0]), [1, 2, 2, 2, 2, 2]);
  assert.deepEqual(cimek.slice(1).map((c) => c[1]), ['Röviden', 'Összegzés', 'Megállapítások', 'Források', 'A kérés témája']);
  assert.equal(osszes(fa, 'cim').length, 6, 'a mélyben (lista / idézet) sincs több címsor');
  for (const tipus of ['kod', 'tabla', 'vonal', 'fejlec', 'kep']) assert.equal(osszes(fa, tipus).length, 0, tipus);
  assert.equal(osszes(fa, 'lista').filter((l) => l.rendezett).length, 0, 'nincs számozott lista');
  for (const l of osszes(fa, 'lista')) for (const e of l.elemek) assert.equal(e.pipa, null, 'a „[ ]” nem lett pipa');
  assert.equal(osszes(fa, 'idezet').length, 1, 'egyetlen idézet: a téma');
  for (const i of osszes(fa, 'idezet')) for (const b of i.blokkok) assert.equal(b.t, 'bek', 'az idézeten belül csak bekezdés');
});

test('a Röviden / Megállapítások elemei pontosan az eredeti (egy sorba vont) szöveget adják vissza', () => {
  const [riport] = riportok([ESET]);
  const fa = mdElemez(riport).blokkok;
  const listak = fa.filter((b) => b.t === 'lista');
  assert.equal(listak.length, 3, 'Röviden · Megállapítások · Források');
  const szovegek = (l) => l.elemek.map((e) => lapos(e.sor));
  assert.deepEqual(szovegek(listak[0]), ROVID);
  assert.deepEqual(szovegek(listak[1]), MEGALLAPITAS.map((m) => m.split(/\s+/).filter(Boolean).join(' ')));
  for (const l of listak.slice(0, 2)) for (const e of l.elemek) assert.deepEqual(e.gyerekek, [], 'az elemnek nincs beágyazott blokkja');
});

test('link csak a Források listában van, egyetlen, pontosan a forrás URL-jére; hamis link és javascript: nincs', () => {
  const [riport] = riportok([ESET]);
  const fa = mdElemez(riport).blokkok;
  const forrasLista = fa.filter((b) => b.t === 'lista')[2];
  assert.equal(forrasLista.elemek.length, 1);
  const linkek = osszes(forrasLista.elemek[0].sor, 'link');
  assert.equal(linkek.length, 1);
  assert.equal(lapos(linkek[0].sor), FORRAS.cim, 'a link szövege az eredeti cím (a [ ] ( ) jelekkel együtt)');
  assert.equal(linkek[0].url, 'https://a.example/x%29y%28z?q=%5B1%5D&r=%60%22%3C%3E', 'a törő jelek százalék-kódoltak');
  assert.equal(new URL(linkek[0].url).hostname, 'a.example');
  // a többi helyen legfeljebb csupasz URL-ből lett link (a szövege maga az URL) — „[szöveg](cél)” hamisítvány nincs
  const mashol = [];
  bejar(fa, (c) => { if (c.t === 'link') mashol.push(c); });
  for (const l of mashol) {
    if (l === linkek[0]) continue;
    assert.equal(lapos(l.sor), l.url, `hamis link: ${JSON.stringify(l)}`);
    assert.ok(!/javascript:/i.test(l.url));
  }
  assert.ok(riport.includes('javascript:alert(1)'), 'a javascript: csak szövegként van meg');
  assert.ok(!mashol.some((l) => /javascript:/i.test(l.url)));
});

test('a téma idézetként jön, a sorai külön bekezdések, semmi nem nyit új blokkot', () => {
  const [riport] = riportok([ESET]);
  const fa = mdElemez(riport).blokkok;
  const idezet = fa.find((b) => b.t === 'idezet');
  assert.deepEqual(idezet.blokkok.map((b) => lapos(b.sor)),
    ['első sor # Hamis téma', '> beágyazott - lista ``` kód ``` --- [x](javascript:alert(1))']);
});

test('a kérő címe a főcímben szövegként marad (hamis link és HTML nélkül)', () => {
  const [riport] = riportok([ESET]);
  const cim = mdElemez(riport).blokkok.find((b) => b.t === 'cim' && b.szint === 1);
  assert.equal(lapos(cim.sor).startsWith('Kutatás: # Cím [x]('), true);
  assert.ok(lapos(cim.sor).includes('<b>'));
  for (const l of osszes(cim.sor, 'link')) assert.equal(lapos(l.sor), l.url, 'csak csupasz URL lehet link');
});

// a megjelenítő a BOM-ot (U+FEFF) szóközként levágja — a „<BOM>---” sor vonalat nyitott volna.
// És a tesztrés: a téma táblasorai (a `|` escape nélkül a téma idézetében tábla jönne létre).
test('a BOM előtag nem kerüli meg a sor eleji védelmet, és a téma táblasorai sem nyitnak táblát', () => {
  const B = String.fromCharCode(0xFEFF);
  const eset = {
    kerelem: { ...KERELEM, tema: `| a | b |\n| --- | --- |\n| 1 | 2 |\n${B}---\n${B}# cím` },
    kero_cim: `${B}# Cím`,
    kimenet: { rovid: [`${B}---`, `${B}# cím`, `${B}- lista`, `${B}| a | b |`, `${B}> idézet`],
      osszegzes: `${B}___`, megallapitasok: [`${B}* * *`, `${B}1. első`, `${B}`.repeat(2) + '```kód'], forrasok: [FORRAS] },
  };
  const [riport] = riportok([eset]);
  assert.ok(!riport.includes(B), 'a riportban nem marad BOM');
  const fa = mdElemez(riport).blokkok;
  assert.deepEqual(fa.filter((b) => b.t === 'cim').map((b) => b.szint), [1, 2, 2, 2, 2, 2]);
  assert.equal(osszes(fa, 'cim').length, 6);
  for (const tipus of ['kod', 'tabla', 'vonal', 'fejlec', 'kep']) assert.equal(osszes(fa, tipus).length, 0, tipus);
  assert.equal(osszes(fa, 'lista').filter((l) => l.rendezett).length, 0, 'nincs számozott lista');
  const listak = fa.filter((b) => b.t === 'lista');
  assert.equal(listak.length, 3, 'Röviden · Megállapítások · Források');
  assert.deepEqual(listak[0].elemek.map((e) => lapos(e.sor)), ['---', '# cím', '- lista', '| a | b |', '> idézet']);
  assert.deepEqual(listak[1].elemek.map((e) => lapos(e.sor)), ['* * *', '1. első', '```kód']);
  for (const l of listak.slice(0, 2)) for (const e of l.elemek) assert.deepEqual(e.gyerekek, [], 'az elemnek nincs beágyazott blokkja');
  assert.equal(osszes(fa, 'idezet').length, 1, 'egyetlen idézet: a téma');
  for (const i of osszes(fa, 'idezet')) for (const b of i.blokkok) assert.equal(b.t, 'bek', 'az idézeten belül csak bekezdés');
  assert.equal(fa.filter((b) => b.t === 'bek' && lapos(b.sor) === '___').length, 1, 'az összegzés bekezdés maradt');
});

// 40 = a kimenet-ellenőrző külső korlátja (redstring.kutatas.ROVID_BE_DB): ennyi elemet még rendez, többet elutasít
test('negyven ellenséges elemmel (a legtöbb, amit az ellenőrző átenged) sem esik szét a szerkezet', () => {
  const sok = { ...ESET, kimenet: { ...ESET.kimenet, rovid: Array.from({ length: 40 }, (_, i) => `# ${i} ] [ ( ) \`\`\` ---`) } };
  const [riport] = riportok([sok]);
  const fa = mdElemez(riport).blokkok;
  assert.equal(fa.filter((b) => b.t === 'cim').length, 6);
  assert.equal(fa.filter((b) => b.t === 'lista')[0].elemek.length, 40);
});
