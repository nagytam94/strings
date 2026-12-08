// kereses.js — keresés a táblán (⌘F) és fókusz mód (F).
// Két rész: fent a TISZTA függvények (node-ból tesztelhetők: keres, talalatok, nezetKozepre, fokuszHalmaz),
// lent a felület (keresesInit). A keresés és a fókusz SEMMIT nem ír a táblába: nem `valtoztat`, nincs mentés, nincs
// visszavonási lépés — csak osztályokat és CSS-kiemelést tesz a DOM-ra, a nézetet pedig a megszokott úton állítja.
// A rajz.js / szerkeszto.js importja szándékosan késleltetett (az api.js a betöltéskor a böngésző `document`-jét kéri,
// a tiszta rész viszont node alatt is betölthető maradjon).

import { A, figyel, jelez } from './allapot.js';
import { h, sv, ikon } from './dom.js';
import * as G from './geometria.js';
import * as M from './modell.js';

// ── szövegillesztés: ékezet- és kisbetű-független ───────────────────────────

const KULON = { 'ł': 'l', 'đ': 'd', 'ø': 'o', 'ß': 'ss', 'æ': 'ae', 'œ': 'oe' };
const CSAK_ASCII = /^[\x00-\x7f]*$/; // eslint-disable-line no-control-regex

function egyJel(ch) {
  if (ch.charCodeAt(0) === 160) return ' '; // nbsp (a szerkesztett mező ilyet is tehet)
  return ch.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '').replace(/[łđøßæœ]/g, (c) => KULON[c]);
}

const tar = new Map(); // szöveg → leképezés (a húzás közbeni újraszámolás ne normalizáljon újra)
const TAR_MAX = 6000;

/** { n, kezd, veg }: a normalizált szöveg, és hogy az i. normalizált jel az eredeti [kezd[i], veg[i]) szakaszából jön (ASCII-nál null = azonos). */
function terkepez(szoveg) {
  const s = String(szoveg == null ? '' : szoveg);
  let t = tar.get(s);
  if (t) return t;
  if (CSAK_ASCII.test(s)) t = { n: s.toLowerCase(), kezd: null, veg: null };
  else {
    let n = '';
    const kezd = [];
    const veg = [];
    let i = 0;
    for (const ch of s) {
      const e = egyJel(ch);
      for (let j = 0; j < e.length; j += 1) { kezd.push(i); veg.push(i + ch.length); }
      n += e;
      i += ch.length;
    }
    t = { n, kezd, veg };
  }
  if (tar.size >= TAR_MAX) tar.clear();
  tar.set(s, t);
  return t;
}

/** A keresett kifejezés normalizált alakja (üres: nincs mit keresni). */
export const lekerdezes = (kif) => terkepez(String(kif == null ? '' : kif).trim()).n;

/** A szövegben a kifejezés minden előfordulása az EREDETI szöveg [kezdet, vég) határaival (a kiemeléshez). */
export function talalatok(szoveg, kif) {
  const q = lekerdezes(kif);
  if (!q) return [];
  const t = terkepez(szoveg);
  const ki = [];
  let p = t.n.indexOf(q);
  while (p >= 0) {
    const v = p + q.length - 1;
    ki.push(t.kezd ? [t.kezd[p], t.veg[v]] : [p, v + 1]);
    p = t.n.indexOf(q, p + q.length);
  }
  return ki;
}

const tartalmaz = (szoveg, q) => !!szoveg && terkepez(szoveg).n.includes(q);

const utolsoTag = (ut) => String(ut || '').replace(/\/+$/, '').split('/').pop();

/** A link kereshető nevei: a cím, és helyi fájlnál / mappánál az út utolsó tagja. */
function linkNevek(l) {
  const nevek = [];
  if (l.cim) nevek.push(l.cim);
  if ((l.tipus === 'fajl' || l.tipus === 'mappa') && l.url) nevek.push(utolsoTag(l.url));
  return nevek;
}

