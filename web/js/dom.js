// dom.js — elem-építők és ikonok. Felhasználói szöveg CSAK szövegcsomópontként kerül a DOM-ba (nincs innerHTML).

const SVG_NS = 'http://www.w3.org/2000/svg';

function feltolt(el, attrs, gyerekek) {
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    el.setAttribute(k, v === true ? '' : String(v));
  }
  for (const gy of gyerekek.flat()) {
    if (gy === null || gy === undefined || gy === false || gy === '') continue;
    el.append(typeof gy === 'string' || typeof gy === 'number' ? document.createTextNode(String(gy)) : gy);
  }
  return el;
}

export const h = (tag, attrs, ...gyerekek) => feltolt(document.createElement(tag), attrs, gyerekek);
export const sv = (tag, attrs, ...gyerekek) => feltolt(document.createElementNS(SVG_NS, tag), attrs, gyerekek);
export const $ = (sel, gyoker = document) => gyoker.querySelector(sel);
export const $$ = (sel, gyoker = document) => Array.from(gyoker.querySelectorAll(sel));

// 16-os rács, egy vonalvastagság, currentColor — egységes ikon-szabály.
const UTAK = {
  nagyito: ['M7 12.2A5.2 5.2 0 1 0 7 1.8a5.2 5.2 0 0 0 0 10.4Z', 'M10.9 10.9 14.2 14.2'],
  plusz: ['M8 3v10', 'M3 8h10'],
  tu: ['M8 9.2V14.5', 'M8 9.2a3.6 3.6 0 1 0 0-7.2 3.6 3.6 0 0 0 0 7.2Z'],
  vissza: ['M5.5 3 2.5 6l3 3', 'M2.5 6H9a4.5 4.5 0 0 1 0 9H6'],
  ujra: ['M10.5 3l3 3-3 3', 'M13.5 6H7a4.5 4.5 0 0 0 0 9h3'],
  ora: ['M8 14.2A6.2 6.2 0 1 0 8 1.8a6.2 6.2 0 0 0 0 12.4Z', 'M8 4.6V8l2.4 1.6'],
  kivisz: ['M8 10.2V2', 'M5 4.8 8 2l3 2.8', 'M3 9.5v3.2c0 .7.6 1.3 1.3 1.3h7.4c.7 0 1.3-.6 1.3-1.3V9.5'],
  mind: ['M2.5 6V3.5a1 1 0 0 1 1-1H6', 'M10 2.5h2.5a1 1 0 0 1 1 1V6', 'M13.5 10v2.5a1 1 0 0 1-1 1H10', 'M6 13.5H3.5a1 1 0 0 1-1-1V10'],
  link: ['M6.8 9.2a3 3 0 0 0 4.3 0l2.2-2.2a3 3 0 0 0-4.3-4.3L8 3.7', 'M9.2 6.8a3 3 0 0 0-4.3 0L2.7 9a3 3 0 0 0 4.3 4.3l1-1'],
  x: ['M4 4l8 8', 'M12 4l-8 8'],
  mappa: ['M2 4.5c0-.6.4-1 1-1h3l1.5 1.6H13c.6 0 1 .4 1 1v6.4c0 .6-.4 1-1 1H3c-.6 0-1-.4-1-1Z'],
  lap: ['M4 2h5.5L12.5 5v8c0 .6-.4 1-1 1H4c-.6 0-1-.4-1-1V3c0-.6.4-1 1-1Z', 'M9.5 2v3h3'],
  lejatsz: ['M5 3.2v9.6L13 8Z'],
  kinyit: ['M9 3h4v4', 'M13 3 7.5 8.5', 'M11 9.5v2.8c0 .4-.3.7-.7.7H3.7a.7.7 0 0 1-.7-.7V5.700c0-.4.3-.7.7-.7h2.8'],
  lakat: ['M4.5 7.2h7c.4 0 .8.4.8.8v4.700c0 .4-.4.8-.8.8h-7a.8.8 0 0 1-.8-.8V8c0-.4.4-.8.8-.8Z', 'M5.700 7.2V5.200a2.300 2.300 0 0 1 4.600 0v2'],
  ag: ['M3 3v4.500c0 1 .8 1.800 1.800 1.800H13', 'M10.300 6.600 13 9.300l-2.700 2.700'],
  fogaskerek: ['M12.85 6.79 L14.43 7.03 L14.43 8.97 L12.85 9.21 L12.28 10.58 L13.23 11.86 L11.86 13.23 L10.58 12.28 L9.21 12.85 L8.97 14.43 L7.03 14.43 L6.79 12.85 L5.42 12.28 L4.14 13.23 L2.77 11.86 L3.72 10.58 L3.15 9.21 L1.57 8.97 L1.57 7.03 L3.15 6.79 L3.72 5.42 L2.77 4.14 L4.14 2.77 L5.42 3.72 L6.79 3.15 L7.03 1.57 L8.97 1.57 L9.21 3.15 L10.58 3.72 L11.86 2.77 L13.23 4.14 L12.28 5.42Z', 'M8 10.2a2.2 2.2 0 1 0 0-4.4 2.2 2.2 0 0 0 0 4.4Z'],
};

export function ikon(nev, meret = 16) {
  const utak = UTAK[nev] || UTAK.plusz;
  return sv('svg', { class: 'ikon', viewBox: '0 0 16 16', width: meret, height: meret, fill: 'none', stroke: 'currentColor', 'stroke-width': 1.6, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' },
    utak.map((d) => sv('path', { d })));
}

/** A logó-jel: a Csomó (egyetlen piros fonal, három átbújással) — a `web/logo-jel.svg` képként (a maszk-azonosítók így nem ütköznek a DOM-ban). */
export function logoJel(meret = 26) {
  return h('img', { class: 'logo-jel', src: './logo-jel.svg', width: meret, height: meret, alt: '', 'aria-hidden': 'true' });
}
