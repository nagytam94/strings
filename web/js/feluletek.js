// feluletek.js — az eszköztár, az állapotjelző, az értesítés, a helyi menü és a Mentések panel.

import { A, figyel } from './allapot.js';
import * as M from './modell.js';
import { h, ikon, logoJel, $, $$ } from './dom.js';
import { felfed, keres, CSAK_OLVASHATO } from './api.js';
import { ujKartyaItt, kozepPont, tuMod, ugrasJeloltre, nagyitLepes, nagyitasBeallit, mindLatszik } from './tettek.js';

// ── állapotjelző, értesítés, hibalap ───────────────────────────────────────

const ALLAPOT_SZOVEG = { tolt: 'betöltés', mentve: 'mentve', ment: 'mentés…', hiba: 'nincs mentve', olvas: 'csak olvasható' };

let utolsoHiba = '';

export function allapotJelzo(s, uzenet = '') {
  const el = $('#allapot');
  el.dataset.s = s;
  el.textContent = ALLAPOT_SZOVEG[s] || s;
  el.title = uzenet || (s === 'mentve' ? 'Minden változás az adatmappában van (a helyét a Beállítások mutatja)' : s === 'olvas' ? CSAK_OLV_SZOVEG : '');
  // a mentési hiba ne csak a sarokban látsszon: egyszer ki is írjuk (ugyanazt nem ismételjük)
  if (s === 'hiba' && uzenet && uzenet !== utolsoHiba) ertesit(`A mentés nem sikerült: ${uzenet}. Újrapróbálom.`, { ido: 8000 });
  utolsoHiba = s === 'hiba' ? uzenet : '';
}

/** A tartós „csak olvasható” jelzés (a régi háttérprogram a színeket eldobná): addig áll, amíg az app újra nem indul. */
export const CSAK_OLV_SZOVEG = 'Frissült a Strings. A tábla most csak olvasható — lépj ki (⌘Q) és nyisd meg újra, különben a színek elvesznének. (A Terminalban: a Terminal újraindítása után.)';

export function csakOlvashatoJelzes(be) {
  const el = $('#csak-olvashato');
  if (be) el.replaceChildren(h('span', {}, CSAK_OLV_SZOVEG)); else el.replaceChildren();
  el.hidden = !be;
}

let ertOra = null;

export function ertesit(szoveg, { gomb = null, tett = null, ido = 5000 } = {}) {
  const el = $('#ertesites');
  clearTimeout(ertOra);
  const g = gomb ? h('button', { class: 'gomb', type: 'button' }, gomb) : null;
  if (g) g.addEventListener('click', () => { el.hidden = true; if (tett) tett(); });
  el.replaceChildren(h('span', { class: 'ert-szoveg' }, szoveg), ...(g ? [g] : []));
  el.hidden = false;
  ertOra = setTimeout(() => { el.hidden = true; }, ido);
}

export function hibaLap(uzenet, ujraFn) {
  const el = $('#hiba-lap');
  const g = h('button', { class: 'gomb elso', type: 'button' }, 'Újrapróbálom');
  g.addEventListener('click', ujraFn);
  el.replaceChildren(h('div', { class: 'hiba-doboz' }, h('h2', {}, 'A tábla nem tölthető be'), h('p', {}, uzenet), g));
  el.hidden = false;
}

// ── helyi menü ─────────────────────────────────────────────────────────────

export function menuZar() {
  const m = $('#menu');
  if (!m.hidden) { m.hidden = true; m.replaceChildren(); }
}

/** Billentyűk a menüben: fel / le a tételek között, balra / jobbra a színminták között (Esc: kezeles.js, Tab: a böngészőé).
 *  A sima billentyű (Enter, Delete, N, T…) nem jut a táblához (az Enter ne nevezzen át, a Delete ne töröljön a kijelölt elemen).
 *  A ⌘ / Ctrl-os kombináció (⌘Z, ⌘A, nagyítás…) bezárja a menüt és eljut a táblához, mint menü nélkül (a menü nem nyelje le). */
