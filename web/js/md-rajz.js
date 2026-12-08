// md-rajz.js — a Markdown-elemző (markdown.js) fájából DOM készül. Csak elemeket és szövegcsomópontokat hoz létre
// (nincs innerHTML); a link csak http(s) lehet (az elemző szűri), a jegyzetbe ágyazott külső kép NEM töltődik be.

import { h } from './dom.js';
import { mdElemez, biztonsagosUrl } from './markdown.js';

const MAX_CSOMOPONT = 30000; // ennél több elemet egy előnézet nem épít (a böngésző is megakadna rajta)
let hatra = 0;                // a hátralévő keret az éppen épülő előnézetben

/** Elem a gyerekeivel — a gyerekek EGYENKÉNT kerülnek be (nagy tömböt nem terítünk argumentumlistává: Chromiumban
 *  százezres elemszámnál „Maximum call stack size exceeded” lett). A keretet a LÉTREHOZÁS fogyasztja (sor, blokkok). */
function elem(tag, attrs, gyerekek = []) {
  const el = h(tag, attrs);
  for (const gy of gyerekek) if (gy !== null && gy !== undefined) el.append(gy);
  return el;
}

function kulso(url, gyerekek, osztaly = 'md-link') {
  if (!biztonsagosUrl(url)) return elem('span', {}, gyerekek);
  const a = elem('a', { class: osztaly, href: url, target: '_blank', rel: 'noopener noreferrer' }, gyerekek);
  a.addEventListener('click', (e) => { e.preventDefault(); window.open(url, '_blank', 'noopener'); });
  return a;
}

function sor(elemek) {
  const ki = [];
  for (const e of elemek || []) {
    if (hatra <= 0) break;
    hatra -= 1;
    switch (e && e.t) {
      case 'sz': ki.push(document.createTextNode(e.s || '')); break;
      case 'eros': ki.push(elem('strong', {}, sor(e.sor))); break;
      case 'dolt': ki.push(elem('em', {}, sor(e.sor))); break;
      case 'athuzott': ki.push(elem('s', {}, sor(e.sor))); break;
      case 'kodsz': ki.push(h('code', {}, e.s || '')); break;
      case 'link': ki.push(kulso(e.url, sor(e.sor))); break;
      case 'wiki': ki.push(h('span', { class: 'md-wiki' }, e.s || '')); break;
      case 'kep': ki.push(kulso(e.url, [document.createTextNode(`kép: ${e.alt || e.url}`)], 'md-link md-kephely')); break;
      case 'tores': ki.push(h('br', {})); break;
      default: ki.push(document.createTextNode(e && typeof e.s === 'string' ? e.s : ''));
    }
  }
  return ki;
}

function listaElem(el) {
  const pipa = el.pipa === true || el.pipa === false
    ? h('input', { type: 'checkbox', disabled: true, ...(el.pipa ? { checked: true } : {}) })
    : null;
  return elem('li', { class: pipa ? 'md-pipas' : null }, [pipa, elem('span', {}, sor(el.sor)), ...blokkok(el.gyerekek)]);
}

function blokk(b) {
  switch (b && b.t) {
    case 'cim': return elem(`h${Math.max(1, Math.min(6, b.szint || 1))}`, {}, sor(b.sor));
    case 'bek': return elem('p', {}, sor(b.sor));
    case 'lista': return elem(b.rendezett ? 'ol' : 'ul', {}, (b.elemek || []).slice(0, MAX_CSOMOPONT).map(listaElem));
    case 'idezet': return elem('blockquote', {}, blokkok(b.blokkok));
    case 'kod': return h('pre', { class: 'md-kod' }, h('code', {}, b.szoveg || ''));
    case 'vonal': return h('hr', {});
    case 'tabla': return elem('table', {}, [
      elem('thead', {}, [elem('tr', {}, (b.fej || []).map((c) => elem('th', {}, sor(c))))]),
      elem('tbody', {}, (b.sorok || []).slice(0, MAX_CSOMOPONT).map((s) => elem('tr', {}, s.map((c) => elem('td', {}, sor(c))))))]);
    case 'fejlec': return h('pre', { class: 'md-fejlec' }, b.szoveg || '');
    default: return h('p', {}, b && typeof b.szoveg === 'string' ? b.szoveg : '');
  }
}

function blokkok(lista) {
  const ki = [];
  for (const b of lista || []) {
    if (hatra <= 0) break;
    hatra -= 1;
    ki.push(blokk(b));
  }
  return ki;
}

/** A Markdown-szöveg megjelenítve (egy `div.md`). */
export function mdDom(szoveg) {
  const { blokkok: fa, csonkolt } = mdElemez(szoveg);
  hatra = MAX_CSOMOPONT;
  const gyoker = elem('div', { class: 'md' }, blokkok(fa));
  if (csonkolt || hatra <= 0) gyoker.append(h('p', { class: 'md-csonk' }, '… a jegyzet hosszabb; a teljes fájl a Finderből nyitható meg.'));
  return gyoker;
}
