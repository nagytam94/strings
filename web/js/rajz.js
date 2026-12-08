// rajz.js — a tábla megjelenítése: kártyák és tűk DOM-ban, madzagok SVG-ben, egy közös világ-transzform alatt.
// A rajzoló azonosító szerint egyeztet: csak azt építi újra, ami változott, és megőrzi a szövegkurzort.

import { A, jelez } from './allapot.js';
import { h, sv, ikon, $ } from './dom.js';
import * as M from './modell.js';
import * as G from './geometria.js';
import { apiUrl } from './api.js';

const RACS = 24;
const RACS_MIN_Z = 0.5;          // ennél erősebb kicsinyítésnél a rács nem látszik
const RACS_PONT = 2.8;           // a pötty átmérője (képernyő-képpont), a nagyítástól független
const RACS_PONT_MAX = 12000;     // ennél több pötty nem fér a képre: minden n-edik rácspont marad (a festés költsége a pöttyszámmal nő)
let tabla; let vilag; let racs; let racsUt; let kartyaReteg; let madzagReteg; let tuReteg; let keretReteg;
const keretElek = new Map();    // id → { el, lenyomat } — a keretek (csoportok)
const kartyaElek = new Map();   // id → { el, lenyomat }
const tuElek = new Map();       // id → { el, lenyomat }
const madzagElek = new Map();   // id → { g, … }
let meretFigyelo = null;
let madzagKeres = 0;

export function rajzInit(tablaEl) {
  tabla = tablaEl;
  vilag = $('#vilag', tabla);
  // A pöttyrács vektor (SVG), nem vászon: a vászon (gyorsított 2D-kontextus) külön kompozit réteg, a rá átfedéssel kerülő világot
  // a WebKit 1× raszterből skálázta — a szöveg nagyításkor életlen maradt (0.3.0.6). A pontok helyét a vektor-rajzolás adja
  // tört képponttal is, tehát a rács továbbra sem csúszik el a kártyáktól (a CSS-háttér rácsközét a motor egész képpontra kerekítené).
  racsUt = sv('path', { fill: 'none', 'stroke-linecap': 'round' });
  racs = sv('svg', { class: 'racs', 'aria-hidden': 'true' }, racsUt);
  tabla.insertBefore(racs, vilag);
  if (typeof ResizeObserver !== 'undefined') new ResizeObserver(() => racsRajzol()).observe(tabla);
  else window.addEventListener('resize', () => racsRajzol());
  kartyaReteg = $('#kartyak', tabla);
  madzagReteg = $('#madzagok', tabla);
  tuReteg = $('#tuk', tabla);
  keretReteg = $('#csoportok', tabla);
  if (typeof ResizeObserver !== 'undefined') meretFigyelo = new ResizeObserver(() => madzagUtemez());
}

export const retegek = () => ({ tabla, vilag, kartyaReteg, madzagReteg, tuReteg });
export const kartyaEl = (id) => (kartyaElek.get(id) || {}).el || null;
export const tuEl = (id) => (tuElek.get(id) || {}).el || null;
export const keretEl = (id) => (keretElek.get(id) || {}).el || null;
export const madzagEl = (id) => (madzagElek.get(id) || {}).g || null;
export const pontEl = (kartyaId, pontId) => {
  const el = kartyaEl(kartyaId);
  return el ? el.querySelector(`.p[data-id="${pontId}"]`) : null;
};

/** A kártya mért mérete világ-egységben (a transzform nem torzítja: offset-méretek). */
export function kartyaMeret(k) {
  const el = kartyaEl(k.id);
  return el ? { sz: el.offsetWidth, m: el.offsetHeight } : { sz: k.szel || M.ALAP_SZEL, m: M.becsultMagassag(k) };
}

// ── nézet ──────────────────────────────────────────────────────────────────

export function nezetAlkalmaz(mozgasban = false) {
  const { z } = A.nezet;
  // állóképnél egész képernyő-képpontra igazítunk (sima kijelzőn 1, Retinán 0,5 px) — mozgás közben nem: a kerekítés rángatna
  const dpr = Math.max(1, Math.round(window.devicePixelRatio || 1));
  const kerek = (n) => (mozgasban === true ? n : Math.round(n * dpr) / dpr);
  const tx = kerek(A.nezet.tx);
  const ty = kerek(A.nezet.ty);
  vilag.style.transform = `translate(${tx}px, ${ty}px) scale(${z})`;
  tabla.classList.toggle('tavoli', z < RACS_MIN_Z);
  racsRajzol({ tx, ty, z });
}

