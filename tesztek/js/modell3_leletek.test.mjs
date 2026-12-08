// Strings 3 — a felület-fejezet javításainak próbái.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as M from '../../web/js/modell.js';

function szulo(szoveg) {
  const d = M.uresTabla();
  const a = M.ujKartya(d, 0, 0, { cim: 'Szülő', pontok: [{ szoveg: 'előtte', szint: 0 }, { szoveg, szint: 0 }, { szoveg: 'gyerek-sor', szint: 1 }] });
  return { d, a, p: a.pontok[1] };
}

test('a gyerek visszahúzása NEM csonkolja a kártyacímnél hosszabb alpontot', () => {
  const hosszu = 'x'.repeat(900);                       // a kártyacím határa 500 — a kihúzott gyerek címe csak az eleje
  const { d, a, p } = szulo(hosszu);
  const gy = M.kihuz(d, a.id, p.id, 0, 400);
  assert.equal(M.kartyaKeres(d, gy).cim.length, M.MAX_CIM, 'előfeltétel: a gyerek címe a határra vágva');
  assert.equal(M.gyerekVissza(d, gy), true);
  assert.equal(p.szoveg, hosszu, 'az alpont teljes szövege megmarad (a gyerek címét senki nem írta át)');
});

test('ha a gyerek címe és az alpont szövege eltér, visszahúzáskor EGYIK SEM vész el', () => {
  for (const eredeti of ['rövid alpont', 'y'.repeat(900)]) {
    const { d, a, p } = szulo(eredeti);                     // a gyerek címét írták át
    const gy = M.kihuz(d, a.id, p.id, 0, 400);
    M.kartyaKeres(d, gy).cim = 'Átírt cím';
    assert.equal(M.gyerekVissza(d, gy), true);
    assert.equal(p.szoveg, eredeti, 'az alpont szövege marad');
    const i = a.pontok.indexOf(p);
    assert.deepEqual([a.pontok[i + 1].szoveg, a.pontok[i + 1].szint], ['Átírt cím', p.szint + 1], 'az átírt cím külön sor az alpont alatt');
    assert.equal(a.pontok[i + 2].szoveg, 'gyerek-sor');
  }
  const { d, a, p } = szulo('Eredeti alpont');            // a SZÜLŐ alpontját írták át a kihúzás után
  const gy = M.kihuz(d, a.id, p.id, 0, 400);
  p.szoveg = 'Közben javított szülőpont';
  assert.equal(M.gyerekVissza(d, gy), true);
  assert.equal(p.szoveg, 'Közben javított szülőpont', 'a közben javított szöveg nem íródik felül');
  assert.equal(a.pontok[a.pontok.indexOf(p) + 1].szoveg, 'Eredeti alpont');
});

test('visszahúzás az egyik oldalon, a gyerek szerkesztése a másikon — az összefésült táblát a szerver elfogadja', async () => {
  const { szerverHiba } = await import('./szerver_ellenor.mjs');
  const alap = M.uresTabla();
  const a = M.ujKartya(alap, 0, 0, { cim: 'Szülő', pontok: [{ szoveg: 'kihúzott', szint: 0 }, { szoveg: 'alatta', szint: 1 }] });
  const gy = M.kihuz(alap, a.id, a.pontok[0].id, 0, 400);
  M.kartyaKeres(alap, gy).linkek = [{ id: 'l-0000000001', url: 'https://example.org/', tipus: 'web', cim: 'példa' }];
  const enyem = M.masol(alap);
  const ovek = M.masol(alap);
  assert.equal(M.gyerekVissza(enyem, gy), true);               // én visszahúztam (a link a szülőre került)
  M.kartyaKeres(ovek, gy).x = 250;                             // ők közben elmozdították / szerkesztették a gyereket
  for (const [e, o, nev] of [[enyem, ovek, 'én húztam vissza'], [ovek, enyem, 'ők húzták vissza']]) {
    const ki = M.osszefesul(alap, e, o);
    const linkek = ki.kartyak.flatMap((k) => (k.linkek || []).map((l) => l.id));
    assert.equal(linkek.length, 1, `${nev}: a link pontosan egyszer szerepel (${linkek})`);
    assert.equal(szerverHiba(ki), null, `${nev}: a szerver visszadobná`);
  }
});

test('szélső helyzetű kártyából készült új tábla nézete a határon belül marad', async () => {
  const { szerverHiba } = await import('./szerver_ellenor.mjs');
  const d = M.uresTabla();
  const k = M.ujKartya(d, M.MAX_KOORD, M.MAX_KOORD, { cim: 'A szélen' });
  const uj = M.kijeloltbolTabla(d, [k.id], 'Szél');
  assert.ok(Math.abs(uj.nezet.kx) <= M.MAX_KOORD && Math.abs(uj.nezet.ky) <= M.MAX_KOORD);
  assert.equal(szerverHiba(uj), null);
});

test('az alpont áthelyezése megmondja, hány madzag szűnt meg (a pont a hozzá kötött kártyára költözött)', () => {
  const d = M.uresTabla();
  const a = M.ujKartya(d, 0, 0, { cim: 'A', pontok: [{ szoveg: 'viszem', szint: 0 }] });
  const b = M.ujKartya(d, 400, 0, { cim: 'B', pontok: [{ szoveg: 'marad', szint: 0 }] });
  const c = M.ujKartya(d, 800, 0, { cim: 'C' });
  M.ujMadzag(d, { kartya: a.id, pont: a.pontok[0].id }, { kartya: b.id });   // ez megszűnik: a pont a B-re kerül
  M.ujMadzag(d, { kartya: a.id, pont: a.pontok[0].id }, { kartya: c.id });   // ez megmarad, és követi a pontot
  const elotte = d.madzagok.length;
  assert.equal(M.pontAtKartyara(d, a.id, a.pontok[0].id, b.id), true);
  assert.equal(elotte - d.madzagok.length, 1, 'pontosan egy madzag szűnt meg');
  assert.equal(d.madzagok[0].b.kartya, c.id);
  assert.equal(d.madzagok[0].a.kartya, b.id);
});
