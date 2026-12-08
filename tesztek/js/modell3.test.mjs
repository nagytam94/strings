// Strings 3 — a modell új műveletei: a madzag jellege, keretek, javaslat, alpont másik kártyára,
// gyerek-kártya visszahúzása, kijelölésből új tábla, és mindez az összefésülésben. Futtatás: node --test tesztek/js/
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
    { szoveg: 'költség', szint: 0 },
  ] });
  const b = M.ujKartya(d, 400, 0, { cim: 'Költségvetés', pontok: [{ szoveg: 'keret', szint: 0 }, { szoveg: 'tartalék', szint: 1 }] });
  const t = M.ujTu(d, 200, 300, 'HATÁRIDŐ');
  return { d, a, b, t };
}
const szovegek = (k) => k.pontok.map((p) => `${'·'.repeat(p.szint)}${p.szoveg}`);

test('a madzag jellege: beállítható, az alapnál a mező nem tárolódik, az ágnak nincs', () => {
  const { d, a, b } = minta();
  const m = M.ujMadzag(d, { kartya: a.id }, { kartya: b.id });
  assert.equal(M.madzagJelleg(m), 'kapcsolat');
  assert.equal(M.jellegBeallit(d, m.id, 'felteves'), true);
  assert.equal(m.jelleg, 'felteves');
  assert.equal(M.jellegBeallit(d, m.id, 'felteves'), false, 'ugyanarra nem változás');
  assert.equal(M.jellegBeallit(d, m.id, 'ellentmond'), true);
  assert.equal(M.jellegBeallit(d, m.id, 'kapcsolat'), true);
  assert.equal('jelleg' in m, false, 'az alap jelleg nem tárolódik');
  assert.equal(M.jellegBeallit(d, m.id, 'akarmi'), false, 'ismeretlen jelleg = az alap, nincs változás');
  const gy = M.kihuz(d, a.id, a.pontok[1].id, 0, 400);
  const ag = d.madzagok.find((x) => x.fajta === 'ag' && x.b.kartya === gy);
  assert.equal(M.jellegBeallit(d, ag.id, 'felteves'), false, 'az ágnak nincs jellege');
  ag.jelleg = 'felteves'; m.jelleg = 'hamis';
  M.tisztit(d);
  assert.equal('jelleg' in ag, false, 'a tisztítás leveszi az ágról');
  assert.equal('jelleg' in m, false, 'és az ismeretlen értéket is');
});

test('keret: létrehozás határok közt, a tagság a helyből következik, az első keret nyer', () => {
  const { d, a, b, t } = minta();
  assert.equal('keretek' in d, false, 'üres táblán nincs keretek mező');
  const c1 = M.ujKeret(d, -50, -50, 400, 500, 'Kampány');
  assert.match(c1.id, /^c-[a-z0-9]{10}$/);
  assert.equal(M.fajta(d, c1.id), 'keret');
  assert.deepEqual(M.keretTagok(d, c1.id), { kartyak: [a.id], tuk: [t.id] }, 'a (0,0) kártya felső közepe (130,0) és a tű (200,300) bent van');
  const c2 = M.ujKeret(d, 0, -20, 900, 200, 'Átfedő');
  assert.deepEqual(M.keretTagok(d, c2.id), { kartyak: [b.id], tuk: [] }, 'az „a” kártya az ELSŐ keretben marad');
  const kicsi = M.ujKeret(d, 0, 0, 5, 5);
  assert.deepEqual([kicsi.sz, kicsi.m], [M.MIN_KERET_SZ, M.MIN_KERET_M]);
  assert.equal(M.keretAtmeretez(d, kicsi.id, 99999, 300), true);
  assert.deepEqual([kicsi.sz, kicsi.m], [M.MAX_KERET_MERET, 300]);
  assert.equal(M.torol(d, [c1.id]), true);
  assert.equal(M.keretKeres(d, c1.id), null);
  assert.equal(d.kartyak.length, 2, 'a keret törlése a tagokat nem törli');
  for (let i = d.keretek.length; i < M.MAX_KERET; i += 1) assert.ok(M.ujKeret(d, 0, 0, 200, 200));
  assert.equal(M.ujKeret(d, 0, 0, 200, 200), null, 'megtelt');
});

test('javaslat elfogadása: a javaslat és az ÚJ jelző lekerül, a forrás marad', () => {
  const { d, a } = minta();
  Object.assign(a, { javaslat: true, uj: true, forras: 'kutatás' });
  assert.equal(M.javaslatElfogad(d, a.id), true);
  assert.deepEqual([a.javaslat, a.uj, a.forras], [undefined, undefined, 'kutatás']);
  assert.equal(M.javaslatElfogad(d, a.id), false);
});