/**
 * Keresés a táblán. Mezők: kártyacím, alpont, tű-címke, madzag-címke, link / csatolmány (cím, helyi út utolsó tagja),
 * keret-cím (ha a táblán van `keretek[]`). Vissza: olvasási sorrendben (fentről le, balról jobbra; egy kártya
 * elemei együtt: cím, alpontok, linkek) a találatok `{ fajta, id, kartya?, pont?, link?, szoveg, x, y }` alakban —
 * `fajta`: 'kartya' | 'pont' | 'tu' | 'madzag' | 'link' | 'keret'; `id` a találat saját azonosítója; `szoveg` a
 * mező teljes szövege; `x`, `y` a találat horgonya a világban. Üres kifejezésre üres lista.
 */
export function keres(doc, kif) {
  const q = lekerdezes(kif);
  if (!q || !doc) return [];
  const ki = [];
  const fel = (x, y, adat) => ki.push({ ...adat, x, y, _s: ki.length });
  const veg = (v) => {
    if (v && v.tu) { const t = M.tuKeres(doc, v.tu); return t ? { x: t.x, y: t.y } : null; }
    const k = v && M.kartyaKeres(doc, v.kartya);
    return k ? { x: k.x + (k.szel || M.ALAP_SZEL) / 2, y: k.y } : null;
  };

  for (const k of doc.kartyak || []) {
    if (tartalmaz(k.cim, q)) fel(k.x, k.y, { fajta: 'kartya', id: k.id, kartya: k.id, szoveg: k.cim });
    for (const p of k.pontok || []) {
      if (tartalmaz(p.szoveg, q)) fel(k.x, k.y, { fajta: 'pont', id: p.id, kartya: k.id, pont: p.id, szoveg: p.szoveg });
    }
    for (const l of k.linkek || []) {
      const nev = linkNevek(l).find((n) => tartalmaz(n, q));
      if (nev !== undefined) fel(k.x, k.y, { fajta: 'link', id: l.id, kartya: k.id, link: l.id, szoveg: nev });
    }
  }
  for (const t of doc.tuk || []) {
    if (tartalmaz(t.cimke, q)) fel(t.x, t.y, { fajta: 'tu', id: t.id, szoveg: t.cimke });
  }
  for (const m of doc.madzagok || []) {
    if (!tartalmaz(m.cimke, q)) continue;
    const a = veg(m.a);
    const b = veg(m.b);
    const p = a && b ? { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 } : (a || b || { x: 0, y: 0 });
    fel(p.x, p.y, { fajta: 'madzag', id: m.id, szoveg: m.cimke });
  }
  for (const r of doc.keretek || []) {
    if (tartalmaz(r.cim, q)) fel(r.x, r.y, { fajta: 'keret', id: r.id, szoveg: r.cim });
  }
  ki.sort((a, b) => a.y - b.y || a.x - b.x || a._s - b._s);
  return ki.map(({ _s, ...adat }) => adat);
}

/**
 * A nézet, ami a találat befoglalóját ({x0, y0, x1, y1}, világ-egység) a (sz × m) nézetablak KÖZEPÉRE teszi.
 * A nagyítás marad; csak akkor kisebb, ha a találat így nem férne ki (a margóval).
 */
export const nezetKozepre = (nezet, hatar, sz, m, margo = 60) => G.illeszt(hatar, sz, m, margo, nezet.z);

/** Fókusz: az elem + a vele közvetlenül madzaggal / ággal összekötött kártyák és tűk, és a köztük futó madzagok. */
export function fokuszHalmaz(doc, elemId) {
  const elemek = new Set([elemId]);
  const vege = (v) => (v && (v.kartya || v.tu)) || null;
  for (const m of doc.madzagok || []) {
    const a = vege(m.a);
    const b = vege(m.b);
    if (a === elemId && b) elemek.add(b);
    else if (b === elemId && a) elemek.add(a);
  }
  const madzagok = new Set();
  for (const m of doc.madzagok || []) {
    if (elemek.has(vege(m.a)) && elemek.has(vege(m.b))) madzagok.add(m.id);
  }
  return { elemek, madzagok };
}

