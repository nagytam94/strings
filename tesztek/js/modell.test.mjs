// A tábla tiszta adatműveleteinek tesztjei. Futtatás: node --test tesztek/js/
import test from 'node:test';
import assert from 'node:assert/strict';
import * as M from '../../web/js/modell.js';

function minta() {
  const d = M.uresTabla();
  const a = M.ujKartya(d, 0, 0, { cim: 'Rádió-kampány', pontok: [
    { szoveg: 'őszi akció', szint: 0 },
    { szoveg: '30 mp-es szpot', szint: 0 },
    { szoveg: 'női hang', szint: 1 },
    { szoveg: 'stúdió', szint: 1 },
    { szoveg: 'bérlés', szint: 2 },
    { szoveg: 'költség', szint: 0 },
  ] });
  const b = M.ujKartya(d, 400, 0, { cim: 'Költségvetés', pontok: [{ szoveg: 'keret', szint: 0 }] });
  const t = M.ujTu(d, 200, 300, 'HATÁRIDŐ');
  return { d, a, b, t };
}

test('azonosító: előtag + 10 karakter, egyedi', () => {
  const idk = new Set(Array.from({ length: 500 }, () => M.ujId('k-')));
  assert.equal(idk.size, 500);
  for (const id of idk) assert.match(id, /^k-[a-z0-9]{10}$/);
});

test('szintek rendezése: az első 0, egyik sem ugrik egynél többet', () => {
  const k = { pontok: [{ szint: 2 }, { szint: 3 }, { szint: 1 }, { szint: 9 }, { szint: -4 }] };
  M.szintRendez(k);
  assert.deepEqual(k.pontok.map((p) => p.szint), [0, 1, 1, 2, 0]);
});

test('madzag: kártya–tű, pont–pont; azonos végpont és ismétlés elutasítva', () => {
  const { d, a, b, t } = minta();
  const m1 = M.ujMadzag(d, { kartya: a.id }, { tu: t.id });
  const m2 = M.ujMadzag(d, { kartya: a.id, pont: a.pontok[0].id }, { kartya: b.id, pont: b.pontok[0].id });
  assert.ok(m1 && m2);
  assert.equal(M.ujMadzag(d, { kartya: a.id }, { kartya: a.id }), null, 'azonos végpont');
  assert.equal(M.ujMadzag(d, { tu: t.id }, { kartya: a.id }), null, 'ugyanaz a pár fordítva');
  assert.equal(M.ujMadzag(d, { kartya: a.id }, { kartya: 'nincs' }), null, 'nem létező cél');
  assert.equal(M.ujMadzag(d, { kartya: a.id, pont: b.pontok[0].id }, { tu: t.id }), null, 'a pont nem ezé a kártyáé');
  assert.equal(d.madzagok.length, 2);
  // ugyanazon kártya két pontja közt lehet madzag
  assert.ok(M.ujMadzag(d, { kartya: a.id, pont: a.pontok[0].id }, { kartya: a.id, pont: a.pontok[5].id }));
});

test('végpont neve a szerverével egyező alakban', () => {
  const { d, a, t } = minta();
  assert.equal(M.vegpontNeve(d, { kartya: a.id }), '„Rádió-kampány”');
  assert.equal(M.vegpontNeve(d, { kartya: a.id, pont: a.pontok[0].id }), '„Rádió-kampány › őszi akció”');
  assert.equal(M.vegpontNeve(d, { tu: t.id }), 'tű „HATÁRIDŐ”');
});

