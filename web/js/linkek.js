// linkek.js — link csatolása kártyához, előnézet (YouTube, Drive), mappa megnyitása; beillesztés és ejtés a táblára.

import { A, valtoztat } from './allapot.js';
import * as M from './modell.js';
import { h, ikon, $ } from './dom.js';
import { linkAdat, felfed } from './api.js';
import { retegek, vilagPont } from './rajz.js';
import { bevitelben } from './szerkeszto.js';
import { ujKartyaItt, egerVagyKozep, kozepPont } from './tettek.js';
import { ertesit } from './feluletek.js';

const URL_MINTA = /^https?:\/\/\S+$/i;
const HELYI_MINTA = /^(~\/|\/|file:\/\/)\S/;

const ALAP_CIM = { youtube: 'YouTube-videó', 'drive-fajl': 'Drive-fájl', 'drive-mappa': 'Drive-mappa', 'google-doc': 'Google-dokumentum', pinterest: 'Pinterest', 'pinterest-tabla': 'Pinterest-tábla' };
const DOC_CIM = { document: 'Google-dokumentum', spreadsheets: 'Google-táblázat', presentation: 'Google-bemutató', forms: 'Google-űrlap' };

/** A csempe címe, ha a szerver nem tudott címet adni: a fajta neve, mappánál a mappa neve, weblapnál a hoszt. */
function alapCim(url, adat) {
  if (adat.tipus === 'mappa' || adat.tipus === 'fajl') return String(adat.azon || url).replace(/\/+$/, '').split('/').pop() || '/';
  if (adat.tipus === 'google-doc') return DOC_CIM[String(adat.azon || '').split(':')[0]] || ALAP_CIM['google-doc'];
  if (ALAP_CIM[adat.tipus]) return ALAP_CIM[adat.tipus];
  try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return url; }
}

export function linkObj(url, adat) {
  const helyi = adat.tipus === 'mappa' || adat.tipus === 'fajl';
  const l = { id: M.ujId('l-'), url: helyi && adat.azon ? adat.azon : url, tipus: adat.tipus };
  l.cim = M.vag(adat.cim || alapCim(url, adat), 300);
  if (adat.kep && /^https:\/\//.test(adat.kep)) l.kep = adat.kep;
  if (adat.azon && adat.tipus !== 'fajl') l.azon = M.vag(adat.azon, 300);
  return l;
}

/** Kész link-objektum a kártyára (ismétlés és a kártyánkénti határ szűrve). A link azonosítóját adja, vagy nullt. */
export function linkHozzaad(kartyaId, uj, { visszavonhato = true } = {}) {
  let tele = false;
  const id = valtoztat((d) => {
    const k = M.kartyaKeres(d, kartyaId);
    if (!k) return null;
    if (!Array.isArray(k.linkek)) k.linkek = [];
    if (k.linkek.some((l) => l.url === uj.url)) return null;
    if (k.linkek.length >= M.MAX_LINK) { tele = true; return null; } // a szerver határa: fölötte a mentés megakadna
    k.linkek.push(uj);
    return uj.id;
  }, { visszavonhato });
  if (tele) ertesit(`Egy kártyára legfeljebb ${M.MAX_LINK} link csatolható.`);
  return id;
}

/**
 * A link adatainak frissítése a szerverről (fajta, cím, kép) — pl. a korábban sima linkként csatolt Pinterest-tábla
 * képes csempét kap. A link azonosítója és a helye marad. Igaz, ha változott.
 */
export async function linkFrissit(kartyaId, linkId) {
  const k = M.kartyaKeres(A.doc, kartyaId);
  const regi = k && (k.linkek || []).find((x) => x.id === linkId);
  if (!regi || regi.tipus === 'kep') return false; // a táblára tett képnek nincs mit frissíteni
  let adat;
  try { adat = await linkAdat(regi.url); } catch (hiba) { ertesit(hiba.message); return false; }
  const uj = { ...linkObj(regi.url, adat), id: regi.id };
  if (JSON.stringify(uj) === JSON.stringify(regi)) { ertesit('A link adatai nem változtak.'); return false; }
  valtoztat((d) => {
    const kk = M.kartyaKeres(d, kartyaId);
    const i = kk ? (kk.linkek || []).findIndex((x) => x.id === linkId) : -1;
    if (i >= 0) kk.linkek[i] = uj;
  });
  return true;
}

/** Link (vagy helyi mappa) csatolása egy kártyához; a szerver ismeri fel a fajtáját és adja a címet. */
export async function linkCsatol(kartyaId, url) {
  let adat;
  try { adat = await linkAdat(url); } catch (hiba) { ertesit(hiba.message); return null; }
  return linkHozzaad(kartyaId, linkObj(url, adat));
}

/** Új kártya egy linkből: a címe a link címe. */
export async function ujKartyaLinkkel(url, x, y) {
  let adat;
  try { adat = await linkAdat(url); } catch (hiba) { ertesit(hiba.message); return null; }
  const id = ujKartyaItt(x, y, { cim: adat.cim && adat.tipus !== 'web' ? adat.cim : '' }, { szerkeszt: false });
  if (!id) return null;
  valtoztat((d) => { M.kartyaKeres(d, id).linkek.push(linkObj(url, adat)); }, { visszavonhato: false });
  return id;
}

/** Kis beviteli ablak: URL vagy mappa útvonala. `kartyaId` nélkül a linkből ÚJ kártya lesz a nézet közepén. */
export function linkKer(kartyaId, x, y) {
  for (const regi of document.querySelectorAll('.link-ker')) regi.remove();
  const be = h('input', { type: 'text', placeholder: 'Link (YouTube, Drive, Pinterest, weblap) · /fájl vagy /mappa útvonala', 'aria-label': 'Link, fájl vagy mappa', spellcheck: 'false' });
  const g = h('button', { class: 'gomb elso', type: 'button' }, 'Csatol');
  const tall = A.kampok.tallozhat && A.kampok.tallozhat() ? h('button', { class: 'gomb', type: 'button', title: 'Fájl vagy mappa kiválasztása' }, 'Tallóz…') : null;
  const doboz = h('div', { class: `link-ker${tall ? ' tallozos' : ''}` }, be, tall, g);
  const zar = () => doboz.remove();
  if (tall) tall.addEventListener('click', () => { zar(); A.kampok.talloz(kartyaId); });
  const kuld = async () => {
    const ertek = be.value.trim();
    if (!URL_MINTA.test(ertek) && !HELYI_MINTA.test(ertek)) { be.classList.add('rossz'); be.focus(); return; }
    zar();
    if (HELYI_MINTA.test(ertek) && !/^file:/i.test(ertek) && A.kampok.utCsatol) { await A.kampok.utCsatol([ertek], kartyaId); return; } // kép → másolat, más → hivatkozás
    if (kartyaId) { await linkCsatol(kartyaId, ertek); return; }
    const v = kozepPont();
    await ujKartyaLinkkel(ertek, v.x - M.ALAP_SZEL / 2, v.y - 60);
  };
  be.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.key === 'Enter') kuld();
    else if (e.key === 'Escape') zar();
  });
  be.addEventListener('input', () => be.classList.remove('rossz'));
  g.addEventListener('click', kuld);
  doboz.addEventListener('pointerdown', (e) => e.stopPropagation());
  document.body.append(doboz);
  doboz.style.left = `${Math.max(8, Math.min(x, window.innerWidth - 348))}px`;
  doboz.style.top = `${Math.max(8, Math.min(y, window.innerHeight - 60))}px`;
  setTimeout(() => document.addEventListener('pointerdown', function kint(e) {
    if (doboz.contains(e.target)) return;
    document.removeEventListener('pointerdown', kint, true);
    zar();
  }, true), 0);
  be.focus();
}

