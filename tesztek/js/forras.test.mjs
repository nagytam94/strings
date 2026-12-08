// Forrás-gát: láthatatlan sorvég- és szóköz-karakter nem lehet a felület forrásában.
// Gyökér (2026-11-17): egy íróeszköz a reguláris kifejezésbe szánt U+2028 / U+2029 ESCAPE-et valódi karakterré
// alakította; a böngésző ezt sorvégnek veszi („Invalid regular expression: missing /”), a teljes felület megállt,
// a `node --check` pedig nem jelzett. Ezért: karakter-szűrő + minden modul valódi betöltése.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const WEB = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'web');
const TILOS = [0x2028, 0x2029, 0x00a0, 0x200b, 0xfeff];

function fajlok(mappa) {
  const ki = [];
  for (const nev of readdirSync(mappa)) {
    const ut = join(mappa, nev);
    if (statSync(ut).isDirectory()) ki.push(...fajlok(ut));
    else if (/\.(js|mjs|css|html|svg)$/.test(nev)) ki.push(ut);
  }
  return ki;
}

test('a szűrő tényleg talál (pozitív kontroll)', () => {
  const minta = `a${String.fromCodePoint(0x2028)}b`;
  assert.equal(Array.from(minta).some((c) => TILOS.includes(c.codePointAt(0))), true);
});

test('nincs láthatatlan sorvég / szóköz a forrásban', () => {
  const lista = fajlok(WEB);
  assert.ok(lista.length >= 10, `a bejárás fájlokat talál (${lista.length})`);
  const talalat = [];
  for (const ut of lista) {
    readFileSync(ut, 'utf8').split('\n').forEach((sor, i) => {
      for (const c of sor) if (TILOS.includes(c.codePointAt(0))) talalat.push(`${ut}:${i + 1}: U+${c.codePointAt(0).toString(16).toUpperCase().padStart(4, '0')}`);
    });
  }
  assert.deepEqual(talalat, []);
});

test('minden JS-modul betölthető (szintaxis): a DOM hiánya megengedett, a szintaxishiba nem', async () => {
  for (const ut of fajlok(join(WEB, 'js'))) {
    try {
      await import(pathToFileURL(ut).href); // eslint-disable-line no-await-in-loop
    } catch (hiba) {
      assert.ok(hiba instanceof ReferenceError || hiba instanceof TypeError, `${ut}: ${hiba.name}: ${hiba.message}`);
      assert.match(hiba.message, /document|window|location|navigator|URL/, `${ut}: ${hiba.message}`);
    }
  }
});
