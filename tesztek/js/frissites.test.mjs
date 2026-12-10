// A frissítés-jelzés és a Névjegy „Frissítés” sorának logikája (web/js/frissites.js) + a beallitasok.js / CSS statikus őrei.
// Futtatás: node --test tesztek/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { VERZIO_MINTA, FRISSITES_ELMARAD_SZOVEG, frissitesNezet, eredmenyNezet, pottyKell, fogaskerekFelirat, idoSzoveg } from '../../web/js/frissites.js';

const REPO = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const olvas = (...ut) => readFileSync(join(REPO, ...ut), 'utf8');

const alap = { elerheto: true, verzio: '0.4.3.8', legfrissebb: '0.4.3.8', uj: false, utolso_kereses: '2026-12-10T10:00:00Z', auto: true,
  hely_irhato: true, parancs: "curl --proto '=https' -fsSL https://x/bootstrap.sh | bash", jegyzet_url: 'https://github.com/x/y/releases/latest',
  utolso_eredmeny: null, hiba: null };

test('belső build (elerheto: false) / nincs adat / régi szerver: a sor és a pötty rejtve', () => {
  assert.equal(frissitesNezet({ ...alap, elerheto: false, uj: true, legfrissebb: '9.9.9.9' }, true), null);
  assert.equal(frissitesNezet(null, true), null);
  assert.equal(frissitesNezet(undefined, true), null);
  assert.equal(frissitesNezet({ hiba: 'nincs ilyen cím' }, true), null);
  assert.equal(pottyKell({ ...alap, elerheto: false, uj: true }), false);
  assert.equal(pottyKell(null), false);
});

test('naprakész: nincs pötty, nincs frissítő gomb, van keresés és kapcsoló-állapot', () => {
  const n = frissitesNezet(alap, true);
  assert.deepEqual(n.allapot, { fajta: 'van', szoveg: 'Naprakész' });
  assert.equal(n.uj, false);
  assert.equal(n.frissitGomb, false);
  assert.equal(n.parancsKell, false);
  assert.equal(n.auto, true);
  assert.equal(n.verzio, '0.4.3.8');
  assert.equal(pottyKell(alap), false);
});

test('új verzió + híd + írható hely: „Frissítés és újraindítás” gomb, kiadási jegyzet link, pötty', () => {
  const adat = { ...alap, legfrissebb: '0.4.4.0', uj: true };
  const n = frissitesNezet(adat, true);
  assert.equal(n.uj, true);
  assert.equal(n.allapot.szoveg, 'Új verzió: 0.4.4.0');
  assert.equal(n.frissitGomb, true);
  assert.equal(n.parancsKell, false);
  assert.equal(n.jegyzetUrl, 'https://github.com/x/y/releases/latest');
  assert.equal(pottyKell(adat), true);
});

test('új verzió, de nem írható hely: csak az egysoros parancs (másolás-gombbal)', () => {
  const n = frissitesNezet({ ...alap, legfrissebb: '0.4.4.0', uj: true, hely_irhato: false }, true);
  assert.equal(n.frissitGomb, false);
  assert.equal(n.parancsKell, true);
  assert.equal(n.parancsOka, 'nem-irhato');
  assert.match(n.parancs, /^curl --proto/);
});

test('új verzió, de nincs híd (sima böngésző): parancs, „lépj ki a Stringsből”', () => {
  const n = frissitesNezet({ ...alap, legfrissebb: '0.4.4.0', uj: true }, false);
  assert.equal(n.frissitGomb, false);
  assert.equal(n.parancsKell, true);
  assert.equal(n.parancsOka, 'nincs-hid');
});

test('hiba: ha még nem volt sikeres keresés, „nem sikerült”; ha volt, az utolsó ismert állapot marad, a hiba külön', () => {
  const a = frissitesNezet({ ...alap, legfrissebb: null, hiba: 'a kiadás-szerver nem érhető el' }, true);
  assert.deepEqual(a.allapot, { fajta: 'nincs', szoveg: 'Nem sikerült megnézni' });
  assert.equal(a.hiba, 'a kiadás-szerver nem érhető el');
  const b = frissitesNezet({ ...alap, legfrissebb: '0.4.4.0', uj: true, hiba: 'időkorlát' }, true);
  assert.equal(b.uj, true);
  assert.equal(b.hiba, 'időkorlát');
  const c = frissitesNezet({ ...alap, legfrissebb: null, hiba: null, utolso_kereses: null }, true);
  assert.deepEqual(c.allapot, { fajta: 'var', szoveg: 'Még nem kerestem' });
});

test('gyanús verzió-szöveg nem „új” és nem kerül a hídnak szánt nézetbe', () => {
  for (const rossz of ['0.4.x', '../../etc', '0.4.4.0; rm -rf', '', 'v1.2', '1', '1.2.3.4.5']) {
    const n = frissitesNezet({ ...alap, legfrissebb: rossz, uj: true }, true);
    assert.equal(n.uj, false, rossz);
    assert.equal(n.frissitGomb, false, rossz);
  }
  assert.ok(VERZIO_MINTA.test('0.4.10') && VERZIO_MINTA.test('1.2.3.4') && !VERZIO_MINTA.test('1'));
});

test('a kiadási jegyzet link csak https lehet', () => {
  assert.equal(frissitesNezet({ ...alap, uj: true, legfrissebb: '0.4.4.0', jegyzet_url: 'javascript:alert(1)' }, true).jegyzetUrl, '');
  assert.equal(frissitesNezet({ ...alap, uj: true, legfrissebb: '0.4.4.0', jegyzet_url: 'http://x' }, true).jegyzetUrl, '');
});

