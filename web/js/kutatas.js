// kutatas.js — „Kutasd ki”: kérés a szervernek, a kérések állapotának követése, jelvény a kérő kártyán / alponton.
// A kérés tartalmát (a témát) a SZERVER állítja össze a mentett táblából — innen csak a kártya / alpont azonosítója megy.

import { A, figyel, kijelol } from './allapot.js';
import * as M from './modell.js';
import { keres } from './api.js';
import { kartyaEl, pontEl } from './rajz.js';
import { ertesit } from './feluletek.js';
import { nezetKozepre } from './tettek.js';
import { befejezes } from './kutatas_atmenet.js';

const GYORS = 3000;            // ilyen gyakran kérdez rá, AMÍG van várakozó / futó kérés (különben nem kérdez)
let keresek = [];
let szunetel = false;          // a kutatás ki van kapcsolva: a függő kérések állnak              // a szerver listája (legújabb elöl)
let idozito = 0;
let rajzKeres = 0;
const latott = new Map();      // kérés-id → az utoljára látott állapot (az értesítéshez)
const sajat = new Set();       // az ezen a felületen indított kérések id-je: a gyorsan elbukót sosem látjuk élőnek, mégis szólni kell róla

const ut = () => `tabla/${encodeURIComponent(A.nev)}/kutatas`;
const elo = (k) => k && (k.allapot === 'var' || k.allapot === 'fut');

/** A folyamatban lévő kérések a táblán: {kartya, pont|null, allapot} (a próbák és a jelvények forrása). */
export const kutatasok = () => keresek.filter(elo).map((k) => ({ id: k.id, kartya: k.kartya, pont: k.pont || null, allapot: k.allapot }));

function jelvenyek() {
  for (const el of document.querySelectorAll('[data-kutatas]')) {
    el.removeAttribute('data-kutatas');
    el.removeAttribute('data-kutatas-felirat');
  }
  for (const k of keresek) {
    if (!elo(k)) continue;
    const el = k.pont ? pontEl(k.kartya, k.pont) : kartyaEl(k.kartya);
    if (!el) continue;
    el.setAttribute('data-kutatas', k.allapot);
    el.setAttribute('data-kutatas-felirat', k.allapot === 'fut' ? 'kutatás folyik…' : (szunetel ? 'kutatás szünetel (kikapcsolva)' : 'kutatásra vár'));
  }
}

/** Az újrarajzolás az elemeket kicserélheti: a jelvények a következő képkockában visszakerülnek. */
function jelvenyUtemez() {
  if (rajzKeres || !keresek.some(elo)) return;
  rajzKeres = requestAnimationFrame(() => { rajzKeres = 0; jelvenyek(); });
}

function mutat(kartyaId) {
  const k = M.kartyaKeres(A.doc, kartyaId);
  if (!k) { ertesit('A javaslat-kártya pár másodperc múlva megjelenik a táblán.'); return; }
  kijelol([kartyaId]);
  nezetKozepre(k.x + (k.szel || M.ALAP_SZEL) / 2, k.y + 60);
}

function utemez() {
  clearTimeout(idozito);
  if (keresek.some(elo)) idozito = setTimeout(frissit, GYORS);
}

async function frissit() {
  const v = await keres(ut());
  if (!v.ok || !v.adat || !Array.isArray(v.adat.keresek)) { utemez(); return null; } // régi szerver: nincs ilyen végpont — csendben
  keresek = v.adat.keresek;
  szunetel = v.adat.szunetel === true;
  for (const k of keresek) {
    const vege = befejezes(latott.get(k.id), sajat.has(k.id), k.allapot);
    if (vege) {
      if (vege === 'kesz') ertesit('Megjött a kutatás: javaslat-kártya került a táblára.', { gomb: 'Mutasd', tett: () => mutat(k.eredmeny), ido: 12000 });
      else ertesit(`A kutatás nem sikerült: ${k.hiba || 'ismeretlen ok'}.`, { ido: 10000 });
    }
    latott.set(k.id, k.allapot);
    if (!elo(k)) sajat.delete(k.id);
  }
  jelvenyek();
  utemez();
  return v.adat;
}

/** Kutatás kérése egy kártyára vagy alpontra. Igaz, ha a kérés sorba került. */
export async function kutatastKer(kartyaId, pontId = null) {
  // a kutatás eredményét a háttérprogram írja a táblába: a régi a színeket eldobná → csak olvasható módban nem indul
  if (window.redstring.csakOlvashato()) {
    ertesit('A tábla csak olvasható (a Strings frissült): lépj ki (⌘Q) és nyisd meg újra, utána indítható a kutatás.', { ido: 8000 });
    return false;
  }
  // a szerver a MENTETT táblából dolgozik: előbb a lemezre kerül, amit most írtál
  if (!window.redstring.mentve() && !(await window.redstring.azonnalMent())) {
    ertesit('A táblát nem sikerült elmenteni, ezért a kutatás nem indult el.', { ido: 8000 });
    return false;
  }
  const v = await keres(ut(), { method: 'POST', body: pontId ? { kartya: kartyaId, pont: pontId } : { kartya: kartyaId } });
  if (v.ok) {
    if (v.adat && v.adat.id) sajat.add(v.adat.id);
    ertesit('Elindult a kutatás — az eredmény javaslat-kártyaként érkezik a táblára.', { ido: 6000 });
    await frissit();
    return true;
  }
  const p = v.adat && v.adat.plafon;
  if (v.status === 409) ertesit('Erre már folyik kutatás.');
  else if (v.status === 429) {
    ertesit(p && p.ma >= p.napi ? `Mára elfogyott a kutatási keret (${p.napi} kérés / nap).` : 'Most túl sok kutatás vár sorban — próbáld kicsit később.', { ido: 8000 });
  } else ertesit(`A kutatást nem sikerült elindítani${v.adat && v.adat.hiba ? `: ${v.adat.hiba}` : '.'}`, { ido: 8000 });
  return false;
}

export function kutatasInit() {
  A.kampok.kutatastKer = kutatastKer;
  figyel('doc', jelvenyUtemez);
  frissit(); // betöltéskor: ha maradt futó kérés, a jelvénye visszakerül, és a követés folytatódik
}
