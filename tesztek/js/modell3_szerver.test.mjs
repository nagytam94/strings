// Strings 3 — amit a felület modellje előállít, azt a SZERVER valódi ellenőrzője is elfogadja
// (különben a mentés 400-zal megakadna). Futtatás: node --test tesztek/js/
import test from 'node:test';
import assert from 'node:assert/strict';
import * as M from '../../web/js/modell.js';
import { szerverHibak } from './szerver_ellenor.mjs';

function minta() {
  const d = M.uresTabla();
  const a = M.ujKartya(d, 0, 0, { cim: 'Rádió-kampány', pontok: [
    { szoveg: 'őszi akció', szint: 0 }, { szoveg: '30 mp-es szpot', szint: 0 }, { szoveg: 'női hang', szint: 1 }, { szoveg: 'költség', szint: 0 },
  ] });
  const b = M.ujKartya(d, 400, 0, { cim: 'Költségvetés', pontok: [{ szoveg: 'keret', szint: 0 }] });
  const t = M.ujTu(d, 200, 300, 'HATÁRIDŐ');
  return { d, a, b, t };
}

test('a szerver elfogadja: jelleg, keretek, javaslat, Pinterest-tábla link, áthelyezések és az összefésült tábla', () => {
  const tablak = {};

  const j = minta();
  const m = M.ujMadzag(j.d, { kartya: j.a.id }, { kartya: j.b.id });
  M.jellegBeallit(j.d, m.id, 'felteves');
  const m2 = M.ujMadzag(j.d, { kartya: j.a.id }, { tu: j.t.id });
  M.jellegBeallit(j.d, m2.id, 'ellentmond');
  tablak['a madzag jellege'] = j.d;

  const k = minta();
  M.ujKeret(k.d, -40, -40, 500, 400, 'Kampány');
  M.ujKeret(k.d, 0, 0, 1, 1);                       // a legkisebb méretre igazítva
  M.keretAtmeretez(k.d, k.d.keretek[1].id, 999999, 999999); // a legnagyobbra igazítva
  tablak.keretek = k.d;

  const jv = minta();
  Object.assign(jv.a, { javaslat: true, uj: true, forras: 'kutatás' });
  jv.a.linkek.push({ id: M.ujId('l-'), url: 'https://www.pinterest.com/pinterest/official-news/', tipus: 'pinterest-tabla',
    azon: 'pinterest/official-news', cim: 'Official News', kep: 'https://i.pinimg.com/564x/aa/bb/cc/x.jpg' });
  tablak['javaslat + Pinterest-tábla'] = jv.d;
  const elf = M.masol(jv.d);
  M.javaslatElfogad(elf, jv.a.id);
  tablak['elfogadott javaslat'] = elf;

  const at = minta();
  M.kihuz(at.d, at.a.id, at.a.pontok[1].id, 0, 500);
  M.ujMadzag(at.d, { kartya: at.a.id, pont: at.a.pontok[0].id }, { kartya: at.b.id });
  M.pontAtKartyara(at.d, at.a.id, at.a.pontok[1].id, at.b.id, at.b.pontok[0].id);
  M.pontAtKartyara(at.d, at.a.id, at.a.pontok[0].id, at.b.id);
  tablak['alpont másik kártyára'] = at.d;

  const gv = minta();
  const gy = M.kihuz(gv.d, gv.a.id, gv.a.pontok[1].id, 0, 500);
  M.ujMadzag(gv.d, { kartya: gy }, { tu: gv.t.id });
  M.gyerekVissza(gv.d, gy);
  tablak['gyerek vissza'] = gv.d;

  const kt = minta();
  const keret = M.ujKeret(kt.d, -40, -40, 900, 400, 'Csoport');
  M.jellegBeallit(kt.d, M.ujMadzag(kt.d, { kartya: kt.a.id }, { kartya: kt.b.id }).id, 'felteves');
  tablak['kijelölésből új tábla'] = M.kijeloltbolTabla(kt.d, [kt.a.id, kt.b.id, keret.id], 'Kampány-terv');

  const alap = M.masol(kt.d);
  const enyem = M.masol(alap);
  const ovek = M.masol(alap);
  M.ujKeret(enyem, 500, 500, 300, 300, 'Enyém');
  M.keretKeres(ovek, keret.id).cim = 'Átnevezve';
  M.torol(ovek, [kt.b.id]);
  tablak['összefésült tábla'] = M.osszefesul(alap, enyem, ovek);

  const nevek = Object.keys(tablak);
  const hibak = szerverHibak(nevek.map((n) => tablak[n]));
  nevek.forEach((n, i) => assert.equal(hibak[i], null, `${n}: a szerver visszadobná — ${hibak[i]}`));
});

test('a szerver ellenőrzője tényleg szűr (pozitív kontroll): ág jelleggel, rossz keret, rossz Pinterest-azonosító', () => {
  const ag = minta();
  const gy = M.kihuz(ag.d, ag.a.id, ag.a.pontok[1].id, 0, 500);
  ag.d.madzagok.find((x) => x.fajta === 'ag' && x.b.kartya === gy).jelleg = 'felteves';
  const keret = minta();
  keret.d.keretek = [{ id: 'c-0000000001', x: 0, y: 0, sz: 5, m: 5, cim: '' }];
  const pin = minta();
  pin.a.linkek.push({ id: M.ujId('l-'), url: 'https://www.pinterest.com/a/b/', tipus: 'pinterest-tabla', azon: '../etc', cim: 'x' });
  const hibak = szerverHibak([ag.d, keret.d, pin.d]);
  for (const h of hibak) assert.equal(typeof h, 'string', 'a szervernek el kell utasítania');
});
