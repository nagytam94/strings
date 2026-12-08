import test from 'node:test';
import assert from 'node:assert/strict';
import * as G from '../../web/js/geometria.js';

const kozel = (a, b, t = 1e-6) => assert.ok(Math.abs(a - b) < t, `${a} ≈ ${b}`);

test('világ ↔ képernyő oda-vissza', () => {
  const n = { z: 1.5, tx: 40, ty: -20 };
  const v = G.vilagba(n, 340, 130);
  const k = G.kepernyore(n, v.x, v.y);
  kozel(k.x, 340); kozel(k.y, 130);
});

test('nagyítás: a kurzor alatti világpont a helyén marad, a határok tartanak', () => {
  const n = { z: 1, tx: 100, ty: 50 };
  const elotte = G.vilagba(n, 300, 200);
  const u = G.nagyit(n, 300, 200, 2);
  const utana = G.vilagba(u, 300, 200);
  kozel(elotte.x, utana.x); kozel(elotte.y, utana.y);
  assert.equal(G.nagyit(n, 0, 0, 99).z, G.MAX_Z);
  assert.equal(G.nagyit(n, 0, 0, 0.0001).z, G.MIN_Z);
});

test('illesztés: a téglalap közepe a nézet közepére kerül, és belefér', () => {
  const h = { x0: -500, y0: -100, x1: 1500, y1: 900 };
  const n = G.illeszt(h, 1000, 600, 50);
  const kozep = G.kepernyore(n, 500, 400);
  kozel(kozep.x, 500); kozel(kozep.y, 300);
  assert.ok(n.z <= 1);
  const bal = G.kepernyore(n, h.x0, h.y0);
  const jobb = G.kepernyore(n, h.x1, h.y1);
  assert.ok(bal.x >= 49.9 && jobb.x <= 950.1 && bal.y >= 49.9 && jobb.y <= 550.1);
  assert.deepEqual(G.illeszt(null, 800, 600), { z: 1, tx: 400, ty: 300 });
});

test('tárolt nézet (közép + nagyítás) ↔ transzform oda-vissza', () => {
  const t = { kx: 123.45, ky: -67.8, nagyitas: 1.25 };
  const n = G.nezetbol(t, 1200, 800);
  assert.deepEqual(G.nezette(n, 1200, 800), t);
  assert.equal(G.nezetbol({ nagyitas: 50 }, 100, 100).z, G.MAX_Z);
  assert.deepEqual(G.nezetbol(null, 100, 60), { z: 1, tx: 50, ty: 30 });
});

test('madzag: lefelé lóg, a végpontokon megy át, a belógás korlátos; az ág feszesebb', () => {
  const a = { x: 0, y: 0 }; const b = { x: 400, y: 0 };
  const u = G.madzagUt(a, b);
  assert.match(u.d, /^M0 0Q200 [\d.]+ 400 0$/);
  assert.ok(u.kozep.y > 0, 'a közepe a végpontok alatt van');
  kozel(u.kozep.x, 200);
  assert.ok(G.belogas(a, { x: 5000, y: 0 }) <= 84);
  assert.ok(G.belogas(a, b, 'ag') < G.belogas(a, b));
  assert.ok(G.belogas(a, a) >= 0);
});

test('kártya-szintű madzagvég: felül a tűfejnél; a kártya alja alatti másik véghez alul', () => {
  const r = { x: 100, y: 200, sz: 260, m: 80 };
  assert.deepEqual(G.kartyaHorgony(r), { x: 230, y: 200 });                       // nincs másik vég: felül
  assert.deepEqual(G.kartyaHorgony(r, { x: 0, y: 50 }), { x: 230, y: 200 });      // a másik vég feljebb: felül
  assert.deepEqual(G.kartyaHorgony(r, { x: 900, y: 240 }), { x: 230, y: 200 });   // mellette (a kártya magasságában): felül
  assert.deepEqual(G.kartyaHorgony(r, { x: 900, y: 280 }), { x: 230, y: 200 });   // pont az alja vonalában: még felül
  assert.deepEqual(G.kartyaHorgony(r, { x: 230, y: 281 }), { x: 230, y: 280 });   // az alja alatt: alul
});

test('téglalap két sarokból és metszés', () => {
  const r = G.teglalap({ x: 10, y: 50 }, { x: -10, y: 20 });
  assert.deepEqual(r, { x: -10, y: 20, sz: 20, m: 30 });
  assert.equal(G.metszi(r, { x: 0, y: 0, sz: 5, m: 25 }), true);
  assert.equal(G.metszi(r, { x: 11, y: 0, sz: 5, m: 25 }), false);
});

test('görgő-kitevő: felfelé közelít, lefelé távolít, a lassú kattanás érezhető, a gyors pörgetés korlátos', () => {
  assert.equal(G.gorgoKitevo(0), 0);
  assert.ok(G.gorgoKitevo(-4) > 0 && G.gorgoKitevo(4) < 0);
  kozel(G.gorgoKitevo(-4), -G.gorgoKitevo(4));
  assert.ok(2 ** G.gorgoKitevo(-4) > 1.05, 'a leglassabb egér-kattanás (4 képpont) legalább 5%');
  assert.ok(G.gorgoKitevo(-10) > G.gorgoKitevo(-4), 'a nagyobb mozdulat nagyobb lépés');
  assert.equal(G.gorgoKitevo(-5000), G.GORGO_MAX);
  assert.equal(G.gorgoKitevo(5000), -G.GORGO_MAX);
  kozel(G.gorgoKitevo(-3, 1), G.gorgoKitevo(-24, 0)); // sor-egységben érkező görgő
});

test('nézet-közelítés: a horgony minden lépésben a helyén marad, a mozgás egyirányú és megérkezik', () => {
  const kezd = { z: 1, tx: 100, ty: 50 };
  const px = 640; const py = 360;
  const cel = G.nagyit(kezd, px, py, 2.2);
  const h0 = G.vilagba(kezd, px, py);
  let akt = kezd; let lepes = 0; let kesz = false;
  while (!kesz && lepes < 200) {
    const r = G.nezetKozelit(akt, cel, 16.7, 70);
    assert.ok(r.nezet.z >= akt.z, 'nincs visszalépés');
    const h = G.vilagba(r.nezet, px, py);
    kozel(h.x, h0.x, 1e-6); kozel(h.y, h0.y, 1e-6);
    akt = r.nezet; kesz = r.kesz; lepes += 1;
  }
  assert.ok(kesz, 'megérkezik');
  assert.equal(akt, cel, 'a végén pontosan a cél');
  assert.ok(lepes >= 8 && lepes <= 36, `gyors, de nem ugrás: ${lepes} képkocka`);
  // egy képkocka sosem viszi el az út nagyját, akkor sem, ha a böngésző megakadt (a hívó 50 ms-ra korlátozza a dt-t)
  const elso = G.nezetKozelit(kezd, cel, 50, 70).nezet;
  assert.ok((elso.z - kezd.z) / (cel.z - kezd.z) < 0.52);
  // a cél közelében egyetlen lépés lezár
  assert.equal(G.nezetKozelit({ z: 2.1999, tx: cel.tx + 0.1, ty: cel.ty }, cel, 16, 70).kesz, true);
});