// ═══ felület ═══════════════════════════════════════════════════════════════

const HL = typeof CSS !== 'undefined' && !!CSS.highlights && typeof Highlight !== 'undefined';
const HL_ALL = 'rs-talalat';
const HL_AKT = 'rs-aktualis';

let rajz = null;   // ./rajz.js (késleltetve)
let szerk = null;  // ./szerkeszto.js (késleltetve)

const S = {
  nyitva: false,
  sav: null, mezo: null, szaml: null, jelzo: null, jelzoSzoveg: null,
  talalatok: [],
  i: -1,
  jelolt: [],            // a legutóbb megjelölt elemek: { elem, mezo, akt, szoveg }
  jelKif: '',            // azzal a kifejezéssel jelöltük meg őket
  fokusz: null,          // a fókuszált kártya / tű azonosítója
  halvany: new Set(),    // a fókusznál elhalványított elemek
  utemezve: false,
};

const bevitelben = () => (szerk ? szerk.bevitelben() : false);
const kulcs = (r) => `${r.fajta}/${r.id}`;

function celElem(r) {
  if (!rajz) return {};
  const kartya = r.kartya ? rajz.kartyaEl(r.kartya) : null;
  switch (r.fajta) {
    case 'kartya': { const e = kartya && kartya.querySelector('.k-cim'); return { elem: e, mezo: e }; }
    case 'pont': { const e = rajz.pontEl(r.kartya, r.pont); const m = e && e.querySelector('.p-szoveg'); return { elem: m, mezo: m }; }
    case 'tu': { const t = rajz.tuEl(r.id); const m = t && t.querySelector('.t-cimke'); return { elem: m, mezo: m }; }
    case 'madzag': return { elem: rajz.madzagEl(r.id) };
    case 'link': {
      const e = kartya && kartya.querySelector(`.l[data-link="${CSS.escape(r.link)}"]`);
      return { elem: e, mezo: e && e.querySelector('.l-cim') };
    }
    case 'keret': return { elem: document.querySelector(`[data-keret="${CSS.escape(r.id)}"]`) };
    default: return {};
  }
}

function tartomanyok(el, szoveg) {
  if (!el || el.textContent !== szoveg) return [];
  const par = talalatok(szoveg, S.mezo.value);
  if (!par.length) return [];
  const csomok = [];
  const bejaro = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  let o = 0;
  for (let n = bejaro.nextNode(); n; n = bejaro.nextNode()) { csomok.push({ n, o }); o += n.length; }
  const hely = (p) => {
    for (let i = csomok.length - 1; i >= 0; i -= 1) if (p >= csomok[i].o) return [csomok[i].n, p - csomok[i].o];
    return null;
  };
  const ki = [];
  for (const [s, e] of par) {
    const a = hely(s);
    const b = hely(e);
    if (!a || !b) continue;
    const r = document.createRange();
    r.setStart(a[0], a[1]);
    r.setEnd(b[0], b[1]);
    ki.push(r);
  }
  return ki;
}

function jelolesTorol() {
  for (const j of S.jelolt) j.elem.classList.remove('rs-t', 'rs-akt');
  S.jelolt = [];
  S.jelKif = '';
  if (HL) { CSS.highlights.delete(HL_ALL); CSS.highlights.delete(HL_AKT); }
}