test('behúzás a leszármazottakkal együtt; a korlátok tartanak', () => {
  const { d, a } = minta();
  const [p0, p1, p2, p3, p4] = a.pontok;
  assert.equal(M.behuz(d, a.id, p0.id, +1), false, 'az első pont nem húzható beljebb');
  assert.equal(M.behuz(d, a.id, p1.id, +1), true);
  assert.deepEqual(a.pontok.map((p) => p.szint), [0, 1, 2, 2, 3, 0]);
  assert.equal(M.behuz(d, a.id, p1.id, +1), false, 'a legmélyebb leszármazott túllépné a 3. szintet');
  assert.equal(M.behuz(d, a.id, p1.id, -1), true);
  assert.deepEqual(a.pontok.map((p) => p.szint), [0, 0, 1, 1, 2, 0]);
  assert.equal(M.behuz(d, a.id, p0.id, -1), false, '0. szintről nincs kijjebb');
  assert.equal(M.behuz(d, a.id, p4.id, +1), false, 'az előzőnél legfeljebb eggyel lehet beljebb');
  assert.equal(M.behuz(d, a.id, p3.id, +1), true);
  assert.deepEqual([p2.szint, p3.szint, p4.szint], [1, 2, 3]);
});

test('kihúzás: gyerek-kártya a leszármazottakkal, ág a szülő pontjából, a madzagok követik', () => {
  const { d, a, t } = minta();
  const szpot = a.pontok[1];
  const noi = a.pontok[2];
  const berles = a.pontok[4];
  M.ujMadzag(d, { kartya: a.id, pont: noi.id }, { tu: t.id });
  const gy = M.kihuz(d, a.id, szpot.id, 500, 200);
  assert.ok(gy);
  const gyerek = M.kartyaKeres(d, gy);
  assert.equal(gyerek.cim, '30 mp-es szpot');
  assert.deepEqual(gyerek.pontok.map((p) => [p.szoveg, p.szint]), [['női hang', 0], ['stúdió', 0], ['bérlés', 1]]);
  assert.equal(gyerek.pontok[2].id, berles.id, 'a pontok azonosítója megmarad');
  assert.deepEqual(a.pontok.map((p) => p.szoveg), ['őszi akció', '30 mp-es szpot', 'költség'], 'a pont a szülőn marad');
  const ag = d.madzagok.find((m) => m.fajta === 'ag');
  assert.deepEqual([ag.a, ag.b], [{ kartya: a.id, pont: szpot.id }, { kartya: gy }]);
  const madzag = d.madzagok.find((m) => m.fajta === 'madzag');
  assert.deepEqual(madzag.a, { kartya: gy, pont: noi.id }, 'az átköltözött pont madzagja az új kártyára mutat');
  assert.equal(M.gyerekKartya(d, a.id, szpot.id), gy);
  assert.deepEqual(M.szuloPont(d, gy), { kartya: a.id, pont: szpot.id });
  assert.equal(M.kihuz(d, a.id, szpot.id, 0, 0), null, 'kétszer nem húzható ki');
  assert.equal(M.tisztit(M.masol(d)).madzagok.length, d.madzagok.length, 'a kihúzás szabályos táblát hagy');
});

test('törlés: a kártyával a madzagjai is mennek; a pont törlése a pont madzagjait viszi', () => {
  const { d, a, b, t } = minta();
  M.ujMadzag(d, { kartya: a.id }, { tu: t.id });
  M.ujMadzag(d, { kartya: a.id, pont: a.pontok[0].id }, { kartya: b.id });
  M.ujMadzag(d, { kartya: b.id }, { tu: t.id });
  assert.equal(M.pontTorol(d, a.id, a.pontok[0].id), true);
  assert.equal(d.madzagok.length, 2);
  assert.equal(M.torol(d, [a.id]), true);
  assert.equal(d.kartyak.length, 1);
  assert.equal(d.madzagok.length, 1);
  assert.equal(M.torol(d, [t.id]), true);
  assert.equal(d.madzagok.length, 0);
  assert.equal(M.torol(d, []), false);
});