function menuBillentyu(e) {
  if (e.key === 'Escape' || e.key === 'Tab') return;
  if ((e.metaKey || e.ctrlKey) && !['Meta', 'Control', 'Shift', 'Alt'].includes(e.key)) { menuZar(); return; }
  e.stopPropagation();
  const nyil = { ArrowDown: 1, ArrowUp: -1, ArrowRight: 1, ArrowLeft: -1 }[e.key];
  if (!nyil) return;
  const sor = e.target.closest && e.target.closest('.menu-szinek');
  const vizszintes = e.key === 'ArrowLeft' || e.key === 'ArrowRight';
  if (vizszintes && !sor) return;
  e.preventDefault();
  // függőlegesen a színsor egyetlen állomás (a kijelölt, különben az első minta)
  const lista = vizszintes ? Array.from(sor.querySelectorAll('button'))
    : Array.from($('#menu').children).map((n) => (n.classList.contains('menu-szinek') ? (n.querySelector('[aria-checked="true"]') || n.querySelector('button')) : n))
      .filter((n) => n.matches('button:not(:disabled)'));
  const akt = vizszintes ? e.target : (sor ? (sor.querySelector('[aria-checked="true"]') || sor.querySelector('button')) : e.target);
  const i = lista.indexOf(akt);
  const kovetkezo = lista[i < 0 ? (nyil > 0 ? 0 : lista.length - 1) : (i + nyil + lista.length) % lista.length];
  if (kovetkezo) kovetkezo.focus();
}

/** tetelek: [{cimke, ikon?, pipa?, veszely?, letiltva?, tett}] | {szinek: [{kulcs, nev, pipa, tett}]} | {elvalaszto: true} */
export function menuNyit(x, y, tetelek) {
  const m = $('#menu');
  m.replaceChildren(...tetelek.map((t) => {
    if (t.elvalaszto) return h('div', { class: 'menu-elv', role: 'separator' });
    if (t.megjegyzes) return h('div', { class: 'menu-megj', role: 'note' }, t.megjegyzes);
    if (t.szinek) { // kis kerek színminták egy sorban; a kulcs csak a zárt készletből jön (a hívó adja), a név a title / aria-label
      return h('div', { class: 'menu-szinek', role: 'group', 'aria-label': 'Szín' }, t.szinek.map((s) => {
        const b = h('button', { class: 'menu-szin', type: 'button', role: 'menuitemradio', 'data-szin': s.kulcs, 'aria-checked': s.pipa ? 'true' : 'false',
          title: s.nev, 'aria-label': `Szín: ${s.nev}` });
        b.addEventListener('click', () => { menuZar(); s.tett(); });
        return b;
      }));
    }
    const g = h('button', { class: `menu-tetel${t.veszely ? ' veszely' : ''}`, type: 'button', role: 'menuitem', disabled: t.letiltva ? true : null, title: t.cim || null },
      h('span', { class: 'menu-ikon' }, t.pipa ? '✓' : (t.ikon ? ikon(t.ikon, 14) : null)), h('span', {}, t.cimke));
    if (t.tett) g.addEventListener('click', () => { menuZar(); t.tett(); });
    return g;
  }));
  m.hidden = false;
  m.onkeydown = menuBillentyu;
  const elso = m.querySelector('button:not(:disabled)');   // billentyűvel azonnal vezérelhető
  if (elso) elso.focus({ preventScroll: true });
  const r = m.getBoundingClientRect();
  m.style.left = `${Math.max(8, Math.min(x, window.innerWidth - r.width - 8))}px`;
  m.style.top = `${Math.max(8, Math.min(y, window.innerHeight - r.height - 8))}px`;
}

// ── Mentések panel ─────────────────────────────────────────────────────────

const idoForma = new Intl.DateTimeFormat('hu-HU', { dateStyle: 'medium', timeStyle: 'short' });