test('alpont másik kártyára: a leszármazottaival, a madzagjaival és az ágával együtt', () => {
  const { d, a, b, t } = minta();
  const [, szpot, noi, studio] = a.pontok;
  const gy = M.kihuz(d, a.id, studio.id, 0, 500);          // „stúdió” ága
  M.ujMadzag(d, { kartya: a.id, pont: noi.id }, { tu: t.id }); // „női hang” a tűhöz kötve
  M.ujMadzag(d, { kartya: a.id, pont: szpot.id }, { kartya: b.id }); // „szpot” a CÉL kártyához kötve → saját kártya lenne
  assert.equal(M.pontAtKartyara(d, a.id, szpot.id, b.id, b.pontok[1].id), true);
  assert.deepEqual(szovegek(a), ['őszi akció', 'költség']);
  assert.deepEqual(szovegek(b), ['keret', '·30 mp-es szpot', '··női hang', '··stúdió', '·tartalék']);
  const tuhoz = d.madzagok.find((m) => m.b.tu === t.id);
  assert.deepEqual(tuhoz.a, { kartya: b.id, pont: noi.id }, 'a madzag követi a pontot');
  assert.equal(M.gyerekKartya(d, b.id, studio.id), gy, 'az ág is átköltözött');
  assert.equal(d.madzagok.some((m) => !m.a.tu && !m.b.tu && m.a.kartya === m.b.kartya && !(m.a.pont && m.b.pont)), false,
    'a kártya és a saját alpontja közti madzag megszűnt');
});

test('alpont másik kártyára: a végére, a saját gyerekére nem, megtelt kártyára nem', () => {
  const { d, a, b } = minta();
  const szpot = a.pontok[1];
  assert.equal(M.pontAtKartyara(d, a.id, a.pontok[0].id, b.id), true);
  assert.deepEqual(szovegek(b), ['keret', '·tartalék', 'őszi akció'], 'eleId nélkül a végére, legfelső szinten');
  const gy = M.kihuz(d, a.id, szpot.id, 0, 500);
  const unoka = M.kihuz(d, gy, M.kartyaKeres(d, gy).pontok[0].id, 0, 800);
  const elotte = JSON.stringify(d);
  assert.equal(M.pontAtKartyara(d, a.id, szpot.id, gy), false, 'a saját gyerek-kártyájára nem');
  assert.equal(M.pontAtKartyara(d, a.id, szpot.id, unoka), false, 'az unokájára sem (kör lenne)');
  assert.equal(M.pontAtKartyara(d, a.id, 'p-nincsilyen', b.id), false);
  assert.equal(JSON.stringify(d), elotte, 'elutasításnál semmi nem változik');
  const tele = M.ujKartya(d, 900, 0, { cim: 'Tele', pontok: Array.from({ length: M.MAX_PONT }, (_, i) => ({ szoveg: `p${i}`, szint: 0 })) });
  assert.equal(M.pontAtKartyara(d, a.id, szpot.id, tele.id), false, 'megtelt kártyára nem');
});

test('gyerek-kártya vissza a szülőbe: a kihúzás fordítottja', () => {
  const { d, a, b, t } = minta();
  const szpot = a.pontok[1];
  const eredeti = szovegek(a);
  const gyId = M.kihuz(d, a.id, szpot.id, 0, 500);
  const gy = M.kartyaKeres(d, gyId);
  gy.cim = 'Szpot (30 mp)';
  gy.jelolesek = ['kutatas'];
  gy.linkek = [{ id: 'l-0000000001', url: 'https://example.org/', tipus: 'web', cim: 'példa' }];
  M.pontBeszur(d, gyId, null, { szoveg: 'új sor a gyereken' });
  M.ujMadzag(d, { kartya: gyId }, { tu: t.id });                       // a gyerek KÁRTYÁRA kötve
  M.ujMadzag(d, { kartya: gyId, pont: gy.pontok[0].id }, { kartya: b.id }); // a gyerek PONTJÁRA kötve
  assert.equal(M.gyerekVissza(d, gyId), true);
  assert.equal(M.kartyaKeres(d, gyId), null);
  // a gyerek címét átírtuk: az alpont szövege marad, az átírt cím külön sorként jön vissza (egyik sem vész el)
  assert.deepEqual(szovegek(a), ['őszi akció', '30 mp-es szpot', '·Szpot (30 mp)', '·női hang', '·stúdió', '·új sor a gyereken', 'költség']);
  assert.deepEqual(eredeti.slice(2, 4), ['·női hang', '·stúdió']);
  assert.deepEqual(szpot.jelolesek, ['kutatas']);
  assert.equal(a.linkek.length, 1);
  assert.equal(d.madzagok.some((m) => m.fajta === 'ag'), false, 'az ág megszűnt');
  assert.deepEqual(d.madzagok.find((m) => m.b.tu === t.id).a, { kartya: a.id, pont: szpot.id }, 'a gyerekre kötött madzag az alpontra kötődik');
  assert.equal(d.madzagok.find((m) => m.b.kartya === b.id).a.kartya, a.id, 'a gyerek pontjára kötött madzag a szülő kártyára mutat');
  assert.equal(M.gyerekVissza(d, b.id), false, 'akinek nincs szülője, nem húzható vissza');
});

