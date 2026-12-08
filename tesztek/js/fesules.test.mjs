// A javítások gátjai: mezőnkénti összefésülés, mindig szabályos eredmény (a szerver
// valódi ellenőrzőjével mérve), a visszavonás nem töröl külső változást, a szöveghatárok nem törnek karaktert.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as M from '../../web/js/modell.js';
import { A, valtoztat, visszavon, ujra, veremAtvezet } from '../../web/js/allapot.js';
import { szerverHiba, szerverHibak } from './szerver_ellenor.mjs';

function minta() {
  const d = M.uresTabla();
  const a = M.ujKartya(d, 0, 0, { cim: 'Rádió-kampány', pontok: [
    { szoveg: 'őszi akció', szint: 0 },
    { szoveg: '30 mp-es szpot', szint: 0 },
    { szoveg: 'női hang', szint: 1 },
    { szoveg: 'stúdió', szint: 1 },
    { szoveg: 'költség', szint: 0 },
  ] });
  const b = M.ujKartya(d, 400, 0, { cim: 'Költségvetés', pontok: [{ szoveg: 'keret', szint: 0 }] });
  const t = M.ujTu(d, 200, 300, 'HATÁRIDŐ');
  return { d, a, b, t };
}

test('az ellenőrző tényleg a szerveré, és tényleg jelez (pozitív kontroll)', () => {
  const { d } = minta();
  assert.equal(szerverHiba(d), null);
  const rossz = M.masol(d);
  rossz.kartyak[1].pontok.push(M.masol(rossz.kartyak[0].pontok[0]));
  assert.match(szerverHiba(rossz), /ismétlődő azonosító/);
});

test('összefésülés mezőnként: én mozgatok, ők közben átírnak egy alpontot — mindkettő megmarad', () => {
  const { d: alap, a } = minta();
  const enyem = M.masol(alap);
  const ovek = M.masol(alap);
  Object.assign(M.kartyaKeres(enyem, a.id), { x: 123, y: 45 });
  M.kartyaKeres(ovek, a.id).pontok[0].szoveg = 'őszi akció (ők írták át)';
  M.kartyaKeres(ovek, a.id).cim = 'Rádió (ők)';
  const k = M.kartyaKeres(M.osszefesul(alap, enyem, ovek), a.id);
  assert.deepEqual([k.x, k.y], [123, 45], 'a helyi mozgatás megmarad');
  assert.equal(k.pontok[0].szoveg, 'őszi akció (ők írták át)', 'a külső szöveg nem vész el');
  assert.equal(k.cim, 'Rádió (ők)');
});

test('összefésülés alpontonként: más-más pontot írtunk át; az ő új pontjuk a helyére kerül; azonos mezőn a helyi marad', () => {
  const { d: alap, a } = minta();
  const enyem = M.masol(alap);
  const ovek = M.masol(alap);
  const ke = M.kartyaKeres(enyem, a.id);
  const ko = M.kartyaKeres(ovek, a.id);
  ke.pontok[4].szoveg = 'költség (én)';
  ke.pontok[1].szoveg = 'szpot (én)';
  ko.pontok[1].szoveg = 'szpot (ők)';
  ko.pontok[1].jelolesek = ['kutatas'];
  const uj = M.pontBeszur(ovek, a.id, a.pontok[0].id, { szoveg: 'ők szúrták be' });
  M.pontTorol(ovek, a.id, a.pontok[3].id); // „stúdió” — én nem nyúltam hozzá
  const ki = M.osszefesul(alap, enyem, ovek);
  const k = M.kartyaKeres(ki, a.id);
  assert.deepEqual(k.pontok.map((p) => p.szoveg), ['őszi akció', 'ők szúrták be', 'szpot (én)', 'női hang', 'költség (én)']);
  assert.deepEqual(k.pontok[2].jelolesek, ['kutatas'], 'ugyanazon a ponton a másik mező (jelölés) az övék');
  assert.ok(k.pontok.some((p) => p.id === uj.id));
  assert.equal(szerverHiba(ki), null);
});