/** A találatok megjelölése a DOM-on: a hordozó elem osztályt kap (`rs-t`, az aktuális még `rs-akt`), a szövegmezőkben a találat szavai ezen felül CSS-kiemelést. Ha semmi nem változott (azonos elemek, azonos szöveg), nem nyúl a DOM-hoz. */
function jelol() {
  if (!S.nyitva || !rajz) { jelolesTorol(); return; }
  const kif = S.mezo.value.trim();
  const uj = [];
  S.talalatok.forEach((r, i) => {
    const c = celElem(r);
    if (c.elem && c.elem.isConnected) uj.push({ elem: c.elem, mezo: c.mezo, akt: i === S.i, szoveg: r.szoveg });
  });
  const ugyanaz = kif === S.jelKif && uj.length === S.jelolt.length && uj.every((j, i) => {
    const e = S.jelolt[i];
    return e.elem === j.elem && e.akt === j.akt && e.szoveg === j.szoveg;
  });
  if (ugyanaz) return;
  jelolesTorol();
  S.jelKif = kif;
  const rendes = [];
  const aktualis = [];
  for (const j of uj) {
    const rg = HL ? tartomanyok(j.mezo, j.szoveg) : [];
    (j.akt ? aktualis : rendes).push(...rg);
    j.elem.classList.add('rs-t'); // a szöveg-kiemelés mellett MINDIG: nem minden motor fest ::highlight-ot (a WebKit-próba nem)
    j.elem.classList.toggle('rs-akt', j.akt);
  }
  S.jelolt = uj;
  if (HL) {
    if (rendes.length) CSS.highlights.set(HL_ALL, new Highlight(...rendes));
    if (aktualis.length) {
      const hl = new Highlight(...aktualis);
      hl.priority = 1;
      CSS.highlights.set(HL_AKT, hl);
    }
  }
}

function szamlaloFrissit() {
  const n = S.talalatok.length;
  const van = !!S.mezo.value.trim();
  S.szaml.textContent = van ? `${n ? S.i + 1 : 0} / ${n}` : '';
  S.szaml.classList.toggle('nincs', van && n === 0);
  S.sav.classList.toggle('nincs', van && n === 0);
}

/** A találat befoglalója a világban: a mért elem (ha van a DOM-ban), különben a táblából. */
function vilagHatar(r) {
  const c = celElem(r);
  if (r.fajta === 'madzag' && rajz) {
    const p = rajz.madzagKozep(r.id);
    if (p) return { x0: p.x - 40, y0: p.y - 14, x1: p.x + 40, y1: p.y + 6 };
  }
  const el = c.mezo || c.elem;
  if (el && el.isConnected && rajz) {
    const b = el.getBoundingClientRect();
    if (b.width || b.height) {
      const p = rajz.vilagPont(b.left, b.top);
      const q = rajz.vilagPont(b.right, b.bottom);
      return { x0: p.x, y0: p.y, x1: q.x, y1: q.y };
    }
  }
  const doc = A.doc;
  const k = r.kartya && M.kartyaKeres(doc, r.kartya);
  if (k) { const m = rajz ? rajz.kartyaMeret(k) : { sz: k.szel || M.ALAP_SZEL, m: M.becsultMagassag(k) }; return { x0: k.x, y0: k.y, x1: k.x + m.sz, y1: k.y + m.m }; }
  const keret = r.fajta === 'keret' && (doc.keretek || []).find((x) => x.id === r.id);
  if (keret) return { x0: keret.x, y0: keret.y, x1: keret.x + keret.sz, y1: keret.y + keret.m };
  return { x0: r.x - 30, y0: r.y - 20, x1: r.x + 30, y1: r.y + 20 };
}

function ugrik(r) {
  if (!r || !rajz) return;
  const { sz, m } = rajz.tablaMeret();
  rajz.nezetMozgat(nezetKozepre(rajz.nezetCel(), vilagHatar(r), sz, m));
}

function keresFut({ ugras = true, megtart = false } = {}) {
  const elozo = megtart && S.talalatok[S.i] ? kulcs(S.talalatok[S.i]) : null;
  const elozoI = S.i;
  S.talalatok = A.doc ? keres(A.doc, S.mezo.value) : [];
  if (!S.talalatok.length) S.i = -1;
  else if (elozo) {
    const j = S.talalatok.findIndex((r) => kulcs(r) === elozo);
    S.i = j >= 0 ? j : Math.min(Math.max(elozoI, 0), S.talalatok.length - 1);
  } else S.i = 0;
  szamlaloFrissit();
  jelol();
  if (ugras && S.i >= 0) ugrik(S.talalatok[S.i]);
}