async function mentesekNyit(mento) {
  const panel = $('#mentesek-panel');
  const zar = h('button', { class: 'ikon-gomb', type: 'button', title: 'Bezárás', 'aria-label': 'Bezárás' }, ikon('x', 14));
  zar.addEventListener('click', () => { panel.hidden = true; });
  const lista = h('div', { class: 'panel-lista' }, h('p', { class: 'panel-ures' }, 'betöltés…'));
  panel.replaceChildren(
    h('div', { class: 'panel-fej' }, h('h2', { class: 'panel-cim' }, 'Mentések'), zar),
    h('p', { class: 'panel-leiras' }, 'A tábla magától ment. Itt egy korábbi állapot tölthető vissza — a mostaniról előbb mentés készül, és a visszatöltés ⌘Z-vel visszavonható.'),
    lista,
  );
  $('#beallitasok-panel').hidden = true;
  panel.hidden = false;
  let mentesek;
  try { mentesek = await mento.mentesek(); } catch (hiba) {
    lista.replaceChildren(h('p', { class: 'panel-ures' }, hiba.message));
    return;
  }
  if (!mentesek.length) {
    lista.replaceChildren(h('p', { class: 'panel-ures' }, 'Még nincs korábbi mentés. Az első néhány perc munka után jelenik meg.'));
    return;
  }
  lista.replaceChildren(...mentesek.map((mt) => {
    const g = h('button', { class: 'gomb', type: 'button' }, 'Visszatöltés');
    let biztos = false;
    g.addEventListener('click', async () => {
      if (!biztos) { biztos = true; g.textContent = 'Biztos? Visszatöltöm'; g.classList.add('elso'); return; }
      g.disabled = true;
      try {
        await mento.visszaallit(mt.id);
        panel.hidden = true;
        ertesit('Visszatöltve. ⌘Z-vel visszavonható.');
      } catch (hiba) { ertesit(hiba.message); g.disabled = false; }
    });
    return h('div', { class: 'mentes' },
      h('div', { class: 'mentes-adat' },
        h('div', { class: 'mentes-ido' }, idoForma.format(new Date(mt.ido * 1000))),
        h('div', { class: 'mentes-al' }, `${mt.kartyak} kártya · ${mt.tuk} tű · ${mt.madzagok} madzag`)),
      g);
  }));
}

