// A keresés és a fókusz tiszta részének tesztjei. Futtatás: node --test tesztek/js/
import test from 'node:test';
import assert from 'node:assert/strict';
import * as M from '../../web/js/modell.js';
import { keres, talalatok, lekerdezes, nezetKozepre, fokuszHalmaz } from '../../web/js/kereses.js';

function minta() {
  const d = M.uresTabla();
  const arviz = M.ujKartya(d, 0, 0, { cim: 'Árvíz-riasztás', pontok: [{ szoveg: 'Tisza szintje', szint: 0 }, { szoveg: 'őrjárat', szint: 1 }] });
  const koltseg = M.ujKartya(d, 400, 0, { cim: 'Költségvetés', pontok: [{ szoveg: 'keret: 2 millió', szint: 0 }] });
  const lent = M.ujKartya(d, 0, 500, { cim: 'Lent balra' });
  arviz.linkek.push({ id: 'l-aaaaaaaaaa', tipus: 'web', url: 'https://pelda.hu/a', cim: 'Vízügyi igazgatóság' });
  arviz.linkek.push({ id: 'l-bbbbbbbbbb', tipus: 'fajl', url: '/Users/valaki/Dokumentumok/Jelentés-ÖSSZEFOGLALÓ.pdf' });
  koltseg.linkek.push({ id: 'l-cccccccccc', tipus: 'mappa', url: '/Users/valaki/Árvízi mappa/' });
  const tu = M.ujTu(d, 200, 300, 'HATÁRIDŐ');
  const mad = M.ujMadzag(d, { kartya: arviz.id }, { kartya: koltseg.id });
  mad.cimke = 'átcsoportosítás';
  const mad2 = M.ujMadzag(d, { kartya: koltseg.id }, { tu: tu.id });
  d.keretek = [{ id: 'c-aaaaaaaaaa', x: -100, y: -100, sz: 800, m: 300, cim: 'Árvédelmi keret' }];
  return { d, arviz, koltseg, lent, tu, mad, mad2 };
}

test('ékezet- és kisbetű-független: „arviz” megtalálja az „Árvíz”-et', () => {
  const { d, arviz } = minta();
  const r = keres(d, 'arviz');
  assert.equal(r[0].fajta, 'kartya');
  assert.equal(r[0].id, arviz.id);
  assert.equal(keres(d, 'ÁRVÍZ').length, keres(d, 'arviz').length);
  assert.equal(keres(d, 'orjarat').length, 1);     // ő → o
  assert.equal(keres(d, 'HATARIDO').length, 1);    // Ő → o, nagybetű
  assert.equal(keres(d, 'koltsegvetes').length, 1);
});

test('minden mezőfajta: kártyacím, alpont, tű, madzag, link-cím, helyi fájl neve, mappa neve, keret', () => {
  const { d } = minta();
  const fajtak = (kif) => keres(d, kif).map((r) => r.fajta);
  assert.deepEqual(fajtak('riasztas'), ['kartya']);
  assert.deepEqual(fajtak('tisza'), ['pont']);
  assert.deepEqual(fajtak('hatarido'), ['tu']);
  assert.deepEqual(fajtak('atcsoport'), ['madzag']);
  assert.deepEqual(fajtak('vizugyi'), ['link']);
  assert.deepEqual(fajtak('osszefoglalo'), ['link']);      // a helyi fájl útjának utolsó tagja
  assert.deepEqual(fajtak('dokumentumok'), []);            // az út közbülső tagjára nincs találat
  assert.deepEqual(fajtak('arvizi mappa'), ['link']);      // a mappa neve (a záró „/” nélkül)
  assert.deepEqual(fajtak('arvedelmi'), ['keret']);
});

test('a találat alakja: fajta, id, kartya / pont / link, szöveg', () => {
  const { d, arviz } = minta();
  const [pont] = keres(d, 'tisza');
  assert.deepEqual({ f: pont.fajta, k: pont.kartya, p: pont.pont, sz: pont.szoveg }, { f: 'pont', k: arviz.id, p: arviz.pontok[0].id, sz: 'Tisza szintje' });
  assert.equal(pont.id, arviz.pontok[0].id);
  const [lnk] = keres(d, 'osszefoglalo');
  assert.deepEqual({ f: lnk.fajta, k: lnk.kartya, l: lnk.link, sz: lnk.szoveg }, { f: 'link', k: arviz.id, l: 'l-bbbbbbbbbb', sz: 'Jelentés-ÖSSZEFOGLALÓ.pdf' });
  assert.equal(keres(d, 'millio')[0].szoveg, 'keret: 2 millió');
});