test('tisztítás: lógó madzag, dupla ág és kör kiesik', () => {
  const { d, a, b } = minta();
  const c = M.ujKartya(d, 0, 400, { cim: 'C', pontok: [{ szoveg: 'c1' }] });
  d.madzagok.push({ id: 'm-logo', a: { kartya: a.id }, b: { kartya: 'nincs' }, fajta: 'madzag' });
  d.madzagok.push({ id: 'm-ag1', a: { kartya: a.id, pont: a.pontok[0].id }, b: { kartya: b.id }, fajta: 'ag' });
  d.madzagok.push({ id: 'm-ag2', a: { kartya: c.id, pont: c.pontok[0].id }, b: { kartya: b.id }, fajta: 'ag' }); // b-nek már van szülője
  d.madzagok.push({ id: 'm-kor', a: { kartya: b.id, pont: b.pontok[0].id }, b: { kartya: a.id }, fajta: 'ag' }); // a ← b ← a
  M.tisztit(d);
  assert.deepEqual(d.madzagok.map((m) => m.id), ['m-ag1']);
});

test('jelölés ki/be és a jelöltek listája sorrendben', () => {
  const { d, a, b } = minta();
  assert.equal(M.jelolValt(d, a.id, a.pontok[2].id), true);
  assert.equal(M.jelolValt(d, b.id, null), true);
  assert.equal(M.jelolValt(d, a.id, null), true);
  assert.deepEqual(M.jeloltek(d), [
    { kartya: a.id, pont: null }, { kartya: a.id, pont: a.pontok[2].id }, { kartya: b.id, pont: null },
  ]);
  assert.equal(M.jelolValt(d, a.id, null), false);
  assert.equal(M.jeloltek(d).length, 2);
});

test('összefésülés: a másik fél új kártyája átjön, a helyi szerkesztés megmarad', () => {
  const { d: alap, a, b } = minta();
  const enyem = M.masol(alap);
  const ovek = M.masol(alap);
  M.kartyaKeres(enyem, a.id).cim = 'Rádió-kampány (átírtam)';
  const sajat = M.ujKartya(enyem, 10, 10, { cim: 'Saját új' });
  const ugynok = M.ujKartya(ovek, 20, 20, { cim: 'Ügynöktől' });
  M.kartyaKeres(ovek, b.id).cim = 'Költségvetés (ők írták át)';
  const ki = M.osszefesul(alap, enyem, ovek);
  const cimek = ki.kartyak.map((k) => k.cim);
  // a másik fél új eleme a saját előzője mögé kerül (a sorrend a rétegrend: a helyben létrehozott kártya marad felül)
  assert.deepEqual(cimek, ['Rádió-kampány (átírtam)', 'Költségvetés (ők írták át)', 'Ügynöktől', 'Saját új']);
  assert.ok(M.kartyaKeres(ki, sajat.id) && M.kartyaKeres(ki, ugynok.id));
});

test('összefésülés: ütközésnél a helyi marad; a törlések érvényesülnek; a lógó madzag kiesik', () => {
  const { d: alap, a, b, t } = minta();
  M.ujMadzag(alap, { kartya: b.id }, { tu: t.id });
  const enyem = M.masol(alap);
  const ovek = M.masol(alap);
  M.kartyaKeres(enyem, a.id).cim = 'enyém';
  M.kartyaKeres(ovek, a.id).cim = 'övék';
  M.torol(ovek, [b.id]); // ők törölték b-t (a madzagjával)
  M.ujMadzag(enyem, { kartya: a.id }, { kartya: b.id }); // én közben odakötöttem valamit
  const ki = M.osszefesul(alap, enyem, ovek);
  assert.equal(M.kartyaKeres(ki, a.id).cim, 'enyém');
  assert.equal(M.kartyaKeres(ki, b.id), null, 'a változatlanul hagyott, náluk törölt kártya törlődik');
  assert.equal(ki.madzagok.length, 0, 'a törölt kártyára kötött madzagok kiesnek');
  // amit ÉN töröltem, az akkor is törölve marad, ha ők módosították
  const enyem2 = M.masol(alap); M.torol(enyem2, [t.id]);
  const ovek2 = M.masol(alap); M.tuKeres(ovek2, t.id).cimke = 'MÁS';
  assert.equal(M.osszefesul(alap, enyem2, ovek2).tuk.length, 0);
  // amit ők töröltek, de én módosítottam, megmarad
  const enyem3 = M.masol(alap); M.tuKeres(enyem3, t.id).cimke = 'ÁTÍRT';
  const ovek3 = M.masol(alap); M.torol(ovek3, [t.id]);
  assert.equal(M.osszefesul(alap, enyem3, ovek3).tuk[0].cimke, 'ÁTÍRT');
});