// ── pöttyrács ──────────────────────────────────────────────────────────────
// Soronként egy vonal, szaggatása „0 köz” és kerek vonalvég: a nulla hosszú szakaszból pötty lesz. A pötty a világ
// rácspontján ül (tx + (i + ½) · RACS · z); a köz tört képpont is lehet, a mérete a képernyőn állandó.
// Sűrű képen (kicsinyítés, nagy ablak) csak minden fok-adik rácspont rajzolódik, hogy a pöttyszám ≤ RACS_PONT_MAX maradjon: a
// WKWebView-ban a ~25 ezer pötty +3…+6 ms a képkockán (2560×1440, kártyákkal, z = 0,5), a ≤ 12 ezer ~+2 ms alatt van; a gyakori
// ~1440×900-as ablakon z = 0,5-nél is 9 ezer pötty van, ott nem ritkul semmi. A megmaradó pöttyök
// ugyanazon a világ-rácson ülnek (a kártyákhoz igazodnak), csak ritkábbak. (Az SVG `<pattern>`-t a WebKit a csempe egész
// képpontjára kerekíti, mint a CSS-hátteret — kimérve, elvetve.)
let racsAllas = null;            // az utoljára kirajzolt nézet (átméretezéskor ebből rajzol újra)

export function racsRajzol(allas = racsAllas) {
  if (!racs || !allas) return;
  racsAllas = allas;
  const { tx, ty, z } = allas;
  const sz = tabla.clientWidth;
  const m = tabla.clientHeight;
  if (!(z >= RACS_MIN_Z) || !sz || !m) { racsUt.setAttribute('d', ''); return; }   // erős kicsinyítésnél a rács eltűnik
  const koz = RACS * z;
  const fok = Math.max(1, Math.ceil(Math.sqrt((sz / koz) * (m / koz) / RACS_PONT_MAX)));   // minden fok-adik rácspont
  const lep = koz * fok;
  const x0 = tx + koz / 2 + (Math.floor((-tx - koz / 2) / lep) - 1) * lep;                 // az első pötty a bal szélen kívül
  const j0 = Math.floor((-ty - koz / 2) / lep) - 1;
  const jn = Math.ceil((m - ty) / lep) + 1;
  const veg = sz + lep;
  let d = '';
  for (let j = j0; j <= jn; j++) d += `M${x0} ${ty + koz / 2 + j * lep}H${veg}`;
  racsUt.setAttribute('d', d);
  racsUt.setAttribute('stroke-dasharray', `0 ${lep}`);
  racsUt.setAttribute('stroke-width', String(RACS_PONT));
}

/** A most kirajzolt pöttyök száma (a teljesítmény-próba mérőszáma: a költség a pöttyszámmal arányos). */
export function racsPontSzam() {
  if (!racsAllas || !(racsAllas.z >= RACS_MIN_Z)) return 0;
  const lep = parseFloat((racsUt.getAttribute('stroke-dasharray') || '0 0').split(' ')[1]) || 1;
  return ((racsUt.getAttribute('d') || '').match(/M/g) || []).length * Math.ceil(tabla.clientWidth / lep);
}

// A nézet sima mozgatása: a hívó a CÉLT adja meg, a képkockák időfüggően közelítenek hozzá (gyors indulás, lágy megérkezés).
// Ha közben más állítja a nézetet (húzás, csippentés), az nyer: a mozgás magától abbamarad.
const MOZGAS_TAU = 70;   // ms; a hátralévő út ~95%-a 3 × ennyi idő alatt megvan
let mozgas = null;       // { cel, utolso, ido }

const lassitva = () => typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

/** A nézet, ahová a futó mozgás tart (ha nincs mozgás: a mostani). Az egymásra halmozott lépések ebből számolnak. */
export const nezetCel = () => (mozgas && A.nezet === mozgas.utolso ? mozgas.cel : A.nezet);
export const nezetMozog = () => !!(mozgas && A.nezet === mozgas.utolso);

