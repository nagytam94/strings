// A tű és a madzag színe (modell): a tényleges szín sorrendje, a mező törlése, a zárt készlet, a tisztítás.
// Futtatás: node --test tesztek/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import * as M from '../../web/js/modell.js';

function minta() {
  const d = M.uresTabla();
  const a = M.ujKartya(d, 0, 0, { cim: 'Egy' });
  const b = M.ujKartya(d, 400, 0, { cim: 'Kettő' });
  const t1 = M.ujTu(d, 200, 300, 'TÉMA-A');
  const t2 = M.ujTu(d, 600, 300, 'TÉMA-B');
  return { d, a, b, t1, t2 };
}

test('a készlet: pontosan 8 kulcs, mindegyiknek magyar neve van', () => {
  assert.deepEqual(M.SZINEK, ['piros', 'narancs', 'sarga', 'zold', 'turkiz', 'kek', 'lila', 'szurke']);
  for (const k of M.SZINEK) assert.ok(M.SZIN_NEVEK[k]);
  assert.equal(M.SZIN_NEVEK.sarga, 'sárga');
  assert.equal(M.szinErvenyes('kek'), true);
  for (const rossz of ['', 'Kék', 'blue', null, undefined, 3, {}, '<b>']) assert.equal(M.szinErvenyes(rossz), false);
});

test('a tű színe: a hiánya piros; a piros választása törli a mezőt; ismeretlen érték nem ír', () => {
  const { d, t1 } = minta();
  assert.equal(M.tuSzin(t1), 'piros');
  assert.equal(M.tuSzinBeallit(d, t1.id, 'kek'), true);
  assert.equal(t1.szin, 'kek');
  assert.equal(M.tuSzinBeallit(d, t1.id, 'kek'), false, 'ugyanarra nem változás');
  assert.equal(M.tuSzinBeallit(d, t1.id, 'piros'), true);
  assert.equal('szin' in t1, false, 'a tűn nem tárolódik a piros');
  assert.equal(M.tuSzinBeallit(d, t1.id, 'piros'), false);
  assert.equal(M.tuSzinBeallit(d, t1.id, 'rózsaszín'), false);
  assert.equal(M.tuSzinBeallit(d, t1.id, null), false);
  assert.equal('szin' in t1, false);
  assert.equal(M.tuSzin({ szin: 'akármi' }), 'piros');
});

test('a madzag tényleges színe: saját › a tű a vége › a tű b vége › alap (piros)', () => {
  const { d, a, t1, t2 } = minta();
  M.tuSzinBeallit(d, t1.id, 'zold');
  M.tuSzinBeallit(d, t2.id, 'lila');
  const kartyaKartya = M.ujMadzag(d, { kartya: a.id }, { kartya: d.kartyak[1].id });
  assert.deepEqual(M.madzagSzin(d, kartyaKartya), { szin: 'piros', forras: 'alap' }, 'tű nélkül: a mai piros');
  const mA = M.ujMadzag(d, { tu: t1.id }, { kartya: a.id });
  assert.deepEqual(M.madzagSzin(d, mA), { szin: 'zold', forras: 'tu' }, 'a tű színe');
  const mB = M.ujMadzag(d, { kartya: a.id }, { tu: t2.id });
  assert.deepEqual(M.madzagSzin(d, mB), { szin: 'lila', forras: 'tu' }, 'az a vég kártya: a b vég tűje');
  const mAB = M.ujMadzag(d, { tu: t2.id }, { tu: t1.id });
  assert.deepEqual(M.madzagSzin(d, mAB), { szin: 'lila', forras: 'tu' }, 'két tű: az a vég nyer');
  assert.equal(M.madzagSzinBeallit(d, mAB.id, 'narancs'), true);
  assert.deepEqual(M.madzagSzin(d, mAB), { szin: 'narancs', forras: 'sajat' }, 'a kimondott szín felülír');
  assert.equal(M.madzagSzinBeallit(d, mA.id, 'piros'), true);
  assert.equal(mA.szin, 'piros', 'a madzagon a piros TÁROLT érték');
  assert.deepEqual(M.madzagSzin(d, mA), { szin: 'piros', forras: 'sajat' }, 'a kimondott piros felülírja a tű zöldjét');
  assert.equal(M.madzagSzinBeallit(d, mA.id, null), true);
  assert.equal('szin' in mA, false, 'az automatikus: a mező törlése');
  assert.equal(M.madzagSzinBeallit(d, mA.id, null), false);
  assert.deepEqual(M.madzagSzin(d, mA), { szin: 'zold', forras: 'tu' });
  assert.equal(M.madzagSzinBeallit(d, mA.id, 'nincs-ilyen'), false);
});

test('a tű színének váltása a tűre kötött madzagon is látszik; a szín és a jelleg független', () => {
  const { d, a, t1 } = minta();
  const m = M.ujMadzag(d, { tu: t1.id }, { kartya: a.id });
  M.jellegBeallit(d, m.id, 'felteves');
  assert.equal(M.madzagSzin(d, m).forras, 'alap');
  M.tuSzinBeallit(d, t1.id, 'kek');
  assert.deepEqual(M.madzagSzin(d, m), { szin: 'kek', forras: 'tu' });
  assert.equal(M.madzagJelleg(m), 'felteves');
  M.madzagSzinBeallit(d, m.id, 'sarga');
  assert.equal(M.madzagJelleg(m), 'felteves');
});

test('az ágnak nincs színe', () => {
  const { d, b } = minta();
  const a = M.ujKartya(d, 0, 100, { cim: 'Szülő', pontok: [{ szoveg: 'alpont', szint: 0 }] });
  const ag = { id: 'm-ag00000001', a: { kartya: a.id, pont: a.pontok[0].id }, b: { kartya: b.id }, cimke: '', fajta: 'ag' };
  d.madzagok.push(ag);
  assert.equal(M.madzagSzin(d, ag), null);
  assert.equal(M.madzagSzinBeallit(d, ag.id, 'kek'), false);
  ag.szin = 'kek';
  M.tisztit(d);
  assert.equal(M.madzagKeres(d, ag.id) && 'szin' in M.madzagKeres(d, ag.id), false, 'a tisztítás leveszi az ágról');
});

test('tisztit: az ismeretlen / a tűn tárolt piros / az ágon lévő szín kiesik, a többi marad', () => {
  const { d, a, b, t1, t2 } = minta();
  t1.szin = 'piros';
  t2.szin = 'lila';
  const t3 = M.ujTu(d, 0, 400, 'C'); t3.szin = '<img>';
  const m = M.ujMadzag(d, { kartya: a.id }, { kartya: b.id }); m.szin = 'piros';
  const m2 = M.ujMadzag(d, { tu: t2.id }, { kartya: a.id }); m2.szin = 'mocsok';
  M.tisztit(d);
  assert.equal('szin' in t1, false);
  assert.equal(t2.szin, 'lila');
  assert.equal('szin' in t3, false);
  assert.equal(m.szin, 'piros', 'a madzagon a piros marad');
  assert.equal('szin' in m2, false);
});

test('régi tábla (szín nélkül) változatlan: a másolat és a tisztítás nem tesz bele szin mezőt', () => {
  const { d } = minta();
  M.ujMadzag(d, { tu: d.tuk[0].id }, { kartya: d.kartyak[0].id });
  const elotte = JSON.stringify(d);
  M.tisztit(d);
  assert.equal(JSON.stringify(d), elotte);
  assert.ok(!elotte.includes('"szin"'));
});