test('összefésülés: ha helyben nem változott semmi, az eredmény az övék (a nézet kivételével)', () => {
  const { d: alap } = minta();
  const enyem = M.masol(alap); enyem.nezet = { kx: 5, ky: 6, nagyitas: 2 };
  const ovek = M.masol(alap); M.ujKartya(ovek, 1, 1, { cim: 'új' }); ovek.cim = 'Átnevezett tábla';
  const ki = M.osszefesul(alap, enyem, ovek);
  assert.ok(M.tartalomEgyezik(ki, ovek));
  assert.deepEqual(ki.nezet, { kx: 5, ky: 6, nagyitas: 2 });
});

test('a befoglaló téglalap a kártyákat és a tűket is tartalmazza; üres táblára null', () => {
  assert.equal(M.hatarok(M.uresTabla()), null);
  const { d } = minta();
  const h = M.hatarok(d, () => ({ sz: 260, m: 100 }));
  assert.equal(h.x0, 0); assert.equal(h.x1, 660); assert.equal(h.y1, 322); // a tű (a fő téma) címkéje 38 px magas
});

test('a szerver határain belül marad: megtelt kártyára nincs új pont, megtelt táblára nincs új elem', () => {
  const d = M.uresTabla();
  const k = M.ujKartya(d, 0, 0, { cim: 'sok', pontok: Array.from({ length: M.MAX_PONT + 50 }, (_, i) => ({ szoveg: `p${i}` })) });
  assert.equal(k.pontok.length, M.MAX_PONT, 'a beillesztett lista a határnál levágva');
  assert.equal(M.pontBeszur(d, k.id, null, { szoveg: 'még egy' }), null);
  assert.equal(k.pontok.length, M.MAX_PONT);
  M.pontTorol(d, k.id, k.pontok[0].id);
  assert.ok(M.pontBeszur(d, k.id, null, { szoveg: 'most már fér' }), 'a határ alatt megint megy');
  const tele = M.uresTabla();
  tele.kartyak = Array.from({ length: M.MAX_KARTYA }, (_, i) => ({ id: `k-${i}`, x: 0, y: 0, szel: 260, cim: '', jelolesek: [], pontok: [], linkek: [] }));
  assert.equal(M.ujKartya(tele, 0, 0), null);
  tele.tuk = Array.from({ length: M.MAX_TU }, (_, i) => ({ id: `t-${i}`, x: 0, y: 0, cimke: '' }));
  assert.equal(M.ujTu(tele, 0, 0), null);
});

test('a parancs kötötte madzag „új” jele lekerül, ha a felhasználó hozzányúl (jelleg, szín)', () => {
  const d = M.uresTabla();
  const a = M.ujKartya(d, 0, 0, { cim: 'A' });
  const b = M.ujKartya(d, 300, 0, { cim: 'B' });
  const m = M.ujMadzag(d, { kartya: a.id }, { kartya: b.id });
  Object.assign(m, { uj: true, forras: 'claude' });
  assert.equal(M.jellegBeallit(d, m.id, 'felteves'), true);
  assert.equal('uj' in m, false);
  assert.equal(m.forras, 'claude'); // a forrás marad, mint a kártyánál
  m.uj = true;
  M.madzagSzinBeallit(d, m.id, 'kek');
  assert.equal('uj' in m, false);
});