test('összefésülés: kihúzás az egyik oldalon, mozgatás / átírás a másikon — nincs ismétlődő pont, a szöveg megmarad', () => {
  const { d: alap, a, t } = minta();
  const szpot = a.pontok[1];
  const noi = a.pontok[2];
  // (1) én csak mozgatom a szülőt, ők kihúzzák a pontot a leszármazottaival
  const enyem = M.masol(alap);
  M.kartyaKeres(enyem, a.id).x = 77;
  const ovek = M.masol(alap);
  const gy = M.kihuz(ovek, a.id, szpot.id, 500, 200);
  const ki1 = M.osszefesul(alap, enyem, ovek);
  // (2) én átírom az egyik leszármazottat ÉS madzagot kötök rá, ők közben kihúzzák
  const enyem2 = M.masol(alap);
  M.pontKeres(enyem2, a.id, noi.id).szoveg = 'női hang (én írtam át)';
  M.ujMadzag(enyem2, { kartya: a.id, pont: noi.id }, { tu: t.id });
  const ki2 = M.osszefesul(alap, enyem2, ovek);
  // (3) fordítva: én húzom ki, ők írják át a leszármazottat a szülőn
  const ovek3 = M.masol(alap);
  M.pontKeres(ovek3, a.id, noi.id).szoveg = 'női hang (ők írták át)';
  const enyem3 = M.masol(alap);
  const gy3 = M.kihuz(enyem3, a.id, szpot.id, 500, 200);
  const ki3 = M.osszefesul(alap, enyem3, ovek3);
  assert.deepEqual(szerverHibak([ki1, ki2, ki3]), [null, null, null]);
  assert.equal(M.kartyaKeres(ki1, a.id).x, 77);
  assert.deepEqual(M.kartyaKeres(ki1, gy).pontok.map((p) => p.szoveg), ['női hang', 'stúdió']);
  assert.deepEqual(M.kartyaKeres(ki1, a.id).pontok.map((p) => p.szoveg), ['őszi akció', '30 mp-es szpot', 'költség']);
  assert.equal(M.pontKeres(ki2, gy, noi.id).szoveg, 'női hang (én írtam át)', 'az átköltözött ponton a helyi szöveg megmarad');
  assert.equal(M.pontKeres(ki2, a.id, noi.id), null, 'a pont csak egy kártyán van');
  const madzag = ki2.madzagok.find((m) => m.fajta === 'madzag');
  assert.deepEqual(madzag && madzag.a, { kartya: gy, pont: noi.id }, 'a madzag követi az átköltözött pontot');
  assert.equal(M.pontKeres(ki3, gy3, noi.id).szoveg, 'női hang (ők írták át)');
});

test('összefésülés: a tábla a határon belül marad, és a kimaradt elemről jelzés megy', () => {
  const kartya = (id) => ({ id, x: 0, y: 0, szel: 260, cim: '', jelolesek: [], pontok: [], linkek: [] });
  const alap = M.uresTabla();
  alap.kartyak = Array.from({ length: M.MAX_KARTYA - 1 }, (_, i) => kartya(`k-alap${i}`));
  const enyem = M.masol(alap); enyem.kartyak.push(kartya('k-enyem'));
  const ovek = M.masol(alap); ovek.kartyak.push(kartya('k-ovek'));
  let jelzett = 0;
  const ki = M.osszefesul(alap, enyem, ovek, (n) => { jelzett += n; });
  assert.equal(ki.kartyak.length, M.MAX_KARTYA);
  assert.equal(jelzett, 1);
  assert.ok(M.kartyaKeres(ki, 'k-ovek'), 'a másik fél kártyáját nem a mi összefésülésünk törli');
  assert.equal(szerverHiba(ki), null);
  // linkek kártyánként
  const l = (i, ki2) => ({ id: `l-${ki2}${i}`, url: `https://example.com/${ki2}${i}`, tipus: 'web' });
  const a2 = M.uresTabla(); a2.kartyak = [kartya('k-egy')];
  a2.kartyak[0].linkek = Array.from({ length: 48 }, (_, i) => l(i, 'a'));
  const e2 = M.masol(a2); e2.kartyak[0].linkek.push(l(1, 'e'), l(2, 'e'));
  const o2 = M.masol(a2); o2.kartyak[0].linkek.push(l(1, 'o'), l(2, 'o'));
  const ki2 = M.osszefesul(a2, e2, o2);
  assert.equal(ki2.kartyak[0].linkek.length, M.MAX_LINK);
  assert.equal(szerverHiba(ki2), null);
});

test('visszavonás: a külső változás (ügynök új kártyája) a visszavonás és az újra után is megmarad', () => {
  const { d: kezdo } = minta();
  A.doc = M.masol(kezdo);
  A.vissza.length = 0; A.ujra.length = 0; A.szerkElotte = null;
  const b = A.doc.kartyak[1];
  valtoztat((d) => { M.kartyaKeres(d, b.id).cim = 'Költségvetés (elgépeltem)'; });
  valtoztat((d) => { M.ujTu(d, 5, 5, 'SAJÁT TŰ'); });
  // a mentés megtörtént (alap = a mostani), aztán az ügynök feltett egy kártyát → a felület összefésül
  const alap = M.masol(A.doc);
  const ovek = M.masol(alap);
  const ugynok = M.ujKartya(ovek, 900, 900, { cim: 'Ügynök kutatása' });
  A.doc = M.osszefesul(alap, A.doc, ovek);
  veremAtvezet((kep) => M.osszefesul(alap, kep, ovek));
  assert.equal(visszavon(), true);
  assert.ok(M.kartyaKeres(A.doc, ugynok.id), 'egy visszavonás után megvan a külső kártya');
  assert.equal(A.doc.tuk.length, 1, 'a saját lépés visszavonódott');
  assert.equal(visszavon(), true);
  assert.ok(M.kartyaKeres(A.doc, ugynok.id), 'két visszavonás után is megvan');
  assert.equal(M.kartyaKeres(A.doc, b.id).cim, 'Költségvetés');
  assert.equal(ujra(), true);
  assert.equal(ujra(), true);
  assert.ok(M.kartyaKeres(A.doc, ugynok.id), 'az újra után is megvan');
  assert.equal(A.doc.tuk.length, 2);
  assert.equal(szerverHiba(A.doc), null);
});

