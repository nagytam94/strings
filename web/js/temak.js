// temak.js — a kinézet-választó logikája: a változatok jegyzéke, a mentett választás (localStorage tükör), a mód feloldása
// (világos / sötét / rendszer szerint) és az attribútumok a <html>-en. A színeket a temak.css adja (attribútum-szelektorok).
// A tema-elo.js (klasszikus szkript) ugyanezeket a kulcsokat használja az első kirajzolás előtt.

export const KULCS = 'strings.kinezet';

export const KINEZETEK = [
  { id: 'papir', nev: 'Papír', motto: 'Meleg és domború — az alap', csakVilagos: true },
  { id: 'lime', nev: 'Lime', motto: 'Nagy sarkok, lime kiemelő' },
  { id: 'tegla', nev: 'Tégla', motto: 'Beton és narancs, sík felület' },
  { id: 'zsalya', nev: 'Zsálya', motto: 'Krémes és puha, vonalak nélkül' },
  { id: 'riport', nev: 'Riport', motto: 'Hideg és sűrű, adat-betűvel' },
];
export const MODOK = [
  { id: 'vilagos', nev: 'Világos' },
  { id: 'sotet', nev: 'Sötét' },
  { id: 'rendszer', nev: 'Rendszer szerint' },
];

const ALAP = { kinezet: 'papir', mod: 'rendszer' };
const kinezetId = (k) => KINEZETEK.some((x) => x.id === k);
const modId = (m) => MODOK.some((x) => x.id === m);

/** Érvényes `{kinezet, mod}`: ami nem érvényes, az alapra esik vissza. */
export function ervenyes(kinezet, mod) {
  return { kinezet: kinezetId(kinezet) ? kinezet : ALAP.kinezet, mod: modId(mod) ? mod : ALAP.mod };
}

/** A tényleges mód: a Papír mindig világos; „rendszer” esetén a böngésző sötét-kérése dönt (`sotetKerdez` beadható a teszthez). */
export function modFeloldas(kinezet, mod, sotetKerdez = () => !!(window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches)) {
  if (kinezet === 'papir') return 'vilagos';
  if (mod === 'sotet') return 'sotet';
  if (mod === 'vilagos') return 'vilagos';
  return sotetKerdez() ? 'sotet' : 'vilagos';
}

export function mentettBetolt(tar = window.localStorage) {
  try {
    const o = JSON.parse(tar.getItem(KULCS) || 'null');
    return ervenyes(o && o.kinezet, o && o.mod);
  } catch {
    return { ...ALAP };
  }
}

export function mentettIr(kinezet, mod, tar = window.localStorage) {
  try { tar.setItem(KULCS, JSON.stringify(ervenyes(kinezet, mod))); } catch { /* nincs tároló: a szerver-beállítás marad */ }
}

let aktualis = { ...ALAP };
let utolsoHatter = '';

/** Az app (Swift héj) ablak-hátterét a vászon színére állítja, és megjegyzi a következő indulásra — így sötét kinézetnél
 *  az első kirajzolás előtt nem villan fel világos háttér. Böngészőben (nincs híd) nem csinál semmit. */
function hatterKuld() {
  const hid = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.redstring;
  if (!hid) return;
  window.requestAnimationFrame(() => {
    const m = /rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(window.getComputedStyle(document.body).backgroundColor || '');
    if (!m) return;
    const hex = `#${[m[1], m[2], m[3]].map((x) => Number(x).toString(16).padStart(2, '0')).join('').toUpperCase()}`;
    if (hex === utolsoHatter) return;
    utolsoHatter = hex;
    Promise.resolve(hid.postMessage({ tett: 'hatter', szin: hex })).catch(() => {});
  });
}

/** Felveszi a kinézetet a <html>-en (data-kinezet, data-mod) — a tényleges módot adja vissza. */
export function alkalmaz(kinezet, mod, gyoker = document.documentElement) {
  const v = ervenyes(kinezet, mod);
  aktualis = v;
  const tenyleges = modFeloldas(v.kinezet, v.mod);
  gyoker.setAttribute('data-kinezet', v.kinezet);
  gyoker.setAttribute('data-mod', tenyleges);
  if (gyoker === document.documentElement) hatterKuld();
  return tenyleges;
}

export const mostani = () => ({ ...aktualis });

/** A rendszer világos/sötét váltására újraszámolja a módot („rendszer szerint” esetén). */
export function rendszerFigyel() {
  if (!window.matchMedia) return;
  const mq = window.matchMedia('(prefers-color-scheme: dark)');
  const fn = () => { if (aktualis.mod === 'rendszer') alkalmaz(aktualis.kinezet, aktualis.mod); };
  if (mq.addEventListener) mq.addEventListener('change', fn); else if (mq.addListener) mq.addListener(fn);
}