async function exportal(mento) {
  try {
    const er = await mento.exportal();
    const rovid = er.ut.replace(/^\/Users\/[^/]+\//, '~/');
    const kimaradt = (er.kihagyott || []).length ? ` · ${er.kihagyott.length} kapcsolat kimaradt (azonos kártyán belüli)` : '';
    ertesit(`Exportálva: ${rovid}${kimaradt}`, { gomb: 'Megmutat', tett: () => felfed(er.ut), ido: 9000 });
  } catch (hiba) { ertesit(hiba.message); }
}

// ── súgó ───────────────────────────────────────────────────────────────────

const SUGO = [
  ['Ötletek', [
    ['Dupla kattintás az üres táblán · N', 'új kártya'],
    ['Kattintás a szövegre', 'szerkesztés'],
    ['Enter · Tab · ⇧Tab', 'új alpont · beljebb · kijjebb'],
    ['Backspace az alpont elején', 'összevonás az előzővel'],
    ['Esc · ⌘Enter', 'kilépés a szerkesztésből'],
  ]],
  ['Tű és madzag', [
    ['T, aztán kattintás', 'új tű (a fő téma jele)'],
    ['Húzás a tűfejből, a kártya aljáról vagy az alpont szélső pöttyéből', 'piros madzag; üres helyre ejtve új, odakötött kártya'],
    ['Jobb kattintás a tűn', 'méret: fő téma · téma · jelző; szín (8 közül); rögzítés'],
    ['Jobb kattintás a madzagon', 'címke, jelleg (kapcsolat · feltevés · ellentmond), szín, törlés'],
  ]],
  ['Rendezés', [
    ['Húzás a kártyán · a tű címkéjén', 'áthelyezés'],
    ['Az alpont pöttyét húzva a kártyán belül', 'átrendezés'],
    ['Az alpont pöttyét a kártyán kívülre húzva', 'gyerek-kártya, ágon a szülőhöz kötve'],
    ['Az alpont pöttyét MÁSIK kártyára húzva', 'az alpont átköltözik (az alpontjaival és az ágával együtt)'],
    ['Jobb kattintás a gyerek-kártyán', 'visszahúzás a szülő kártyába'],
    ['Jobb kattintás a kijelölt kártyákon', 'keret (csoport) köréjük · új tábla belőlük'],
    ['A keret fejlécét húzva', 'a keret a benne lévő kártyákkal és tűkkel együtt mozog'],
    ['Dupla kattintás a keret fejlécén', 'a csoport átnevezése'],
    ['⇧ + húzás az üres táblán', 'több elem kijelölése'],
    ['Delete', 'a kijelöltek törlése'],
  ]],
  ['Keresés és kutatás', [
    ['⌘F', 'keresés a táblán — Enter / ⇧Enter lépked a találatok közt, Esc bezár'],
    ['F (egy kijelölt kártyán vagy tűn)', 'fókusz: csak ő és a hozzá kötöttek látszanak teljes erővel; Esc kilép'],
    ['Jobb kattintás a kártyán vagy alponton → Kutasd ki', 'egy ügynök kikutatja; az eredmény javaslat-kártyaként érkezik, amit elfogadsz vagy elvetsz'],
  ]],
  ['Csatolás', [
    ['Jobb kattintás a linken', 'megnyitás · frissítés (cím, kép) · levétel'],
    ['Link gomb · ⌘V a táblán', 'YouTube, Drive, Pinterest, weblap, fájl vagy mappa'],
    ['Kép beillesztése vagy ráhúzása', 'a kép a táblára kerül (másolat a RedString mappában)'],
    ['Jobb kattintás a kártyán', 'jelölés: kutatást igényel; csatolás'],
  ]],
  ['Nézet', [
    ['Görgő · csippentés · ⌘+ / ⌘−', 'nagyítás (az egér alá)'],
    ['Húzás az üres táblán · Shift + görgő', 'pásztázás'],
    ['⌘0 · ⇧1', '100% · minden látszik'],
    ['⌘Z · ⇧⌘Z', 'visszavonás · újra'],
    ['?', 'ez a súgó'],
  ]],
];

export function sugoValt(nyit = $('#sugo-panel').hidden) {
  const panel = $('#sugo-panel');
  if (!nyit) { panel.hidden = true; return; }
  $('#mentesek-panel').hidden = true;
  $('#beallitasok-panel').hidden = true;
  const zar = h('button', { class: 'ikon-gomb', type: 'button', title: 'Bezárás (Esc)', 'aria-label': 'Bezárás' }, ikon('x', 14));
  zar.addEventListener('click', () => sugoValt(false));
  panel.replaceChildren(
    h('div', { class: 'panel-fej' }, h('h2', { class: 'panel-cim' }, 'Mozdulatok és billentyűk'), zar),
    ...SUGO.map(([cim, sorok]) => h('section', { class: 'sugo-resz' },
      h('h3', { class: 'sugo-cim' }, cim),
      h('dl', { class: 'sugo-lista' }, ...sorok.flatMap(([mit, mire]) => [h('dt', {}, mit), h('dd', {}, mire)])))),
  );
  panel.hidden = false;
}

// ── táblák közti váltás ────────────────────────────────────────────────────

/** A beírt névből tábla-azonosító: ékezet nélkül, kisbetű, kötőjel (a szerver szabálya: [a-z0-9][a-z0-9-]{0,39}). */
export function tablaNevbol(cim) {
  const s = String(cim || '').normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40).replace(/-+$/g, '');
  return s;
}

function tablaraValt(nev, cim = null) {
  const u = new URL(window.location.href);
  if (nev === 'fo') u.searchParams.delete('t'); else u.searchParams.set('t', nev);
  if (cim) u.searchParams.set('cim', cim); else u.searchParams.delete('cim');
  window.location.href = u.toString();
}

function ujTablaKer(x, y, letezok) {
  for (const regi of document.querySelectorAll('.link-ker')) regi.remove();
  const be = h('input', { type: 'text', placeholder: 'Az új tábla neve', 'aria-label': 'Az új tábla neve', maxlength: '60' });
  const g = h('button', { class: 'gomb elso', type: 'button' }, 'Létrehoz');
  const doboz = h('div', { class: 'link-ker' }, be, g);
  const kuld = () => {
    const cim = be.value.trim();
    const nev = tablaNevbol(cim);
    if (!nev) { be.classList.add('rossz'); be.focus(); return; }
    doboz.remove();
    if (letezok.has(nev)) { tablaraValt(nev); return; } // van már ilyen: odaváltunk
    tablaraValt(nev, cim.slice(0, 60));
  };
  be.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.key === 'Enter') { e.preventDefault(); kuld(); } else if (e.key === 'Escape') doboz.remove();
  });
  g.addEventListener('click', kuld);
  doboz.style.left = `${Math.max(8, Math.min(x, window.innerWidth - 356))}px`;
  doboz.style.top = `${y}px`;
  document.body.append(doboz);
  be.focus();
}

