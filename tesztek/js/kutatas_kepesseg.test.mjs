import test from 'node:test';
import assert from 'node:assert/strict';
import { kutatasAllapot, HIANY_SZOVEG } from '../../web/js/kutatas_kepesseg.js';

test('a `kutatas` képesség felsorolva: nem tiltott', () => {
  assert.deepEqual(kutatasAllapot(['szin', 'kutatas'], null), { tilt: false, ok: '' });
});

test('`kutatas_ok` szöveg és nincs képesség: tiltott, az ok megmarad', () => {
  assert.deepEqual(kutatasAllapot(['szin'], 'a Claude Code-ba nincs bejelentkezve'), { tilt: true, ok: 'a Claude Code-ba nincs bejelentkezve' });
});

test('régi szerver (se képesség, se ok) vagy hiányzó adat: a régi viselkedés, nem tiltott', () => {
  assert.equal(kutatasAllapot(['szin'], null).tilt, false);
  assert.equal(kutatasAllapot([], undefined).tilt, false);
  assert.equal(kutatasAllapot(undefined, undefined).tilt, false);
});

test('a súgó-szöveg a rögzített', () => {
  assert.match(HIANY_SZOVEG, /Claude Code kell: telepítsd, jelentkezz be \(`claude`\), majd indítsd újra a Stringset\./);
});

test('`kutatas_allapot: ellenorzes`: tiltott, „ellenőrzés…” jelzéssel, ok nélkül', () => {
  assert.deepEqual(kutatasAllapot(['szin'], null, 'ellenorzes'), { tilt: true, ok: '', ellenorzes: true });
});

test('`kutatas_allapot: van` / `nincs` a régi mezőkből dől el', () => {
  assert.equal(kutatasAllapot(['szin', 'kutatas'], null, 'van').tilt, false);
  assert.deepEqual(kutatasAllapot(['szin'], 'nincs belépve', 'nincs'), { tilt: true, ok: 'nincs belépve' });
});
