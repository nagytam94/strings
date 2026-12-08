// csatolmany.js — a saját gépen lévő anyag a táblán: kép (másolat a képtárba), fájl és mappa (hivatkozás), előnézetek.
// Döntés: a kép másolódik, a fájl hivatkozás.

import { A } from './allapot.js';
import * as M from './modell.js';
import { h, ikon } from './dom.js';
import { keres, feltolt, apiUrl, linkAdat, felfed } from './api.js';
import { vilagPont } from './rajz.js';
import { ertesit } from './feluletek.js';
import { ujKartyaItt, kozepPont, egerVagyKozep } from './tettek.js';
import { linkHozzaad, linkObj, elonezetDoboz } from './linkek.js';
import { mdDom } from './md-rajz.js';

const KEP_KITERJ = /\.(png|jpe?g|gif|webp)$/i;
const KEP_TIPUS = /^image\/(png|jpeg|gif|webp)$/;
const MAX_EGYSZERRE = 20;

const tablaUt = () => `tabla/${encodeURIComponent(A.nev)}`;
const q = (ut) => `tabla=${encodeURIComponent(A.nev)}&ut=${encodeURIComponent(ut)}`;
const hid = () => (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.redstring) || null;
const hibaSzoveg = (v, alap) => (v.adat && v.adat.hiba) || alap;
const nevUtbol = (ut) => String(ut).replace(/\/+$/, '').split('/').pop() || '/';

export const kepUrl = (azon) => apiUrl(`${tablaUt()}/csatolmany/${encodeURIComponent(azon)}`);
export const fajlKepUrl = (ut) => apiUrl(`fajl/nyers?${q(ut)}`);

function kepLink(adat, nev) {
  return { id: M.ujId('l-'), url: adat.url, tipus: 'kep', azon: adat.azon, cim: M.vag(nev || adat.nev || 'Kép', 300) };
}

/** Képbájtok (vágólap, böngészőbe húzott fájl) a képtárba; a kész link-objektumot adja, hibánál null. */
async function kepFeltolt(blob, nev) {
  const v = await feltolt(`${tablaUt()}/csatolmany`, blob);
  if (!v.ok) { ertesit(`A kép nem került a táblára: ${hibaSzoveg(v, `HTTP ${v.status}`)}`); return null; }
  return kepLink(v.adat, nev && !/^image\.\w+$/i.test(nev) ? nev : 'Kép');
}

/** Helyi útból link: a kép másolata a képtárba kerül, minden más hivatkozás marad. */
async function utLink(ut) {
  let adat;
  try { adat = await linkAdat(ut); } catch (hiba) { ertesit(hiba.message); return null; }
  const teljes = adat.azon || ut;
  if (adat.tipus === 'fajl' && KEP_KITERJ.test(teljes)) {
    const v = await keres(`${tablaUt()}/csatolmany-utbol`, { method: 'POST', body: { ut: teljes }, idokorlat: 30000 });
    if (v.ok) return kepLink(v.adat, v.adat.nev);
    // ha képként nem olvasható be (pl. sérült vagy túl nagy), fájl-hivatkozásként még felkerül
  }
  return linkObj(ut, adat);
}

/** A linkek a meglévő kártyára kerülnek, vagy új kártya készül nekik a (világ) x, y helyen. */
function elhelyez(linkek, { kartyaId = null, x = 0, y = 0, cim = '' } = {}) {
  const jo = linkek.filter(Boolean);
  if (!jo.length) return null;
  let id = kartyaId;
  if (!id) {
    id = ujKartyaItt(x, y, { cim }, { szerkeszt: false });
    if (!id) return null;
  }
  for (const l of jo) linkHozzaad(id, l, { visszavonhato: !!kartyaId });
  return id;
}

/** Helyi utak (fájl, mappa, kép) csatolása: a megadott kártyához, vagy új kártyaként a megadott (világ) helyen. */
export async function utCsatol(utak, kartyaId = null, hely = null) {
  const lista = Array.from(utak || []).filter((u) => typeof u === 'string' && u).slice(0, MAX_EGYSZERRE);
  if (!lista.length) return null;
  const linkek = [];
  for (const ut of lista) linkek.push(await utLink(ut)); // eslint-disable-line no-await-in-loop
  const v = hely || kozepPont();
  const egy = linkek.filter(Boolean);
  const cim = !kartyaId && egy.length === 1 && egy[0].tipus !== 'kep' ? nevUtbol(lista[0]) : '';
  return elhelyez(linkek, { kartyaId, x: v.x - M.ALAP_SZEL / 2, y: v.y - 22, cim });
}