/** Rövid szöveg bekérése az (x, y) képernyőpontnál: a beírt (levágott szélű) szöveget adja; null, ha üres vagy megszakították. */
export function szovegKer(x, y, { helykitolto = '', ertek = '', gomb = 'Rendben', max = 120 } = {}) {
  return new Promise((kesz) => {
    for (const regi of document.querySelectorAll('.link-ker')) regi.remove();
    const be = h('input', { type: 'text', placeholder: helykitolto, 'aria-label': helykitolto, maxlength: String(max) });
    be.value = ertek;
    const g = h('button', { class: 'gomb elso', type: 'button' }, gomb);
    const doboz = h('div', { class: 'link-ker' }, be, g);
    let lezarva = false;
    const kint = (e) => { if (!doboz.contains(e.target)) zar(null); };
    function zar(v) {
      if (lezarva) return;
      lezarva = true;
      document.removeEventListener('pointerdown', kint, true);
      doboz.remove();
      kesz(v);
    }
    be.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'Enter') { e.preventDefault(); zar(be.value.trim() || null); } else if (e.key === 'Escape') zar(null);
    });
    g.addEventListener('click', () => zar(be.value.trim() || null));
    doboz.addEventListener('pointerdown', (e) => e.stopPropagation());
    doboz.style.left = `${Math.max(8, Math.min(x, window.innerWidth - 356))}px`;
    doboz.style.top = `${Math.max(8, Math.min(y, window.innerHeight - 60))}px`;
    document.body.append(doboz);
    setTimeout(() => { if (!lezarva) document.addEventListener('pointerdown', kint, true); }, 0);
    be.focus();
    be.select();
  });
}

/** Új tábla a megadott elemekből (másolat): nevet kér, létrehozza, és felajánlja a megnyitását. Az eredeti tábla nem változik. */
async function tablaKijeloltekbol(mento, idk, x, y) {
  const kartyaDb = idk.filter((id) => M.kartyaKeres(A.doc, id)).length;
  if (!kartyaDb) { ertesit('Előbb jelölj ki legalább egy kártyát.'); return; }
  // az új tábla fájlját is a háttérprogram írná: a régi a színeket eldobná, ezért csak olvasható módban (és a válasz előtt) nem készül
  if ((await mento.kepessegVar(4000)) !== 'van') { ertesit(`${CSAK_OLVASHATO} Új tábla most nem készíthető.`, { ido: 9000 }); return; }
  const cim = await szovegKer(x, y, { helykitolto: 'Az új tábla neve', gomb: 'Létrehoz', max: 60 });
  if (!cim) return;
  const nev = tablaNevbol(cim);
  if (!nev) { ertesit('Ebből a névből nem lesz tábla: betű vagy szám kell bele.'); return; }
  const uj = M.kijeloltbolTabla(A.doc, idk, cim);
  const v = await keres(`tabla/${nev}`, { method: 'PUT', body: { tabla: uj, elozo: null } });
  if (v.ok) {
    ertesit(`Elkészült az új tábla: „${cim}” (${uj.kartyak.length} kártya).`,
      { gomb: 'Megnyitás', tett: async () => { if (await mentveValthat(mento)) tablaraValt(nev); }, ido: 10000 });
    return;
  }
  ertesit(v.status === 409 ? `Már van „${cim}” nevű tábla — adj neki más nevet.` : 'Az új táblát nem sikerült létrehozni.', { ido: 7000 });
}

/** Váltás előtt a mostani tábla a lemezre kerül; ha ez nem sikerül, NEM váltunk (a váltás eldobná a nem mentett munkát). */
async function mentveValthat(mento) {
  if (await mento.ment({ kenyszer: true })) return true;
  if (mento.kepesseg() === 'nincs') { ertesit('A tábla csak olvasható, a nem mentett változtatások nem maradnak meg. Váltás előtt lépj ki (⌘Q) és nyisd meg újra az appot.', { ido: 8000 }); return false; }
  ertesit('A mostani táblát nem sikerült elmenteni, ezért nem váltottam át. Próbáld újra, ha a mentés rendben van.', { ido: 8000 });
  return false;
}