test('olvasási sorrend: fentről le, balról jobbra; egy kártya elemei együtt', () => {
  const { d, arviz, koltseg, lent } = minta();
  // „e”: majdnem mindenre illik
  const r = keres(d, 'e');
  const ys = r.map((x) => x.y);
  assert.deepEqual(ys, [...ys].sort((a, b) => a - b), 'a y szerint rendezett');
  const arvizElemek = r.filter((x) => x.kartya === arviz.id).map((x) => x.id);
  const elso = r.findIndex((x) => x.kartya === arviz.id);
  assert.deepEqual(r.slice(elso, elso + arvizElemek.length).map((x) => x.id), arvizElemek, 'egy kártya elemei egymás után');
  assert.deepEqual(r.filter((x) => x.fajta === 'kartya').map((x) => x.id), [arviz.id, koltseg.id, lent.id].filter((id) => r.some((x) => x.id === id)));
  // azonos y-nál az x dönt
  const i1 = r.findIndex((x) => x.id === arviz.id);
  const i2 = r.findIndex((x) => x.id === koltseg.id);
  assert.ok(i1 < i2);
  // a lent lévő kártya a tű (y 300) után jön
  const iTu = r.findIndex((x) => x.fajta === 'tu');
  const iLent = r.findIndex((x) => x.id === lent.id);
  assert.ok(iTu < iLent);
});

test('üres és csak szóközös kifejezés: nincs találat; hiányzó tábla sem dob', () => {
  const { d } = minta();
  assert.deepEqual(keres(d, ''), []);
  assert.deepEqual(keres(d, '   '), []);
  assert.deepEqual(keres(d, null), []);
  assert.deepEqual(keres(d, undefined), []);
  assert.deepEqual(keres(null, 'a'), []);
  assert.deepEqual(keres({ kartyak: [], tuk: [], madzagok: [] }, 'a'), []);
});

test('speciális karakterek szó szerint keresendők (nincs reguláris kifejezés)', () => {
  const d = M.uresTabla();
  M.ujKartya(d, 0, 0, { cim: 'a.b (c) [d] * + ? $ ^ \\ | {1}', pontok: [{ szoveg: '50% <b>félkövér</b> & "idézet"', szint: 0 }, { szoveg: 'emoji 🙂 és 👍🏽 jel', szint: 0 }] });
  M.ujKartya(d, 300, 0, { cim: 'axb' });
  for (const kif of ['(c)', '[d]', '* +', '? $', '^ \\', '| {1}', '<b>', '&', '"idézet"', '🙂', '👍🏽']) {
    assert.equal(keres(d, kif).length, 1, `„${kif}” pontosan egy helyen`);
  }
  assert.equal(keres(d, 'a.b').length, 1, 'a pont nem „bármely karakter” (az „axb” nem találat)');
  assert.equal(keres(d, '.*').length, 0);
  assert.equal(keres(d, '(').length, 1);
  assert.equal(keres(d, '\\').length, 1);
});

test('a kifejezés szélén a szóköz nem számít, belül igen', () => {
  const { d } = minta();
  assert.equal(keres(d, '  tisza  ').length, 1);
  assert.equal(keres(d, 'tisza szintje').length, 1);
  assert.equal(keres(d, 'tiszaszintje').length, 0);
});

test('a keresés nem módosítja a táblát', () => {
  const { d } = minta();
  const elotte = JSON.stringify(d);
  keres(d, 'a'); keres(d, 'árvíz'); keres(d, '(');
  assert.equal(JSON.stringify(d), elotte);
});

test('talalatok: az EREDETI szöveg határai (a kiemeléshez), ékezettel és többszörös előfordulással', () => {
  assert.deepEqual(talalatok('Árvíz', 'rviz'), [[1, 5]]);
  assert.deepEqual(talalatok('Árvíz és árvíz', 'ARVIZ'), [[0, 5], [9, 14]]);
  assert.deepEqual(talalatok('aaaa', 'aa'), [[0, 2], [2, 4]]);       // nem fedő
  assert.deepEqual(talalatok('őrült űr', 'or'), [[0, 2]]);
  assert.deepEqual(talalatok('Szőlő', 'szolo'), [[0, 5]]);
  assert.deepEqual(talalatok('x', ''), []);
  assert.deepEqual(talalatok('', 'x'), []);
  // az emoji két UTF-16 egység: a határ utána jön
  assert.deepEqual(talalatok('🙂 ok', 'ok'), [[3, 5]]);
  assert.deepEqual(talalatok('🙂 ok', '🙂'), [[0, 2]]);
  // a felbontott (NFD) ékezet is egy betűnek számít
  assert.deepEqual(talalatok('Árviz', 'arviz').length, 1);
});