/** A futó mozgás megállítása ott, ahol tart (amit a szem lát, az marad a kéz alatt). */
export function nezetMegall() {
  if (!mozgas) return;
  const sajat = A.nezet === mozgas.utolso;
  mozgas = null;
  if (sajat) { nezetAlkalmaz(); jelez('nezet'); }
}

export function nezetMozgat(cel, { azonnal = false } = {}) {
  if (azonnal || lassitva()) { mozgas = null; A.nezet = cel; nezetAlkalmaz(); jelez('nezet'); return; }
  if (mozgas && A.nezet === mozgas.utolso) { mozgas.cel = cel; return; }
  const mz = { cel, utolso: A.nezet, ido: null };
  mozgas = mz;
  const lep = (most) => {
    if (mozgas !== mz) return;
    if (A.nezet !== mz.utolso) { mozgas = null; return; }   // más állította a nézetet: az nyer
    const dt = mz.ido === null ? 16 : Math.min(50, Math.max(1, most - mz.ido));
    mz.ido = most;
    const { nezet, kesz } = G.nezetKozelit(A.nezet, mz.cel, dt, MOZGAS_TAU);
    A.nezet = nezet;
    mz.utolso = nezet;
    if (kesz) mozgas = null;
    nezetAlkalmaz(!kesz);
    jelez('nezet');
    if (!kesz) requestAnimationFrame(lep);
  };
  requestAnimationFrame(lep);
}

export const tablaMeret = () => ({ sz: tabla.clientWidth, m: tabla.clientHeight });

/** Képernyőpont (clientX/Y) → világpont. */
export function vilagPont(clientX, clientY) {
  const r = tabla.getBoundingClientRect();
  return G.vilagba(A.nezet, clientX - r.left, clientY - r.top);
}

// ── kártya ─────────────────────────────────────────────────────────────────

function jelGombok(doc, aktivak) {
  return (doc.jelolesek || []).map((j) => h('button', {
    class: `jel${(aktivak || []).includes(j.id) ? ' aktiv' : ''}`, type: 'button', 'data-jeloles': j.id, title: j.nev, 'aria-label': j.nev,
    'aria-pressed': (aktivak || []).includes(j.id) ? 'true' : 'false',
  }, j.id === 'kutatas' ? ikon('nagyito', 12) : (j.jel || j.nev.slice(0, 1))));
}

const LINK_IKON = { youtube: 'lejatsz', 'drive-fajl': 'lap', 'drive-mappa': 'mappa', 'google-doc': 'lap', mappa: 'mappa', web: 'link', fajl: 'lap', kep: 'lap', pinterest: 'tu', 'pinterest-tabla': 'tu' };
const LINK_FAJTA = { youtube: 'YouTube', 'drive-fajl': 'Drive-fájl', 'drive-mappa': 'Drive-mappa', 'google-doc': 'Google-dokumentum', mappa: 'Mappa', web: 'Link', fajl: 'Fájl', kep: 'Kép', pinterest: 'Pinterest', 'pinterest-tabla': 'Pinterest-tábla' };
const KEP_AZON = /^[0-9a-f]{16}\.(png|jpg|gif|webp)$/;
const KEP_KITERJ = /\.(png|jpe?g|gif|webp)$/i;
const tablaQ = () => encodeURIComponent(A.nev);
const rovidUt = (ut) => String(ut).replace(/^\/Users\/[^/]+\//, '~/');

function hoszt(url) {
  try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return ''; }
}

