// tettek.js — a felület műveletei (amit gomb, menü, billentyű és egér egyaránt hív).

import { A, valtoztat, jelez, kijelol } from './allapot.js';
import * as M from './modell.js';
import * as G from './geometria.js';
import { h } from './dom.js';
import { nezetAlkalmaz, nezetMozgat, nezetCel, tablaMeret, kartyaMeret, kartyaEl, pontEl, tuEl, keretEl, fokusz, madzagKozep, retegek, vilagPont } from './rajz.js';

// ── nézet ──────────────────────────────────────────────────────────────────

function nezetBe(n) {
  nezetMozgat(n);
}

export function kozepPont() {
  const { sz, m } = tablaMeret();
  return G.vilagba(A.nezet, sz / 2, m / 2);
}

export function nagyitasBeallit(z) {
  const { sz, m } = tablaMeret();
  nezetBe(G.nagyit(nezetCel(), sz / 2, m / 2, z));
}

export const nagyitLepes = (szorzo) => nagyitasBeallit(nezetCel().z * szorzo);

export function mindLatszik() {
  const { sz, m } = tablaMeret();
  nezetBe(G.illeszt(M.hatarok(A.doc, kartyaMeret), sz, m, 70, 1));
}

export function nezetKozepre(x, y) {
  const { sz, m } = tablaMeret();
  const { z } = nezetCel();
  nezetBe({ z, tx: sz / 2 - x * z, ty: m / 2 - y * z });
}

/** Az egér helye a világban, ha a táblán van; különben a nézet közepe. */
export function egerVagyKozep() {
  return A.eger.bent ? vilagPont(A.eger.x, A.eger.y) : kozepPont();
}

// ── létrehozás, törlés ─────────────────────────────────────────────────────

const betelt = (mi) => { if (A.kampok.ertesit) A.kampok.ertesit(`A tábla megtelt: több ${mi} nem fér rá.`); return null; };

export function ujKartyaItt(x, y, adat = {}, { szerkeszt = true } = {}) {
  const k = valtoztat((d) => M.ujKartya(d, Math.round(x), Math.round(y), adat));
  if (!k) return betelt('kártya');
  kijelol([k.id]);
  if (szerkeszt) fokusz(k.id, 'cim', 'vege');
  return k.id;
}

export function ujTuItt(x, y) {
  const t = valtoztat((d) => M.ujTu(d, Math.round(x), Math.round(y)));
  if (!t) return betelt('tű');
  kijelol([t.id]);
  fokusz(t.id, 'tucimke', 0);
  return t.id;
}

export function kijeloltTorol() {
  if (!A.kijelolt.size) return false;
  const idk = Array.from(A.kijelolt);
  A.kijelolt.clear();
  valtoztat((d) => M.torol(d, idk));
  jelez('kijeloles');
  return true;
}

export function tuMod(be = A.mod !== 'tu') {
  A.mod = be ? 'tu' : null;
  jelez('kijeloles');
}

// ── jelölés, rögzítés ──────────────────────────────────────────────────────

export function jelolesValt(kartyaId, pontId, jelolesId = 'kutatas') {
  return valtoztat((d) => M.jelolValt(d, kartyaId, pontId, jelolesId));
}

export function rogzitValt(id) {
  valtoztat((d) => {
    const e = M.kartyaKeres(d, id) || M.tuKeres(d, id);
    if (!e) return;
    if (e.rogzitett) delete e.rogzitett; else e.rogzitett = true;
  });
}

export function tuMeretValt(id, meret) {
  valtoztat((d) => M.tuMeretBeallit(d, id, meret));
}

/** A tű színe (a piros a mező törlése). */
export function tuSzinValt(id, szin) {
  valtoztat((d) => M.tuSzinBeallit(d, id, szin));
}

/** A madzag színe; null = automatikus (a mező törlése). */
export function madzagSzinValt(id, szin) {
  valtoztat((d) => M.madzagSzinBeallit(d, id, szin));
}

/** Az ügynök / parancs által feltett kártya (vagy madzag) „új” jelzése lekerül, amikor a felhasználó hozzányúl. */
export function ujLevesz(id) {
  const k = M.kartyaKeres(A.doc, id) || M.madzagKeres(A.doc, id);
  if (!k || !k.uj) return;
  valtoztat((d) => { delete (M.kartyaKeres(d, id) || M.madzagKeres(d, id)).uj; }, { visszavonhato: false });
}

let jeloltIndex = -1;