/** Az app hídja: a Finderből az ablakra ejtett fájlok. */
async function ejtes({ utak, x, y } = {}) {
  for (let i = 0; !A.doc && i < 100; i += 1) await new Promise((kesz) => { setTimeout(kesz, 100); }); // eslint-disable-line no-await-in-loop
  if (!A.doc) return false; // a tábla 10 mp alatt sem töltött be: nincs mire tenni
  const alatta = document.elementFromPoint(Number(x) || 0, Number(y) || 0);
  const k = alatta && alatta.closest ? alatta.closest('.k') : null;
  const id = await utCsatol(utak, k ? k.dataset.id : null, vilagPont(Number(x) || 0, Number(y) || 0));
  return !!id;
}

export const tallozhat = () => !!hid();

/** Fájlválasztó az appban (a böngészőben nincs: ott az útvonalat be kell írni). */
export async function talloz(kartyaId = null) {
  const h0 = hid();
  if (!h0) return null;
  let utak = [];
  try { utak = await h0.postMessage({ tett: 'fajlValaszt', tobb: true, mappa: true }); } catch { utak = []; }
  if (!Array.isArray(utak) || !utak.length) return null;
  return utCsatol(utak, kartyaId);
}

// ── beillesztés és ejtés (kép) ─────────────────────────────────────────────

const kepFajlok = (dt) => Array.from((dt && dt.files) || []).filter((f) => KEP_TIPUS.test(f.type));

/** Amire a beillesztett kép kerül: a szerkesztett kártya, vagy az egyetlen kijelölt kártya; különben új kártya. */
function celKartya() {
  const a = document.activeElement;
  const k = a && a.isContentEditable && a.closest ? a.closest('.k') : null;
  if (k) return k.dataset.id;
  if (A.kijelolt.size === 1) {
    const id = Array.from(A.kijelolt)[0];
    if (M.kartyaKeres(A.doc, id)) return id;
  }
  return null;
}

async function kepekFel(fajlok, kartyaId, hely) {
  const linkek = [];
  for (const f of fajlok.slice(0, MAX_EGYSZERRE)) linkek.push(await kepFeltolt(f, f.name)); // eslint-disable-line no-await-in-loop
  return elhelyez(linkek, { kartyaId, x: hely.x - M.ALAP_SZEL / 2, y: hely.y - 22 });
}

// ── előnézetek ─────────────────────────────────────────────────────────────

function meretSzoveg(n) {
  if (!Number.isFinite(n)) return '';
  if (n < 1000) return `${n} B`;
  if (n < 1e6) return `${Math.round(n / 100) / 10} kB`;
  if (n < 1e9) return `${Math.round(n / 1e5) / 10} MB`;
  return `${Math.round(n / 1e8) / 10} GB`;
}

function gomb(szoveg, ikonNev, tett) {
  const g = h('button', { class: 'gomb', type: 'button' }, ikonNev ? ikon(ikonNev, 14) : null, h('span', {}, szoveg));
  g.addEventListener('click', tett);
  return g;
}

async function finderben(ut) {
  const v = await felfed(ut);
  if (!v.ok) ertesit(hibaSzoveg(v, 'Nem található.'));
}

function kepNyit(l) {
  elonezetDoboz({
    cim: l.cim || 'Kép', osztaly: 'elo-kepdoboz',
    tartalom: h('div', { class: 'elo-kep' }, h('img', { src: kepUrl(l.azon), alt: l.cim || '' })),
  });
}

function pinterestNyit(l) {
  const keret = h('iframe', { src: `https://assets.pinterest.com/ext/embed.html?id=${encodeURIComponent(l.azon)}`, title: l.cim || 'Pinterest', loading: 'lazy', referrerpolicy: 'strict-origin-when-cross-origin' });
  elonezetDoboz({
    cim: l.cim || 'Pinterest', osztaly: 'elo-keskeny',
    gombok: [gomb('Megnyitás böngészőben', 'kinyit', () => window.open(l.url, '_blank', 'noopener'))],
    tartalom: h('div', { class: 'elo-keret elo-pinterest' }, keret),
  });
}