function linkCsempe(l) {
  const levesz = () => h('button', { class: 'l-x', type: 'button', title: 'Levétel a kártyáról', 'aria-label': 'Levétel a kártyáról' }, ikon('x', 10));
  if (l.tipus === 'kep' && KEP_AZON.test(l.azon || '')) { // a táblára tett kép: nagy bélyegkép (a másolat a képtárban van)
    return h('div', { class: 'l l-kepes', 'data-link': l.id, role: 'button', tabindex: '0', title: l.cim || 'Kép' },
      h('img', { class: 'l-nagykep', src: apiUrl(`tabla/${tablaQ()}/csatolmany/${l.azon}`), alt: l.cim || '', loading: 'lazy', draggable: 'false' }),
      levesz());
  }
  let kepSrc = null;
  if (l.kep && /^https:\/\//.test(l.kep)) kepSrc = l.kep;
  else if (l.tipus === 'fajl' && KEP_KITERJ.test(l.url)) kepSrc = apiUrl(`fajl/nyers?tabla=${tablaQ()}&ut=${encodeURIComponent(l.url)}`);
  const kep = kepSrc
    ? h('img', { class: 'l-kep', src: kepSrc, alt: '', loading: 'lazy', referrerpolicy: 'no-referrer', draggable: 'false' })
    : null;
  const helyi = l.tipus === 'mappa' || l.tipus === 'fajl';
  const al = helyi ? rovidUt(l.url) : [LINK_FAJTA[l.tipus] || 'Link', hoszt(l.url)].filter(Boolean).join(' · ');
  return h('div', { class: `l l-${l.tipus}`, 'data-link': l.id, role: 'button', tabindex: '0', title: l.url },
    h('span', { class: `l-balo${kep ? ' van-kep' : ''}` }, kep, h('span', { class: 'l-ikon' }, ikon(LINK_IKON[l.tipus] || 'link', 14))),
    h('span', { class: 'l-szoveg' }, h('span', { class: 'l-cim' }, l.cim || l.url), h('span', { class: 'l-al' }, al)),
    h('button', { class: 'l-x', type: 'button', title: 'Link levétele', 'aria-label': 'Link levétele' }, ikon('x', 10)));
}

function kartyaLenyomat(doc, k, agak) {
  const gyerekek = k.pontok.map((p) => agak.pontbol.get(`${k.id}/${p.id}`) || '').join(',');
  return JSON.stringify([{ ...k, x: 0, y: 0 }, gyerekek, agak.gyerek.has(k.id), doc.jelolesek]);
}

function kartyaEpit(doc, k, agak) {
  const jelolt = (k.jelolesek || []).length > 0;
  // a gyerekeket a `h` kapja (az kiszűri az üreset) — az `el.append(null)` a „null” szót írná a kártyára
  return h('div', { class: `k${jelolt ? ' jelolt' : ''}${k.uj ? ' uj' : ''}${k.javaslat ? ' javaslat' : ''}${k.rogzitett ? ' rogzitett' : ''}${agak.gyerek.has(k.id) ? ' gyerek' : ''}`, 'data-id': k.id },
    h('div', { class: 'k-tu', 'data-veg': 'kartya', title: 'Innen húzva: madzag' }),
    k.uj ? h('div', { class: 'k-ujjel' }, `ÚJ${k.forras ? ` · ${k.forras}` : ''}`) : null,
    h('div', { class: 'k-fej' },
      h('div', { class: 'k-cim szov', 'data-mezo': 'cim', 'data-ures': 'Ötlet…', spellcheck: 'false' }, k.cim),
      k.rogzitett ? h('span', { class: 'k-lakat', title: 'Rögzítve' }, ikon('lakat', 12)) : null,
      jelGombok(doc, k.jelolesek)),
    h('div', { class: 'k-pontok' }, k.pontok.map((p) => {
      const gyerek = agak.pontbol.get(`${k.id}/${p.id}`);
      const pj = (p.jelolesek || []).length > 0;
      return h('div', { class: `p${pj ? ' jelolt' : ''}${gyerek ? ' kihuzott' : ''}`, 'data-id': p.id, 'data-szint': p.szint },
        h('span', { class: 'p-kotes bal', 'data-veg': 'pont', 'data-oldal': 'bal' }),
        h('span', { class: 'p-potty', title: gyerek ? 'Gyerek-kártyája van' : 'Húzd a kártyán kívülre: gyerek-kártya lesz belőle' }, gyerek ? ikon('ag', 11) : null),
        h('div', { class: 'p-szoveg szov', 'data-mezo': 'pont', 'data-ures': 'alpont', spellcheck: 'false' }, p.szoveg),
        jelGombok(doc, p.jelolesek),
        h('span', { class: 'p-kotes jobb', 'data-veg': 'pont', 'data-oldal': 'jobb' }));
    })),
    (k.linkek || []).length ? h('div', { class: 'k-linkek' }, k.linkek.map(linkCsempe)) : null,
    // kutatásból született javaslat: a felhasználó dönt — elfogadja (rendes kártya lesz) vagy elveti (törlődik, visszavonható)
    k.javaslat ? h('div', { class: 'k-javaslat' },
      h('button', { class: 'gomb elso jv-ok', type: 'button', title: 'A javaslat rendes kártya lesz' }, 'Elfogadom'),
      h('button', { class: 'gomb jv-nem', type: 'button', title: 'A javaslat törlődik (visszavonható)' }, 'Elvetem')) : null,
    h('div', { class: 'k-alja', 'data-veg': 'kartya', title: 'Innen húzva: madzag' }),
    h('div', { class: 'k-meret', title: 'Húzd: szélesség' }),
  );
}

function helyez(el, k) {
  el.style.left = `${k.x}px`;
  el.style.top = `${k.y}px`;
  if (k.szel) el.style.width = `${k.szel}px`;
}

// ── szövegkurzor megőrzése újraépítéskor ───────────────────────────────────

export function kurzorHely(el) {
  const sel = window.getSelection();
  if (!sel || !sel.rangeCount || !el.contains(sel.anchorNode)) return el.textContent.length;
  const r = document.createRange();
  r.selectNodeContents(el);
  r.setEnd(sel.anchorNode, sel.anchorOffset);
  return r.toString().length;
}

export function kurzorBeallit(el, hely) {
  const sel = window.getSelection();
  const r = document.createRange();
  const szoveg = el.firstChild && el.firstChild.nodeType === 3 ? el.firstChild : null;
  if (!szoveg) { r.selectNodeContents(el); r.collapse(true); } else {
    const h2 = hely === 'vege' ? szoveg.length : Math.max(0, Math.min(Number(hely) || 0, szoveg.length));
    r.setStart(szoveg, h2); r.collapse(true);
  }
  sel.removeAllRanges();
  sel.addRange(r);
}

function szerkeszthetove(el) {
  el.contentEditable = 'plaintext-only';
  if (el.contentEditable !== 'plaintext-only') el.contentEditable = 'true';
}

function aktivMezo() {
  const a = document.activeElement;
  if (!a || !a.classList || !a.classList.contains('szov') || !a.isContentEditable) return null;
  const kartya = a.closest('.k');
  const tu = a.closest('.t');
  const sor = a.closest('.p');
  return { el: a, kartya: kartya ? kartya.dataset.id : null, tu: tu ? tu.dataset.id : null, pont: sor ? sor.dataset.id : null, mezo: a.dataset.mezo, hely: kurzorHely(a) };
}

/** Fókusz egy szövegmezőre: mezo = 'cim' | pont-azonosító (kártyán), illetve 'tucimke' (tűn). */
export function fokusz(elemId, mezo, hely = 'vege') {
  let el = null;
  const k = kartyaEl(elemId);
  if (k) el = mezo === 'cim' ? k.querySelector('.k-cim') : k.querySelector(`.p[data-id="${mezo}"] .p-szoveg`);
  else { const t = tuEl(elemId); if (t) el = t.querySelector('.t-cimke'); }
  if (!el) return false;
  szerkeszthetove(el);
  el.focus({ preventScroll: true });
  kurzorBeallit(el, hely);
  return true;
}

export { szerkeszthetove };

// ── tű ─────────────────────────────────────────────────────────────────────

function tuEpit(t) {
  const meret = M.tuMeret(t);
  return h('div', { class: `t${t.rogzitett ? ' rogzitett' : ''}${meret === 'tema' ? '' : ` ${meret}`}`, 'data-id': t.id, 'data-szin': M.tuSzin(t) === 'piros' ? null : M.tuSzin(t) },
    h('div', { class: 't-fej', 'data-veg': 'tu', title: 'Innen húzva: madzag · a címkénél fogva mozgatható' }),
    h('div', { class: 't-cimke szov', 'data-mezo': 'tucimke', 'data-ures': 'tű', spellcheck: 'false', title: 'Húzd: a tű áthelyezése · kattints: átnevezés' }, t.cimke || ''));
}

// ── keret (csoport) ────────────────────────────────────────────────────────

function keretEpit(c) {
  return h('div', { class: 'cs', 'data-id': c.id, 'data-keret': c.id },
    h('div', { class: `cs-fej${c.cim ? '' : ' nevtelen'}`, title: 'Húzd: a keret a benne lévőkkel együtt mozog · dupla kattintás: átnevezés' }, c.cim || 'csoport'),
    h('div', { class: 'cs-meret', title: 'Húzd: a keret mérete' }));
}

export function keretHelyez(el, c) {
  Object.assign(el.style, { left: `${c.x}px`, top: `${c.y}px`, width: `${c.sz}px`, height: `${c.m}px` });
}

// ── madzag ─────────────────────────────────────────────────────────────────

function madzagEpit(m) {
  const ag = m.fajta === 'ag';
  const g = sv('g', { class: `m${ag ? ' ag' : ''}`, 'data-id': m.id });
  const arny = sv('path', { class: 'm-arny' });
  const vonal = sv('path', { class: 'm-vonal' });
  const feny = ag ? null : sv('path', { class: 'm-feny' });
  const fogo = sv('path', { class: 'm-fogo' });
  const csA = sv('circle', { class: 'm-csomo', r: ag ? 2.4 : 3.4 });
  const csB = sv('circle', { class: 'm-csomo', r: ag ? 2.4 : 3.4 });
  // A felirat mögötti, vászonszínű szegély KÜLÖN elem (m-halo), nem a felirat saját körvonala: a WebKit a paint-order: stroke-ot
  // betűnként festi, így minden betű szegélye a szomszéd betűbe harapott. A szegély-elem kitöltése is vászonszín, ezért az átfedés nem látszik.
  const cimkeHalo = sv('text', { class: 'm-halo m-halo-cimke', 'aria-hidden': 'true' });
  const cimke = sv('text', { class: 'm-cimke' });
  const ujjelHalo = ag ? null : sv('text', { class: 'm-halo m-halo-uj', 'aria-hidden': 'true' });
  const ujjel = ag ? null : sv('text', { class: 'm-uj' });   // „ÚJ · forrás”: parancs / ügynök kötötte, amíg hozzá nem nyúlnak
  // a jelleg jele a madzag közepén (feltevés: ?, ellentmond: ≠) — az ágnak nincs
  const jel = ag ? null : sv('g', { class: 'm-jel' }, sv('circle', { r: 8 }), sv('text', { 'text-anchor': 'middle', dy: '0.36em' }));
  g.append(arny, vonal, ...(feny ? [feny] : []), fogo, csA, csB, ...(jel ? [jel] : []), cimkeHalo, cimke, ...(ujjel ? [ujjelHalo, ujjel] : []));
  return { g, arny, vonal, feny, fogo, csA, csB, cimke, cimkeHalo, jel, ujjel, ujjelHalo };
}

function kozep(doc, v) {
  if (v.tu) { const t = M.tuKeres(doc, v.tu); return t ? { x: t.x, y: t.y } : null; }
  const k = M.kartyaKeres(doc, v.kartya);
  if (!k) return null;
  const m = kartyaMeret(k);
  return { x: k.x + m.sz / 2, y: k.y + m.m / 2 };
}

/** A végpont helye a világban; a kártya azon szélén, amelyik a másik vég felé néz (pont: bal / jobb · kártya: fent / lent). */
export function vegpontHely(doc, v, masik = null) {
  if (v.tu) { const t = M.tuKeres(doc, v.tu); return t ? { x: t.x, y: t.y } : null; }
  const k = M.kartyaKeres(doc, v.kartya);
  const el = kartyaEl(v.kartya);
  if (!k || !el) return null;
  const sz = el.offsetWidth;
  const kartyan = () => G.kartyaHorgony({ x: k.x, y: k.y, sz, m: el.offsetHeight }, masik);
  if (!v.pont) return kartyan();
  const sor = el.querySelector(`.p[data-id="${v.pont}"]`);
  if (!sor) return kartyan();
  const balra = masik ? masik.x < k.x + sz / 2 : false;
  return { x: balra ? k.x : k.x + sz, y: k.y + sor.offsetTop + sor.offsetHeight / 2 };
}

export function madzagFrissit() {
  const doc = A.doc;
  if (!doc) return;
  for (const m of doc.madzagok) {
    const rec = madzagElek.get(m.id);
    if (!rec) continue;
    const ka = kozep(doc, m.a);
    const kb = kozep(doc, m.b);
    const pa = ka && kb ? vegpontHely(doc, m.a, kb) : null;
    const pb = ka && kb ? vegpontHely(doc, m.b, ka) : null;
    if (!pa || !pb) { rec.g.style.display = 'none'; continue; }
    rec.g.style.display = '';
    const ut = G.madzagUt(pa, pb, m.fajta || 'madzag');
    for (const p of [rec.arny, rec.vonal, rec.feny, rec.fogo]) if (p) p.setAttribute('d', ut.d);
    rec.csA.setAttribute('cx', pa.x); rec.csA.setAttribute('cy', pa.y);
    rec.csB.setAttribute('cx', pb.x); rec.csB.setAttribute('cy', pb.y);
    // a szín kulcsa a zárt készletből jön (modell.js); az `alap` (se saját, se tűtől örökölt szín) nem kap attribútumot: a mai piros kinézet
    const sz = M.madzagSzin(doc, m);
    const szKulcs = sz && sz.forras !== 'alap' ? sz.szin : null;
    if (rec.g.getAttribute('data-szin') !== szKulcs) { if (szKulcs) rec.g.setAttribute('data-szin', szKulcs); else rec.g.removeAttribute('data-szin'); }
    const jelleg = M.madzagJelleg(m);
    rec.g.classList.toggle('j-felteves', jelleg === 'felteves');
    rec.g.classList.toggle('j-ellentmond', jelleg === 'ellentmond');
    if (rec.jel) {
      rec.jel.setAttribute('transform', `translate(${Math.round(ut.kozep.x * 10) / 10} ${Math.round(ut.kozep.y * 10) / 10})`);
      const betu = jelleg === 'felteves' ? '?' : jelleg === 'ellentmond' ? '≠' : '';
      if (rec.jel.lastChild.textContent !== betu) rec.jel.lastChild.textContent = betu;
    }
    const cimkeY = ut.kozep.y - (jelleg === 'kapcsolat' ? 7 : 15);
    for (const t of [rec.cimkeHalo, rec.cimke]) {
      t.setAttribute('x', ut.kozep.x); t.setAttribute('y', cimkeY);
      if (t.textContent !== (m.cimke || '')) t.textContent = m.cimke || '';
    }
    if (rec.ujjel) {
      const uj = m.uj ? `ÚJ${m.forras ? ` · ${m.forras}` : ''}` : '';
      const ujY = ut.kozep.y + (jelleg === 'kapcsolat' ? 14 : 22);
      for (const t of [rec.ujjelHalo, rec.ujjel]) {
        t.setAttribute('x', ut.kozep.x); t.setAttribute('y', ujY);
        if (t.textContent !== uj) t.textContent = uj;
      }
    }
    rec.hely = ut.kozep;
  }
}

/** A madzag felezőpontja a világban (a címke-szerkesztő ide kerül). */
export const madzagKozep = (id) => (madzagElek.get(id) || {}).hely || null;

export function madzagUtemez() {
  if (madzagKeres) return;
  madzagKeres = requestAnimationFrame(() => { madzagKeres = 0; madzagFrissit(); });
}

// ── egyeztetés ─────────────────────────────────────────────────────────────

function agTerkep(doc) {
  const pontbol = new Map();
  const gyerek = new Set();
  for (const m of doc.madzagok) {
    if (m.fajta !== 'ag') continue;
    pontbol.set(`${m.a.kartya}/${m.a.pont}`, m.b.kartya);
    gyerek.add(m.b.kartya);
  }
  return { pontbol, gyerek };
}

function egyeztet(lista, terkep, reteg, epit, lenyomatFn, helyezFn) {
  const elok = new Set();
  for (const elem of lista) {
    elok.add(elem.id);
    const lenyomat = lenyomatFn(elem);
    let rec = terkep.get(elem.id);
    if (!rec) {
      rec = { el: epit(elem), lenyomat };
      terkep.set(elem.id, rec);
      reteg.append(rec.el);
      if (meretFigyelo && reteg === kartyaReteg) meretFigyelo.observe(rec.el);
    } else if (rec.lenyomat !== lenyomat) {
      const uj = epit(elem);
      if (meretFigyelo && reteg === kartyaReteg) { meretFigyelo.unobserve(rec.el); meretFigyelo.observe(uj); }
      rec.el.replaceWith(uj);
      rec.el = uj;
      rec.lenyomat = lenyomat;
    }
    helyezFn(rec.el, elem);
  }
  for (const [id, rec] of terkep) {
    if (elok.has(id)) continue;
    if (meretFigyelo && reteg === kartyaReteg) meretFigyelo.unobserve(rec.el);
    rec.el.remove();
    terkep.delete(id);
  }
}

/** A gépelés közben a DOM az igazság: a kártya lenyomatát a táblához igazítja, hogy ne építse újra. */
export function lenyomatFrissit(id) {
  const doc = A.doc;
  const k = M.kartyaKeres(doc, id);
  const rec = kartyaElek.get(id);
  if (k && rec) { rec.lenyomat = kartyaLenyomat(doc, k, agTerkep(doc)); return; }
  const t = M.tuKeres(doc, id);
  const trec = tuElek.get(id);
  if (t && trec) trec.lenyomat = JSON.stringify({ ...t, x: 0, y: 0 });
}

export function kijelolesRajzol() {
  for (const [id, rec] of kartyaElek) rec.el.classList.toggle('kij', A.kijelolt.has(id));
  for (const [id, rec] of tuElek) rec.el.classList.toggle('kij', A.kijelolt.has(id));
  for (const [id, rec] of madzagElek) rec.g.classList.toggle('kij', A.kijelolt.has(id));
  for (const [id, rec] of keretElek) rec.el.classList.toggle('kij', A.kijelolt.has(id));
}

/** A teljes tábla kirajzolása / egyeztetése. A szerkesztett mező és a kurzor megmarad. */
export function rajzol() {
  const doc = A.doc;
  if (!doc) return;
  const aktiv = aktivMezo();
  const agak = agTerkep(doc);
  A.ujrarajzol = true;
  try {
    if (keretReteg) egyeztet(doc.keretek || [], keretElek, keretReteg, keretEpit, (c) => c.cim || '', keretHelyez);
    egyeztet(doc.kartyak, kartyaElek, kartyaReteg, (k) => kartyaEpit(doc, k, agak), (k) => kartyaLenyomat(doc, k, agak), helyez);
    egyeztet(doc.tuk, tuElek, tuReteg, tuEpit, (t) => JSON.stringify({ ...t, x: 0, y: 0 }), (el, t) => { el.style.left = `${t.x}px`; el.style.top = `${t.y}px`; });
    const elok = new Set();
    for (const m of doc.madzagok) {
      elok.add(m.id);
      const rec = madzagElek.get(m.id);
      if (!rec || rec.fajta !== (m.fajta || 'madzag')) {
        if (rec) rec.g.remove();
        const uj = madzagEpit(m);
        uj.fajta = m.fajta || 'madzag';
        madzagElek.set(m.id, uj);
        madzagReteg.append(uj.g);
      }
    }
    for (const [id, rec] of madzagElek) if (!elok.has(id)) { rec.g.remove(); madzagElek.delete(id); }
    // a rajzolási sorrend a tábla sorrendje (a később létrehozott / felhozott kártya van felül)
    doc.kartyak.forEach((k, i) => { const el = kartyaEl(k.id); if (el) el.style.zIndex = String(i + 1); });
    if (aktiv && !document.body.contains(aktiv.el)) {
      if (aktiv.kartya) fokusz(aktiv.kartya, aktiv.mezo === 'cim' ? 'cim' : aktiv.pont, aktiv.hely);
      else if (aktiv.tu) fokusz(aktiv.tu, 'tucimke', aktiv.hely);
    }
  } finally {
    A.ujrarajzol = false;
  }
  kijelolesRajzol();
  tabla.classList.toggle('ures', doc.kartyak.length === 0 && doc.tuk.length === 0);
  tabla.classList.toggle('tele', doc.kartyak.length >= 3);
  madzagFrissit();
}