/** Végiglépked a jelölt elemeken: a nézet közepére hozza és megvillantja a következőt. */
export function ugrasJeloltre(jelolesId = 'kutatas') {
  const lista = M.jeloltek(A.doc, jelolesId);
  if (!lista.length) return null;
  jeloltIndex = (jeloltIndex + 1) % lista.length;
  const cel = lista[jeloltIndex];
  const k = M.kartyaKeres(A.doc, cel.kartya);
  const meret = kartyaMeret(k);
  const sor = cel.pont ? pontEl(cel.kartya, cel.pont) : null;
  nezetKozepre(k.x + meret.sz / 2, k.y + (sor ? sor.offsetTop + sor.offsetHeight / 2 : meret.m / 2));
  kijelol([k.id]);
  const el = sor || kartyaEl(k.id);
  if (el) {
    el.classList.remove('villan');
    void el.offsetWidth; // az animáció újraindítása
    el.classList.add('villan');
  }
  return cel;
}

// ── kihúzás a menüből ──────────────────────────────────────────────────────

export function kihuzMellette(kartyaId, pontId) {
  const k = M.kartyaKeres(A.doc, kartyaId);
  if (!k) return null;
  const meret = kartyaMeret(k);
  const sor = pontEl(kartyaId, pontId);
  const id = valtoztat((d) => M.kihuz(d, kartyaId, pontId, k.x + meret.sz + 70, k.y + (sor ? sor.offsetTop : 0)));
  if (id) kijelol([id]);
  return id;
}

// ── madzag-címke ───────────────────────────────────────────────────────────

/** Kis beviteli mező a madzag felezőpontján; Enter / elhagyás ment, Esc elvet. */
export function madzagCimkeSzerk(id) {
  const m = M.madzagKeres(A.doc, id);
  const hely = madzagKozep(id);
  if (!m || !hely) return;
  const { tuReteg } = retegek();
  for (const regi of tuReteg.querySelectorAll('.m-cimke-szerk')) regi.remove();
  const be = h('input', { class: 'm-cimke-szerk', type: 'text', maxlength: '200', placeholder: 'címke', 'aria-label': 'A madzag címkéje' });
  be.value = m.cimke || '';
  be.style.left = `${hely.x}px`;
  be.style.top = `${hely.y}px`;
  let kesz = false;
  const zar = (ment) => {
    if (kesz) return;
    kesz = true;
    const ertek = be.value.trim();
    be.remove();
    if (ment && ertek !== (m.cimke || '')) valtoztat((d) => { const mm = M.madzagKeres(d, id); if (mm) { mm.cimke = ertek; delete mm.uj; } });
  };
  be.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.key === 'Enter') zar(true);
    else if (e.key === 'Escape') zar(false);
  });
  be.addEventListener('blur', () => zar(true));
  be.addEventListener('pointerdown', (e) => e.stopPropagation());
  tuReteg.append(be);
  be.focus();
  be.select();
}

export function tuAtnevez(id) {
  if (tuEl(id)) fokusz(id, 'tucimke', 'vege');
}

// ── keretek (csoportok) ────────────────────────────────────────────────────

/** A keret átnevezése: a fejlécénél kér nevet. */
export async function keretAtnevez(id) {
  const c = M.keretKeres(A.doc, id);
  const el = keretEl(id);
  if (!c || !A.kampok.szovegKer) return;
  const r = el ? el.firstChild.getBoundingClientRect() : { left: 80, top: 120 };
  const uj = await A.kampok.szovegKer(r.left, r.top - 4, { helykitolto: 'A csoport neve', ertek: c.cim || '', max: 80 });
  if (uj === null) return;
  valtoztat((d) => { const k = M.keretKeres(d, id); if (k) k.cim = M.vag(uj, M.MAX_CIM); });
}

/** Új keret a kijelölt kártyák és tűk köré (a mért méretükkel), utána nevet kér. */
export function keretKijeloltekKore() {
  let x0 = Infinity; let y0 = Infinity; let x1 = -Infinity; let y1 = -Infinity;
  for (const id of A.kijelolt) {
    const k = M.kartyaKeres(A.doc, id);
    const tu = k ? null : M.tuKeres(A.doc, id);
    if (k) {
      const m = kartyaMeret(k);
      x0 = Math.min(x0, k.x); y0 = Math.min(y0, k.y); x1 = Math.max(x1, k.x + m.sz); y1 = Math.max(y1, k.y + m.m);
    } else if (tu) {
      x0 = Math.min(x0, tu.x - 20); y0 = Math.min(y0, tu.y - 20); x1 = Math.max(x1, tu.x + 120); y1 = Math.max(y1, tu.y + 24);
    }
  }
  if (!Number.isFinite(x0)) return null;
  const c = valtoztat((d) => M.ujKeret(d, x0 - 28, y0 - 34, x1 - x0 + 56, y1 - y0 + 62));
  if (!c) { if (A.kampok.ertesit) A.kampok.ertesit('Ennyi keret fér a táblára — előbb törölj egyet.'); return null; }
  kijelol([c.id]);
  keretAtnevez(c.id);
  return c.id;
}

export function ujKeretItt(x, y) {
  const c = valtoztat((d) => M.ujKeret(d, x, y, 340, 240));
  if (!c) return null;
  kijelol([c.id]);
  keretAtnevez(c.id);
  return c.id;
}