const PIN_TABLA = /^(?!\.+\/)[A-Za-z0-9_.-]{1,60}\/(?!\.+$)[A-Za-z0-9_.%-]{1,120}$/;   // csupa pont ("..") nem lehet szakasz

/** Pinterest-TÁBLA előnézete: a hivatalos beágyazó rács (a tábla pinjei), script nélkül. */
function pinterestTablaNyit(l) {
  const keret = h('iframe', { src: `https://assets.pinterest.com/ext/embed.html?grid=${l.azon}/`, title: l.cim || 'Pinterest-tábla', loading: 'lazy', referrerpolicy: 'strict-origin-when-cross-origin' });
  elonezetDoboz({
    cim: l.cim || 'Pinterest-tábla', osztaly: 'elo-keskeny',
    gombok: [gomb('Megnyitás böngészőben', 'kinyit', () => window.open(l.url, '_blank', 'noopener'))],
    tartalom: h('div', { class: 'elo-keret elo-pinterest elo-pinterest-tabla' }, keret),
  });
}

/**
 * A szerver csak azt a fájlt / mappát olvassa fel, ami a LEMEZEN lévő táblán csatolva van — a frissen csatolt elem
 * előnézete előtt ezért a tábla mentése megtörténik (különben a kérés jogosan 403-at kapna).
 */
async function mentveLegyen() {
  if (!window.redstring.mentve()) await window.redstring.azonnalMent();
}

/**
 * Helyi fájl előnézete; `vissza`: ha mappa-listából nyílt, oda visz vissza. Igaz, ha megmutatta (előnézet vagy Finder);
 * `csendes`: hibánál nem szól, csak hamisat ad (a hívó mással próbálkozik).
 */
async function fajlNyit(ut, cim, vissza = null, { csendes = false } = {}) {
  await mentveLegyen();
  const v = await keres(`fajl?${q(ut)}`, { idokorlat: 15000 });
  if (!v.ok) { if (!csendes) ertesit(hibaSzoveg(v, 'A fájl nem olvasható.')); return false; }
  const adat = v.adat || {};
  if (adat.letezik === false) { if (!csendes) ertesit(`A fájl nem található: ${ut}`); return false; }
  let tartalom;
  if (adat.fajta === 'md') tartalom = h('div', { class: 'elo-szoveg' }, mdDom(adat.szoveg || ''));
  else if (adat.fajta === 'szoveg') tartalom = h('pre', { class: 'elo-szoveg nyers' }, adat.szoveg || '');
  else if (adat.fajta === 'kep') tartalom = h('div', { class: 'elo-kep' }, h('img', { src: fajlKepUrl(ut), alt: cim || '' }));
  else { await finderben(ut); return true; } // amit nem tudunk megmutatni, azt a Finder mutatja meg
  elonezetDoboz({
    cim: cim || adat.nev || nevUtbol(ut),
    gombok: [vissza ? gomb('Vissza', 'vissza', vissza) : null, gomb('Megmutatás a Finderben', 'mappa', () => finderben(ut))],
    tartalom,
    megj: adat.csonkolt ? 'A fájl eleje látszik (1 MB); a teljes fájl a Finderből nyitható meg.' : `${ut.replace(/^\/Users\/[^/]+\//, '~/')} · ${meretSzoveg(adat.meret)}`,
  });
  return true;
}