function lep(irany) {
  const n = S.talalatok.length;
  if (!n) return;
  S.i = (S.i + irany + n) % n;
  szamlaloFrissit();
  jelol();
  ugrik(S.talalatok[S.i]);
}

function savPozicio() {
  const t = document.getElementById('tabla');
  if (t) document.documentElement.style.setProperty('--rs-fent', `${Math.round(t.getBoundingClientRect().top + 10)}px`);
}

function keresNyit() {
  S.nyitva = true;
  S.sav.hidden = false;
  savPozicio();
  S.mezo.focus();
  S.mezo.select();
  if (S.mezo.value.trim()) keresFut({ ugras: false });
}

function keresZar() {
  if (!S.nyitva) return;
  S.nyitva = false;
  S.sav.hidden = true;
  S.talalatok = [];
  S.i = -1;
  jelolesTorol();
  const t = document.getElementById('tabla');
  if (t && S.sav.contains(document.activeElement)) t.focus({ preventScroll: true });
}

// ── fókusz mód ─────────────────────────────────────────────────────────────

const kartyaVagyTu = (id) => !!(A.doc && (M.kartyaKeres(A.doc, id) || M.tuKeres(A.doc, id)));

function fokuszRajzol() {
  if (!S.fokusz || !rajz || !A.doc) return;
  const { elemek, madzagok } = fokuszHalmaz(A.doc, S.fokusz);
  const uj = new Set();
  for (const k of A.doc.kartyak) if (!elemek.has(k.id)) uj.add(rajz.kartyaEl(k.id));
  for (const t of A.doc.tuk) if (!elemek.has(t.id)) uj.add(rajz.tuEl(t.id));
  for (const m of A.doc.madzagok) if (!madzagok.has(m.id)) uj.add(rajz.madzagEl(m.id));
  uj.delete(null);
  for (const e of S.halvany) if (!uj.has(e)) e.classList.remove('rs-halv');
  for (const e of uj) if (!S.halvany.has(e)) e.classList.add('rs-halv');
  S.halvany = uj;
}

export function fokuszBe(elemId) {
  if (!kartyaVagyTu(elemId)) return false;
  S.fokusz = elemId;
  const k = M.kartyaKeres(A.doc, elemId);
  const t = k ? null : M.tuKeres(A.doc, elemId);
  const nev = (k ? k.cim : t.cimke) || (k ? 'névtelen kártya' : 'névtelen tű');
  S.jelzoSzoveg.textContent = `Fókusz: ${nev.length > 40 ? `${nev.slice(0, 40)}…` : nev}`;
  S.jelzo.hidden = false;
  savPozicio();
  fokuszRajzol();
  return true;
}

export function fokuszKi() {
  S.fokusz = null;
  for (const e of S.halvany) e.classList.remove('rs-halv');
  S.halvany = new Set();
  if (S.jelzo) S.jelzo.hidden = true;
}

export const fokuszban = () => S.fokusz !== null;

function fokuszValt() {
  if (fokuszban()) { fokuszKi(); return; }
  const lehet = Array.from(A.kijelolt).filter(kartyaVagyTu);
  if (lehet.length === 1) fokuszBe(lehet[0]);
  else if (A.kampok.ertesit) A.kampok.ertesit('Fókusz: jelölj ki egyetlen kártyát vagy tűt, aztán F.');
}

// ── billentyűk, bekötés ────────────────────────────────────────────────────

function billentyu(e) {
  if (e.isComposing) return;
  const mod = e.metaKey || e.ctrlKey;
  const k = e.key;
  if (mod && !e.altKey && !e.shiftKey && (k === 'f' || k === 'F')) { e.preventDefault(); keresNyit(); return; }
  if (k === 'Escape') {
    if (S.nyitva && (S.sav.contains(e.target) || !bevitelben())) { e.preventDefault(); keresZar(); return; }
    if (fokuszban() && !bevitelben()) fokuszKi(); // a többi Esc-kezelő (kijelölés törlése) mehet tovább
    return;
  }
  if (!mod && !e.altKey && !e.repeat && (k === 'f' || k === 'F') && !bevitelben()) { e.preventDefault(); fokuszValt(); }
}