test('lekerdezes: a normalizált alak', () => {
  assert.equal(lekerdezes('  ŐrŰlt Ő '), 'orult o');
  assert.equal(lekerdezes(''), '');
  assert.equal(lekerdezes(42), '42');
});

test('nezetKozepre: a találat a nézetablak közepére kerül, a nagyítás marad', () => {
  const nezet = { z: 1.5, tx: 10, ty: 20 };
  const hatar = { x0: 1000, y0: 2000, x1: 1100, y1: 2030 };
  const uj = nezetKozepre(nezet, hatar, 1000, 700);
  assert.equal(uj.z, 1.5);
  assert.equal(uj.tx + 1050 * uj.z, 500);
  assert.equal(uj.ty + 2015 * uj.z, 350);
});

test('nezetKozepre: ami nem fér ki, annál kisebbre áll a nagyítás (de nem nagyobbra)', () => {
  const nagy = { x0: 0, y0: 0, x1: 4000, y1: 3000 };
  const uj = nezetKozepre({ z: 1, tx: 0, ty: 0 }, nagy, 1000, 700);
  assert.ok(uj.z < 1 && uj.z >= 0.2);
  assert.ok(4000 * uj.z <= 1000 && 3000 * uj.z <= 700);
  assert.ok(Math.abs(uj.tx + 2000 * uj.z - 500) < 1e-9);
  const kicsi = nezetKozepre({ z: 0.4, tx: 0, ty: 0 }, { x0: 0, y0: 0, x1: 50, y1: 20 }, 1000, 700);
  assert.equal(kicsi.z, 0.4, 'kicsinyített nézetből nem nagyít be');
});

test('fokuszHalmaz: az elem + a közvetlen szomszédok + a köztük futó madzagok', () => {
  const d = M.uresTabla();
  const a = M.ujKartya(d, 0, 0, { cim: 'A', pontok: [{ szoveg: 'p', szint: 0 }] });
  const b = M.ujKartya(d, 300, 0, { cim: 'B' });
  const c = M.ujKartya(d, 600, 0, { cim: 'C' });
  const e = M.ujKartya(d, 900, 0, { cim: 'E' });
  const t = M.ujTu(d, 0, 300, 'tű');
  const mab = M.ujMadzag(d, { kartya: a.id }, { kartya: b.id });
  const mbc = M.ujMadzag(d, { kartya: b.id }, { kartya: c.id });
  const mat = M.ujMadzag(d, { kartya: a.id, pont: a.pontok[0].id }, { tu: t.id });
  const mce = M.ujMadzag(d, { kartya: c.id }, { kartya: e.id });
  const mat2 = M.ujMadzag(d, { tu: t.id }, { kartya: b.id });
  const ha = fokuszHalmaz(d, a.id);
  assert.deepEqual([...ha.elemek].sort(), [a.id, b.id, t.id].sort());
  // A–B, A–pont–tű, és a szomszédok közti tű–B is „köztük futó”; B–C és C–E nem
  assert.deepEqual([...ha.madzagok].sort(), [mab.id, mat.id, mat2.id].sort());
  assert.ok(!ha.madzagok.has(mbc.id) && !ha.madzagok.has(mce.id));
  const he = fokuszHalmaz(d, e.id);
  assert.deepEqual([...he.elemek].sort(), [c.id, e.id].sort());
  const ht = fokuszHalmaz(d, t.id);
  assert.deepEqual([...ht.elemek].sort(), [a.id, b.id, t.id].sort());
  // magányos elem: csak ő maga
  const f = M.ujKartya(d, 0, 900, { cim: 'F' });
  assert.deepEqual([...fokuszHalmaz(d, f.id).elemek], [f.id]);
  assert.equal(fokuszHalmaz(d, f.id).madzagok.size, 0);
});

test('fokuszHalmaz: az ág is összeköt', () => {
  const d = M.uresTabla();
  const a = M.ujKartya(d, 0, 0, { cim: 'szülő', pontok: [{ szoveg: 'ág-pont', szint: 0 }] });
  const g = M.ujKartya(d, 300, 0, { cim: 'gyerek' });
  d.madzagok.push({ id: 'm-agagagagag', a: { kartya: a.id, pont: a.pontok[0].id }, b: { kartya: g.id }, cimke: '', fajta: 'ag' });
  const h = fokuszHalmaz(d, g.id);
  assert.deepEqual([...h.elemek].sort(), [a.id, g.id].sort());
  assert.ok(h.madzagok.has('m-agagagagag'));
});