test('szöveghatár: a vágás nem tör ketté karaktert, és a túl hosszú alpontból kihúzott kártya is menthető', () => {
  const emoji = String.fromCodePoint(0x1f600);
  const hosszu = 'a'.repeat(499) + emoji;
  const v = M.vag(hosszu, 500);
  assert.equal(v, 'a'.repeat(499), 'a félbevágott pár helyett a teljes karakter marad ki');
  assert.equal(M.vag(`x${emoji}`, 500), `x${emoji}`, 'ami belefér, változatlan');
  const d = M.uresTabla();
  const k = M.ujKartya(d, 0, 0, { cim: hosszu + 'további szöveg', pontok: [{ szoveg: 'b'.repeat(3999) + emoji + 'vége' }, { szoveg: 'c'.repeat(700) }] });
  const gy = M.kihuz(d, k.id, k.pontok[1].id, 300, 300);
  assert.ok(gy);
  assert.equal(M.kartyaKeres(d, gy).cim.length, 500);
  assert.equal(k.pontok[1].szoveg.length, 700, 'a teljes szöveg a szülő pontján megmarad');
  assert.equal(szerverHiba(d), null);
});

test('a kihúzás, a törlés és az összefésülés után a szerver ellenőrzője elfogadja a táblát', () => {
  const { d, a, b, t } = minta();
  M.ujMadzag(d, { kartya: a.id, pont: a.pontok[2].id }, { tu: t.id });
  const lepesek = [M.masol(d)];
  M.kihuz(d, a.id, a.pontok[1].id, 500, 200); lepesek.push(M.masol(d));
  M.jelolValt(d, a.id, a.pontok[0].id); lepesek.push(M.masol(d));
  M.pontTorol(d, a.id, a.pontok[0].id); lepesek.push(M.masol(d));
  M.torol(d, [b.id]); lepesek.push(M.masol(d));
  lepesek.push(M.osszefesul(lepesek[0], lepesek[1], lepesek[4]));
  lepesek.push(M.osszefesul(lepesek[1], lepesek[4], lepesek[0]));
  assert.deepEqual(szerverHibak(lepesek), lepesek.map(() => null));
});

test('alpont áthelyezése: a leszármazottaival megy, a célhely szintjét veszi fel; önmaga elé nem tehető', () => {
  const { d, a } = minta(); // őszi akció · 30 mp-es szpot › [női hang, stúdió] · költség
  const [oszi, szpot, noi, studio, koltseg] = a.pontok.map((p) => p.id);
  assert.equal(M.pontAthelyez(d, a.id, szpot, oszi), true);
  assert.deepEqual(a.pontok.map((p) => [p.szoveg, p.szint]), [['30 mp-es szpot', 0], ['női hang', 1], ['stúdió', 1], ['őszi akció', 0], ['költség', 0]]);
  assert.equal(M.pontAthelyez(d, a.id, szpot, noi), false, 'a saját leszármazottja elé nem tehető');
  assert.equal(M.pontAthelyez(d, a.id, szpot, szpot), false);
  assert.equal(M.pontAthelyez(d, a.id, oszi, null), true, 'a lista végére');
  assert.deepEqual(a.pontok.map((p) => p.szoveg), ['30 mp-es szpot', 'női hang', 'stúdió', 'költség', 'őszi akció']);
  assert.equal(M.pontAthelyez(d, a.id, koltseg, studio), true, 'beljebb húzott pont elé: annak a szintjét veszi fel');
  assert.deepEqual(a.pontok.map((p) => [p.szoveg, p.szint]), [['30 mp-es szpot', 0], ['női hang', 1], ['költség', 1], ['stúdió', 1], ['őszi akció', 0]]);
  assert.equal(M.pontAthelyez(d, a.id, 'p-nincs', null), false);
  assert.equal(new Set(a.pontok.map((p) => p.id)).size, 5, 'pont nem vész el és nem kettőződik');
  assert.equal(szerverHiba(d), null);
});

test('tű mérete: fő téma / jelző tárolódik, az alap („téma”) nem hagy mezőt', () => {
  const { d, t } = minta();
  assert.equal(M.tuMeret(t), 'tema');
  assert.equal(M.tuMeretBeallit(d, t.id, 'fo'), true);
  assert.equal(t.meret, 'fo');
  assert.equal(M.tuMeretBeallit(d, t.id, 'fo'), false, 'ugyanarra nem változás');
  assert.equal(M.tuMeretBeallit(d, t.id, 'jelzo'), true);
  assert.equal(M.tuMeretBeallit(d, t.id, 'tema'), true);
  assert.equal('meret' in t, false);
  assert.equal(M.tuMeret({ meret: 'akarmi' }), 'tema');
});