function utemez() {
  if (S.utemezve || (!S.nyitva && !fokuszban())) return;
  S.utemezve = true;
  queueMicrotask(() => { // a rajzoló ugyanabban a körben már lefutott: az újraépített elemekre visszakerül a jelölés
    S.utemezve = false;
    if (S.nyitva) keresFut({ ugras: false, megtart: true });
    if (fokuszban()) { if (kartyaVagyTu(S.fokusz)) fokuszRajzol(); else fokuszKi(); }
  });
}

const nyil = (le) => sv('svg', { class: 'ikon', viewBox: '0 0 16 16', width: 14, height: 14, fill: 'none', stroke: 'currentColor', 'stroke-width': 1.8, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' },
  sv('path', { d: le ? 'M4 6l4 4 4-4' : 'M4 10l4-4 4 4' }));

export function keresesInit() {
  import('./rajz.js').then((m) => { rajz = m; });
  import('./szerkeszto.js').then((m) => { szerk = m; });

  S.mezo = h('input', { class: 'rs-mezo', type: 'text', placeholder: 'Keresés a táblán', 'aria-label': 'Keresés a táblán', autocomplete: 'off', spellcheck: 'false' });
  S.szaml = h('span', { class: 'rs-szaml', 'aria-live': 'polite' });
  const elozo = h('button', { class: 'ikon-gomb rs-gomb', type: 'button', title: 'Előző találat (⇧Enter)', 'aria-label': 'Előző találat' }, nyil(false));
  const kovetkezo = h('button', { class: 'ikon-gomb rs-gomb', type: 'button', title: 'Következő találat (Enter)', 'aria-label': 'Következő találat' }, nyil(true));
  const bezar = h('button', { class: 'ikon-gomb rs-gomb', type: 'button', title: 'Bezárás (Esc)', 'aria-label': 'Keresés bezárása' }, ikon('x', 12));
  S.sav = h('div', { class: 'kereses-sav', id: 'kereses-sav', role: 'search', hidden: true },
    h('span', { class: 'rs-ikon' }, ikon('nagyito', 14)), S.mezo, S.szaml, elozo, kovetkezo, bezar);

  S.jelzoSzoveg = h('span', { class: 'rs-fokusz-szoveg' });
  const kilep = h('button', { class: 'ikon-gomb rs-gomb', type: 'button', title: 'Kilépés a fókuszból (Esc)', 'aria-label': 'Kilépés a fókuszból' }, ikon('x', 12));
  S.jelzo = h('div', { class: 'rs-fokusz-jelzo', role: 'status', hidden: true }, S.jelzoSzoveg, h('span', { class: 'rs-fokusz-sugo' }, 'F / Esc: kilépés'), kilep);

  document.body.append(S.sav, S.jelzo);

  S.mezo.addEventListener('input', () => keresFut());
  S.mezo.addEventListener('keydown', (e) => {
    if (e.isComposing) return;
    if (e.key === 'Enter') { e.preventDefault(); lep(e.shiftKey ? -1 : 1); }
  });
  elozo.addEventListener('click', () => lep(-1));
  kovetkezo.addEventListener('click', () => lep(1));
  bezar.addEventListener('click', keresZar);
  kilep.addEventListener('click', fokuszKi);
  for (const el of [S.sav, S.jelzo]) { // a sáv eseményei ne jussanak a táblához (pásztázás, dupla kattintás, görgő)
    for (const t of ['pointerdown', 'dblclick', 'wheel', 'contextmenu']) el.addEventListener(t, (e) => e.stopPropagation(), { passive: true });
  }

  document.addEventListener('keydown', billentyu, true);
  window.addEventListener('resize', () => { if (S.nyitva || fokuszban()) savPozicio(); });
  figyel('doc', utemez);
}