test('kijelölésből új tábla: másolat a kiválasztottak közti madzagokkal; az eredeti nem változik', () => {
  const { d, a, b, t } = minta();
  const c = M.ujKartya(d, 900, 0, { cim: 'Kimarad' });
  const keret = M.ujKeret(d, -20, -20, 800, 400, 'Csoport');
  M.ujMadzag(d, { kartya: a.id }, { kartya: b.id });
  M.ujMadzag(d, { kartya: a.id }, { tu: t.id });
  M.ujMadzag(d, { kartya: b.id }, { kartya: c.id });
  const elotte = JSON.stringify(d);
  const uj = M.kijeloltbolTabla(d, [a.id, b.id, keret.id], 'Kampány-terv');
  assert.equal(JSON.stringify(d), elotte);
  assert.equal(uj.cim, 'Kampány-terv');
  assert.deepEqual(uj.kartyak.map((k) => k.cim), ['Rádió-kampány', 'Költségvetés']);
  assert.equal(uj.tuk.length, 0);
  assert.equal(uj.madzagok.length, 1, 'csak a két kiválasztott kártya közti madzag');
  assert.deepEqual(uj.keretek.map((k) => k.cim), ['Csoport']);
  assert.equal(uj.formatum, M.FORMATUM);
  assert.ok(Number.isFinite(uj.nezet.kx) && Number.isFinite(uj.nezet.ky));
  uj.kartyak[0].cim = 'módosítva';
  assert.equal(a.cim, 'Rádió-kampány', 'mély másolat');
});

test('összefésülés: a keretek mezőnként fésülnek; régi táblán nem jelenik meg a mező; a jelleg megmarad', () => {
  const { d: alap, a, b } = minta();
  const m = M.ujMadzag(alap, { kartya: a.id }, { kartya: b.id });
  const regi = M.osszefesul(alap, M.masol(alap), M.masol(alap));
  assert.equal('keretek' in regi, false, 'keret nélküli táblán nincs keretek mező');

  const alap2 = M.masol(alap);
  const c = M.ujKeret(alap2, 0, 0, 300, 300, 'Közös');
  const enyem = M.masol(alap2);
  const ovek = M.masol(alap2);
  M.keretKeres(enyem, c.id).x = 50;                         // én elmozdítottam
  M.keretKeres(ovek, c.id).cim = 'Átnevezve';               // ők átnevezték
  const ovekUj = M.ujKeret(ovek, 500, 500, 200, 200, 'Övék');
  M.jellegBeallit(ovek, m.id, 'ellentmond');                // ők jelleget adtak a madzagnak
  const ki = M.osszefesul(alap2, enyem, ovek);
  const k = M.keretKeres(ki, c.id);
  assert.deepEqual([k.x, k.cim], [50, 'Átnevezve']);
  assert.ok(M.keretKeres(ki, ovekUj.id));
  assert.equal(M.madzagJelleg(M.madzagKeres(ki, m.id)), 'ellentmond');

  const torolt = M.masol(alap2);
  M.torol(torolt, [c.id]);
  assert.equal(M.osszefesul(alap2, torolt, M.masol(alap2)).keretek.length, 0, 'a helyben törölt keret törölve marad');
});

test('a tábla befoglaló téglalapja a kereteket is tartalmazza', () => {
  const d = M.uresTabla();
  M.ujKartya(d, 0, 0, { cim: 'x' });
  M.ujKeret(d, -500, -400, 300, 200, 'távoli');
  const h = M.hatarok(d);
  assert.ok(h.x0 <= -500 && h.y0 <= -400);
});