test('az utolsó frissítés eredménye: siker / hiba / üres', () => {
  assert.deepEqual(eredmenyNezet({ ok: true, szoveg: '0.4.3.8 → 0.4.4.0', azon: 'x' }), { ok: true, szoveg: '0.4.3.8 → 0.4.4.0' });
  assert.deepEqual(eredmenyNezet({ ok: false, szoveg: '[HIBA] A Strings fut' }), { ok: false, szoveg: '[HIBA] A Strings fut' });
  assert.equal(eredmenyNezet(null), null);
  assert.equal(eredmenyNezet({ ok: true, szoveg: '' }), null);
  assert.equal(eredmenyNezet('x'), null);
  assert.equal(frissitesNezet({ ...alap, utolso_eredmeny: { ok: true, szoveg: 'a → b' } }, true).eredmeny.ok, true);
});

test('fogaskerék: aria-label kiegészítés csak pöttyel', () => {
  assert.deepEqual(fogaskerekFelirat(alap), { aria: 'Beállítások', title: 'Beállítások (⌘,)' });
  assert.deepEqual(fogaskerekFelirat(null), { aria: 'Beállítások', title: 'Beállítások (⌘,)' });
  const f = fogaskerekFelirat({ ...alap, uj: true, legfrissebb: '0.4.4.0' });
  assert.match(f.aria, /elérhető frissítés/);
  assert.match(f.aria, /0\.4\.4\.0/);
  assert.equal(fogaskerekFelirat({ ...alap, elerheto: false, uj: true }).aria, 'Beállítások');
});

test('időszöveg: érvényes ISO → szöveg, hibás → üres', () => {
  assert.match(idoSzoveg('2026-12-10T10:00:00Z'), /2026/);
  assert.equal(idoSzoveg('nem-ido'), '');
  assert.equal(idoSzoveg(''), '');
});

// ---- statikus őrök a beallitasok.js-re és a CSS-re ----

test('beallitasok.js: induláskor egyszer kérdez, a híd tettét a letöltés UTÁN hívja, a felülettől utat nem küld', () => {
  const js = olvas('web', 'js', 'beallitasok.js');
  assert.equal((js.match(/frissitesBetolt\(\);/g) || []).length, 1, 'az induláskori hívás egyetlen helyen van (beallitasokInit)');
  const init = js.slice(js.indexOf('export function beallitasokInit'));
  assert.match(init, /frissitesBetolt\(\);/);
  const indit = js.slice(js.indexOf('async function frissitesIndit'), js.indexOf('async function masolas'));
  assert.ok(indit.indexOf("'frissites/letolt'") > -1 && indit.indexOf("tett: 'frissites'") > indit.indexOf("'frissites/letolt'"));
  assert.match(indit, /verzio: v\.adat\.verzio/);
  assert.doesNotMatch(indit, /\b(ut|path|mappa)\s*:/, 'a híd tettének nincs út-mezője');
  const kodja = js.split('\n').filter((s) => !s.trim().startsWith('//')).join('\n');
  assert.equal(/innerHTML|insertAdjacentHTML|outerHTML/.test(kodja), false, 'szerver-szöveg csak szövegcsomópontként kerül a DOM-ba');
});

test('a pötty a meglévő tokenekből színeződik, nincs beégetett szín', () => {
  const css = olvas('web', 'beallitasok.css');
  const sor = css.split('\n').find((s) => s.startsWith('.beall-potty'));
  assert.ok(sor, 'van .beall-potty szabály');
  assert.match(sor, /var\(--acc/);
  assert.doesNotMatch(sor, /#[0-9a-fA-F]{3,8}\b|rgb\(|rgba\(|hsl\(/);
  assert.match(css, /#g-beall\s*\{\s*position:\s*relative/);
});

test('a fogaskerék-gomb a main.js-ben / index.html-ben azonosítható (#g-beall), a pötty ide kerül', () => {
  assert.match(olvas('web', 'index.html'), /id="g-beall"/);
  assert.match(olvas('web', 'js', 'beallitasok.js'), /\$\('#g-beall'\)/);
});

test('futó Kutasd ki: a nézet jelzi (kutatasFut), a gomb a beallitasok.js-ben tiltva és a szöveg kiírva', () => {
  const uj = { ...alap, legfrissebb: '0.4.4.0', uj: true };
  assert.equal(frissitesNezet(uj, true).kutatasFut, false);
  const n = frissitesNezet({ ...uj, kutatas_fut: true }, true);
  assert.equal(n.kutatasFut, true);
  assert.equal(n.kutatasFutSzoveg, 'Fut egy Kutasd ki — várd meg, vagy állítsd le.');
  const forras = olvas('web', 'js', 'beallitasok.js');
  assert.match(forras, /disabled: F\.foglalt \|\| n\.kutatasFut \? true : null, 'data-f': 'friss-indit'/);
  assert.match(forras, /'friss-kutatas-fut'/);
});

test('a frissítés megszakadása: a híd-hívás be van kötve, a gomb újra él, a sor kiírja az elmaradást', () => {
  const forras = olvas('web', 'js', 'beallitasok.js');
  assert.match(forras, /window\.redstring\.frissitesMegszakadt = frissitesMegszakadt;/);
  assert.match(forras, /function frissitesMegszakadt\(\) \{\s*F\.foglalt = '';\s*F\.uzenet = FRISSITES_ELMARAD_SZOVEG;/);
  assert.equal(FRISSITES_ELMARAD_SZOVEG, 'A frissítés elmaradt: a Strings nem lépett ki.');
});
