import test from 'node:test';
import assert from 'node:assert/strict';
import { befejezes } from '../../web/js/kutatas_atmenet.js';

test('élőnek látott kérés befejezése értesít (kész / hiba)', () => {
  assert.equal(befejezes('fut', false, 'kesz'), 'kesz');
  assert.equal(befejezes('var', false, 'hiba'), 'hiba');
});

test('a saját, élőnek sosem látott kérés befejezése is értesít (azonnali hiba)', () => {
  assert.equal(befejezes(undefined, true, 'hiba'), 'hiba');
  assert.equal(befejezes(undefined, true, 'kesz'), 'kesz');
});

test('a betöltéskor már lezárt idegen kérésről nem szól', () => {
  assert.equal(befejezes(undefined, false, 'hiba'), null);
  assert.equal(befejezes(undefined, false, 'kesz'), null);
});

test('élő kérésről vagy már lezártnak látott kérésről nem szól (nincs dupla értesítés)', () => {
  assert.equal(befejezes(undefined, true, 'var'), null);
  assert.equal(befejezes('fut', true, 'fut'), null);
  assert.equal(befejezes('hiba', true, 'hiba'), null);
  assert.equal(befejezes('kesz', true, 'kesz'), null);
});