async function tablaMenu(mento) {
  const gomb = $('#tabla-cim');
  const r = gomb.getBoundingClientRect();
  const v = await keres('tablak');
  const lista = v.ok && v.adat && Array.isArray(v.adat.tablak) ? v.adat.tablak : [];
  const tetelek = lista.filter((t) => !t.hiba).map((t) => ({
    cimke: t.cim || t.nev,
    pipa: t.nev === A.nev,
    tett: async () => { if (t.nev !== A.nev && await mentveValthat(mento)) tablaraValt(t.nev); },
  }));
  if (tetelek.length) tetelek.push({ elvalaszto: true });
  tetelek.push({ cimke: 'Új tábla…', ikon: 'plusz', tett: async () => { if (await mentveValthat(mento)) ujTablaKer(r.left, r.bottom + 6, new Set(lista.map((t) => t.nev))); } });
  menuNyit(r.left, r.bottom + 6, tetelek);
}

// ── eszköztár ──────────────────────────────────────────────────────────────

function frissit() {
  const doc = A.doc;
  if (!doc) return;
  const db = M.jeloltek(doc, 'kutatas').length;
  $('#g-kutatas').hidden = db === 0;
  $('#kutatas-db').textContent = String(db);
  $('#g-vissza').disabled = A.vissza.length === 0 && A.szerkElotte === null;
  $('#g-ujra').disabled = A.ujra.length === 0;
  $('#g-tu').setAttribute('aria-pressed', A.mod === 'tu' ? 'true' : 'false');
  $('#tabla').classList.toggle('tu-mod', A.mod === 'tu');
  const cim = $('#tabla-cim');
  if (cim.textContent !== (doc.cim || '')) cim.textContent = doc.cim || '';
}

function zoomFrissit() {
  $('#g-szaz').textContent = `${Math.round(A.nezet.z * 100)}%`;
}

export function feluletInit({ mento }) {
  for (const el of $$('[data-ikon]')) el.append(ikon(el.dataset.ikon, 15));
  $('#logo').append(logoJel(22));

  let lepcso = 0;
  $('#g-kartya').addEventListener('click', () => {
    const v = kozepPont();
    ujKartyaItt(v.x - M.ALAP_SZEL / 2 + lepcso * 26, v.y - 90 + lepcso * 26);
    lepcso = (lepcso + 1) % 6;
  });
  $('#g-tu').addEventListener('click', () => tuMod());
  $('#g-vissza').addEventListener('click', () => window.redstring.visszavon());
  $('#g-ujra').addEventListener('click', () => window.redstring.ujra());
  $('#g-kutatas').addEventListener('click', () => ugrasJeloltre('kutatas'));
  $('#g-mentesek').addEventListener('click', () => mentesekNyit(mento));
  $('#g-export').addEventListener('click', () => exportal(mento));
  $('#g-kicsi').addEventListener('click', () => nagyitLepes(0.8));
  $('#g-nagy').addEventListener('click', () => nagyitLepes(1.25));
  $('#g-szaz').addEventListener('click', () => nagyitasBeallit(1));
  $('#g-mind').addEventListener('click', mindLatszik);
  $('#g-sugo').addEventListener('click', () => sugoValt());
  $('#tabla-cim').addEventListener('click', () => tablaMenu(mento));
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !$('#sugo-panel').hidden) { e.preventDefault(); sugoValt(false); }
  });

  document.addEventListener('pointerdown', (e) => {
    if (!e.target.closest || !e.target.closest('#menu')) menuZar();
  }, true);
  window.addEventListener('blur', menuZar);

  A.kampok.menuNyit = menuNyit;
  A.kampok.menuZar = menuZar;
  A.kampok.ertesit = ertesit;
  A.kampok.sugoValt = sugoValt;
  A.kampok.szovegKer = szovegKer;
  A.kampok.tablaKijeloltekbol = (idk, x, y) => tablaKijeloltekbol(mento, idk, x, y);
  figyel('doc', frissit);
  figyel('kijeloles', frissit);
  figyel('nezet', zoomFrissit);
}