/** Csatolt mappa tartalma listában; `gyoker`: a kártyán csatolt mappa (annál feljebb nem lépünk). */
async function mappaNyit(ut, kartyaId, gyoker = ut) {
  await mentveLegyen();
  const v = await keres(`mappa?${q(ut)}`, { idokorlat: 15000 });
  if (!v.ok) {
    // az 1.x változat MINDEN helyi utat „mappa” linkként mentett, a fájlt is: az ilyen régi link fájlként nyílik meg,
    // és ha úgy sem megy, a Finder mutatja meg (ahogy régen) — hibaüzenet csak akkor jön, ha semmi nem sikerült
    if (ut === gyoker && await fajlNyit(ut, nevUtbol(ut), null, { csendes: true })) return;
    if (ut === gyoker && (await felfed(ut)).ok) return;
    ertesit(hibaSzoveg(v, 'A mappa nem olvasható.'));
    return;
  }
  const adat = v.adat || {};
  const alap = String(adat.ut || ut).replace(/\/+$/, '');
  const sorok = (adat.elemek || []).map((e) => {
    const teljes = `${alap}/${e.nev}`;
    const nyit = h('button', { class: 'ml-nyit', type: 'button', title: e.fajta === 'mappa' ? 'Megnyitás' : 'Előnézet' },
      h('span', { class: 'ml-ikon' }, ikon(e.fajta === 'mappa' ? 'mappa' : 'lap', 14)), h('span', { class: 'ml-nev' }, e.nev),
      h('span', { class: 'ml-meret' }, e.fajta === 'mappa' ? '' : meretSzoveg(e.meret)));
    nyit.addEventListener('click', () => (e.fajta === 'mappa'
      ? mappaNyit(teljes, kartyaId, gyoker)
      : fajlNyit(teljes, e.nev, () => mappaNyit(ut, kartyaId, gyoker))));
    const csatol = kartyaId ? h('button', { class: 'ikon-gomb ml-csatol', type: 'button', title: 'Csatolás a kártyához', 'aria-label': `${e.nev} csatolása a kártyához` }, ikon('plusz', 13)) : null;
    if (csatol) csatol.addEventListener('click', async () => { if (await utCsatol([teljes], kartyaId)) ertesit(`Csatolva: ${e.nev}`); });
    return h('li', { class: `ml-sor ml-${e.fajta}` }, nyit, csatol);
  });
  const szulo = alap.includes('/') ? alap.slice(0, alap.lastIndexOf('/')) || '/' : alap;
  elonezetDoboz({
    cim: alap.replace(/^\/Users\/[^/]+\//, '~/'), osztaly: 'elo-keskeny',
    gombok: [alap !== String(gyoker).replace(/\/+$/, '') ? gomb('Vissza', 'vissza', () => mappaNyit(szulo, kartyaId, gyoker)) : null,
      gomb('Megnyitás a Finderben', 'mappa', () => finderben(alap))],
    tartalom: sorok.length ? h('ul', { class: 'elo-lista' }, ...sorok) : h('p', { class: 'elo-ures' }, 'A mappa üres.'),
    megj: adat.csonkolt ? 'Az első 500 elem látszik.' : `${sorok.length} elem`,
  });
}

/** A link-csempére kattintva: igaz, ha a csatolmány-előnézet kezelte. */
async function csatolmanyNyit(l, kartyaId) {
  if (l.tipus === 'kep' && l.azon) { kepNyit(l); return true; }
  if (l.tipus === 'fajl') { await fajlNyit(l.url, l.cim); return true; }
  if (l.tipus === 'mappa') { await mappaNyit(l.url, kartyaId); return true; }
  if (l.tipus === 'pinterest' && /^[0-9]{1,32}$/.test(l.azon || '')) { pinterestNyit(l); return true; }
  if (l.tipus === 'pinterest-tabla' && PIN_TABLA.test(l.azon || '')) { pinterestTablaNyit(l); return true; }
  return false;
}

// ── bekötés ────────────────────────────────────────────────────────────────

export function csatolmanyInit() {
  A.kampok.csatolmanyNyit = csatolmanyNyit;
  A.kampok.utCsatol = utCsatol;
  A.kampok.tallozhat = tallozhat;
  A.kampok.talloz = talloz;
  window.redstring.ejtes = ejtes;

  // kép a vágólapról: megelőzi a szöveg- és link-beillesztőket
  document.addEventListener('paste', (e) => {
    const kepek = kepFajlok(e.clipboardData);
    if (!kepek.length) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    kepekFel(kepek, celKartya(), egerVagyKozep());
  }, true);

  // fájl a böngészőbe húzva (az appban a Finderből ejtett fájl a hídon jön, útvonallal)
  document.addEventListener('drop', (e) => {
    const fajlok = Array.from((e.dataTransfer && e.dataTransfer.files) || []);
    if (!fajlok.length || !e.target.closest || !e.target.closest('#tabla')) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    const kepek = fajlok.filter((f) => KEP_TIPUS.test(f.type));
    if (kepek.length < fajlok.length) ertesit('Ide csak kép húzható be. Más fájlhoz a Link gombnál add meg az útvonalát (az appban a Finderből ráhúzva is megy).');
    if (!kepek.length) return;
    const k = e.target.closest('.k');
    kepekFel(kepek, k ? k.dataset.id : null, vilagPont(e.clientX, e.clientY));
  }, true);
}