// ── előnézet ───────────────────────────────────────────────────────────────

export function elonezetZar() {
  const el = $('#elonezet');
  el.hidden = true;
  el.replaceChildren(); // a lejátszás is leáll
}

/** Általános előnézet-doboz: fejléc (cím, gombok, bezárás) + tartalom + megjegyzés. */
export function elonezetDoboz({ cim, tartalom, osztaly = '', gombok = [], megj = null }) {
  const el = $('#elonezet');
  const zar = h('button', { class: 'ikon-gomb', type: 'button', title: 'Bezárás (Esc)', 'aria-label': 'Bezárás' }, ikon('x', 14));
  zar.addEventListener('click', elonezetZar);
  el.replaceChildren(h('div', { class: `elo-doboz${osztaly ? ` ${osztaly}` : ''}`, role: 'dialog', 'aria-label': 'Előnézet' },
    h('div', { class: 'elo-fej' }, h('span', { class: 'elo-cim' }, cim || ''), ...gombok.filter(Boolean), zar),
    tartalom,
    megj ? h('p', { class: 'elo-megj' }, megj) : null));
  el.hidden = false;
}

function kulsoMegnyit(url) {
  if (URL_MINTA.test(url)) window.open(url, '_blank', 'noopener');
}

async function megnyit(l, kartyaId = null) {
  if (A.kampok.csatolmanyNyit && await A.kampok.csatolmanyNyit(l, kartyaId)) return;
  if (l.tipus === 'mappa') {
    const v = await felfed(l.url);
    if (!v.ok) ertesit((v.adat && v.adat.hiba) || 'A mappa nem található.');
    return;
  }
  let adat = null;
  if (l.tipus !== 'web') { try { adat = await linkAdat(l.url); } catch { adat = null; } }
  if (!adat || !adat.beagyaz || !/^https:\/\//.test(adat.beagyaz)) { kulsoMegnyit(l.url); return; }
  const el = $('#elonezet');
  const zar = h('button', { class: 'ikon-gomb', type: 'button', title: 'Bezárás (Esc)', 'aria-label': 'Bezárás' }, ikon('x', 14));
  zar.addEventListener('click', elonezetZar);
  const kint = h('button', { class: 'gomb', type: 'button' }, ikon('kinyit', 14), h('span', {}, 'Megnyitás böngészőben'));
  kint.addEventListener('click', () => kulsoMegnyit(l.url));
  const keret = h('iframe', {
    src: adat.beagyaz, title: l.cim || 'Előnézet', loading: 'lazy', allowfullscreen: true,
    allow: 'autoplay; encrypted-media; picture-in-picture; fullscreen', referrerpolicy: 'strict-origin-when-cross-origin',
  });
  el.replaceChildren(h('div', { class: 'elo-doboz', role: 'dialog', 'aria-label': 'Előnézet' },
    h('div', { class: 'elo-fej' }, h('span', { class: 'elo-cim' }, l.cim || l.url), kint, zar),
    h('div', { class: `elo-keret elo-${l.tipus}` }, keret),
    h('p', { class: 'elo-megj' }, 'Ha az előnézet üres vagy bejelentkezést kér, a „Megnyitás böngészőben” mindig működik (privát Drive-fájl csak ott látszik).')));
  el.hidden = false;
}

// ── bekötés ────────────────────────────────────────────────────────────────

function elsoUrl(szoveg) {
  for (const sor of String(szoveg || '').split(/\r?\n/)) {
    const s = sor.trim();
    if (s && !s.startsWith('#')) return URL_MINTA.test(s) ? s : null;
  }
  return null;
}

export function linkInit() {
  const { tabla } = retegek();
  A.kampok.linkCsatol = linkCsatol;
  A.kampok.linkKer = linkKer;
  A.kampok.linkFrissit = linkFrissit;

  // az eszköztár Link gombja: ha pontosan egy kártya van kijelölve, ahhoz csatol; különben új kártya lesz a linkből
  $('#g-link').addEventListener('click', (e) => {
    const kijelolt = Array.from(A.kijelolt).filter((id) => M.kartyaKeres(A.doc, id));
    const r = e.currentTarget.getBoundingClientRect();
    linkKer(kijelolt.length === 1 ? kijelolt[0] : null, r.left, r.bottom + 8);
  });

  tabla.addEventListener('click', (e) => {
    if (!e.target.closest) return;
    const csempe = e.target.closest('.l');
    if (!csempe) return;
    const kId = csempe.closest('.k').dataset.id;
    const lId = csempe.dataset.link;
    if (e.target.closest('.l-x')) {
      valtoztat((d) => { const k = M.kartyaKeres(d, kId); k.linkek = k.linkek.filter((l) => l.id !== lId); });
      return;
    }
    const k = M.kartyaKeres(A.doc, kId);
    const l = k && (k.linkek || []).find((x) => x.id === lId);
    if (l) megnyit(l, kId);
  });
  tabla.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' || !e.target.classList || !e.target.classList.contains('l')) return;
    e.preventDefault();
    e.target.click();
  });

  $('#elonezet').addEventListener('pointerdown', (e) => { if (e.target.id === 'elonezet') elonezetZar(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('#elonezet').hidden) { e.preventDefault(); elonezetZar(); } }, true);

  // beillesztés a táblára (nem szövegmezőbe): linkből vagy szövegből új kártya az egérnél
  document.addEventListener('paste', (e) => {
    if (bevitelben()) return;
    const nyers = ((e.clipboardData || window.clipboardData).getData('text/plain') || '').trim();
    if (!nyers) return;
    e.preventDefault();
    const v = egerVagyKozep();
    const x = v.x - M.ALAP_SZEL / 2;
    const y = v.y - 22;
    if (URL_MINTA.test(nyers)) { ujKartyaLinkkel(nyers, x, y); return; }
    const sorok = nyers.split(/\r?\n/).map((s) => s.trim().replace(/^[-•*–]\s+/, '')).filter((s) => s !== '');
    if (!sorok.length) return;
    ujKartyaItt(x, y, { cim: sorok[0], pontok: sorok.slice(1, 200).map((s) => ({ szoveg: s })) }, { szerkeszt: false }); // a hosszakat a modell vágja
  });

  // link ejtése a böngészőből: kártyára → csatolás, üres helyre → új kártya
  tabla.addEventListener('dragover', (e) => { e.preventDefault(); if (e.dataTransfer) e.dataTransfer.dropEffect = 'copy'; });
  tabla.addEventListener('drop', (e) => {
    e.preventDefault();
    if (!e.dataTransfer) return;
    const url = elsoUrl(e.dataTransfer.getData('text/uri-list')) || elsoUrl(e.dataTransfer.getData('text/plain'));
    if (!url) return;
    const k = e.target.closest ? e.target.closest('.k') : null;
    if (k) { linkCsatol(k.dataset.id, url); return; }
    const v = vilagPont(e.clientX, e.clientY);
    ujKartyaLinkkel(url, v.x - M.ALAP_SZEL / 2, v.y - 22);
  });
}
