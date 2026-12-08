// szerkeszto.js — szövegszerkesztés a kártyákon és a tűkön: jegyzet-érzés (Enter = új alpont, Tab = beljebb …).
// Gépelés közben a DOM az igazság; minden bevitel azonnal a táblába íródik.

import { A, valtoztat, jelez, szovegKezd, szovegLezar } from './allapot.js';
import * as M from './modell.js';
import { fokusz, kurzorHely, kurzorBeallit, lenyomatFrissit, szerkeszthetove, retegek } from './rajz.js';

const MAX = { cim: M.MAX_CIM, pont: M.MAX_SZOVEG, tucimke: M.MAX_CIMKE };

export function szerkesztesben() {
  const a = document.activeElement;
  return !!(a && a.classList && a.classList.contains('szov') && a.isContentEditable);
}

/** Bármilyen szövegbevitel aktív-e (kártya-mező, címke-szerkesztő, beviteli mező)? */
export function bevitelben() {
  const a = document.activeElement;
  return szerkesztesben() || !!(a && (a.tagName === 'INPUT' || a.tagName === 'TEXTAREA'));
}

function kurzorPontbol(el, x, y) {
  let r = null;
  if (document.caretPositionFromPoint) {
    const p = document.caretPositionFromPoint(x, y);
    if (p && el.contains(p.offsetNode)) { r = document.createRange(); r.setStart(p.offsetNode, p.offset); }
  } else if (document.caretRangeFromPoint) {
    const c = document.caretRangeFromPoint(x, y);
    if (c && el.contains(c.startContainer)) r = c;
  }
  if (!r) { kurzorBeallit(el, 'vege'); return; }
  r.collapse(true);
  const sel = window.getSelection();
  sel.removeAllRanges();
  sel.addRange(r);
}

/** Szerkesztés indítása egy szövegmezőn; `hely`: {x, y} képernyőpont | 'vege' | karakterhely. */
export function szerkeszt(el, hely = 'vege') {
  szerkeszthetove(el);
  el.focus({ preventScroll: true });
  if (hely && typeof hely === 'object') kurzorPontbol(el, hely.x, hely.y);
  else kurzorBeallit(el, hely);
}

/** Kilépés a szerkesztésből. */
export function kilep() {
  const a = document.activeElement;
  if (a && a.classList && a.classList.contains('szov')) a.blur();
  szovegLezar(false);
}

function hol(el) {
  const kartya = el.closest('.k');
  const sor = el.closest('.p');
  const tu = el.closest('.t');
  return { mezo: el.dataset.mezo, kartya: kartya ? kartya.dataset.id : null, pont: sor ? sor.dataset.id : null, tu: tu ? tu.dataset.id : null };
}

/** A mező szövege a táblába. Igaz, ha változott. */
function szovegBe(el) {
  const h = hol(el);
  let szoveg = el.textContent.replace(/[\n\r\u2028\u2029]+/g, ' ').replace(/\u00a0/g, ' ');
  const max = MAX[h.mezo] || 500;
  const hossz = szoveg.length;
  szoveg = M.vag(szoveg, max); // karaktert nem tör ketté (emoji a határon)
  if (hossz > max) {
    el.textContent = szoveg;
    kurzorBeallit(el, 'vege');
  } else if (szoveg === '' && el.firstChild) el.textContent = ''; // a böngésző <br>-t hagyhat az üres mezőben
  const doc = A.doc;
  if (h.mezo === 'tucimke') {
    const t = M.tuKeres(doc, h.tu);
    if (!t || (t.cimke || '') === szoveg) return false;
    t.cimke = szoveg;
    lenyomatFrissit(h.tu);
    return true;
  }
  const k = M.kartyaKeres(doc, h.kartya);
  if (!k) return false;
  if (h.mezo === 'cim') {
    if (k.cim === szoveg) return false;
    k.cim = szoveg;
  } else {
    const p = k.pontok.find((x) => x.id === h.pont);
    if (!p || p.szoveg === szoveg) return false;
    p.szoveg = szoveg;
  }
  lenyomatFrissit(h.kartya);
  return true;
}

function sorHelyzet(el) {
  // a kurzor az első / utolsó (tördelt) sorban van-e
  const sel = window.getSelection();
  if (!sel.rangeCount || !el.textContent) return { elso: true, utolso: true };
  const r = sel.getRangeAt(0).cloneRange();
  let t = r.getClientRects()[0];
  if (!t) {
    const csomo = r.startContainer;
    if (csomo.nodeType === 3) {
      if (r.startOffset < csomo.length) r.setEnd(csomo, r.startOffset + 1);
      else if (r.startOffset > 0) r.setStart(csomo, r.startOffset - 1);
      t = r.getClientRects()[0];
    }
  }
  if (!t) return { elso: true, utolso: true };
  const er = el.getBoundingClientRect();
  const sor = (parseFloat(getComputedStyle(el).lineHeight) || 18) * A.nezet.z;
  return { elso: t.top - er.top < sor * 0.6, utolso: er.bottom - t.bottom < sor * 0.6 };
}

const pontraKotve = (d, kId, pId) => d.madzagok.some((m) => (m.a.kartya === kId && m.a.pont === pId) || (m.b.kartya === kId && m.b.pont === pId));

const uresKartya = (d, k) => !k.cim && k.pontok.every((p) => !p.szoveg) && !(k.linkek || []).length
  && !d.madzagok.some((m) => m.a.kartya === k.id || m.b.kartya === k.id);

/** Takarítás, amikor a szerkesztés elhagyja a kártyát: az üres, kötetlen alpontok és a teljesen üres kártya eltűnik. */
function kartyaTakarit(kId) {
  const d = A.doc;
  const k = M.kartyaKeres(d, kId);
  if (!k) return;
  let valtozott = false;
  if (uresKartya(d, k)) { M.torol(d, [k.id]); A.kijelolt.delete(k.id); valtozott = true; } else {
    for (const p of Array.from(k.pontok)) {
      if (!p.szoveg && !pontraKotve(d, k.id, p.id)) { M.pontTorol(d, k.id, p.id); valtozott = true; }
    }
  }
  if (valtozott) jelez('doc', { ok: 'szerkezet' });
}

// ── billentyűk ─────────────────────────────────────────────────────────────

function cimBillentyu(e, el, h) {
  const k = M.kartyaKeres(A.doc, h.kartya);
  if (!k) return;
  if (e.key === 'Enter') {
    e.preventDefault();
    if (e.metaKey || e.ctrlKey) { kilep(); return; }
    const elso = k.pontok[0];
    if (elso && elso.szoveg === '') { fokusz(k.id, elso.id, 0); return; }
    const p = valtoztat((d) => M.pontBeszur(d, k.id, '', {}));
    if (p) fokusz(k.id, p.id, 0);
  } else if (e.key === 'ArrowDown' && k.pontok.length && sorHelyzet(el).utolso) {
    e.preventDefault();
    fokusz(k.id, k.pontok[0].id, 'vege');
  }
}

function pontBillentyu(e, el, h) {
  const k = M.kartyaKeres(A.doc, h.kartya);
  if (!k) return;
  const i = k.pontok.findIndex((p) => p.id === h.pont);
  if (i < 0) return;
  const kId = k.id;
  const pId = h.pont;

  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    if (e.metaKey || e.ctrlKey) { kilep(); return; }
    const hely = kurzorHely(el);
    const szoveg = el.textContent;
    const er = valtoztat((d) => {
      const kk = M.kartyaKeres(d, kId);
      const p = kk.pontok[i];
      if (szoveg === '') {
        if (p.szint > 0) { M.behuz(d, kId, pId, -1); return { pont: pId, hely: 0 }; }
        if (!pontraKotve(d, kId, pId)) M.pontTorol(d, kId, pId); // üres legfelső pont: Enter = kilépés a listából
        return { kilep: true };
      }
      if (hely === 0) { // a kurzor a sor elején: üres pont KERÜL ELÉ, a szöveg (és ami rá van kötve) marad
        M.pontBeszur(d, kId, i > 0 ? kk.pontok[i - 1].id : '', { szint: p.szint });
        return { pont: pId, hely: 0 };
      }
      const uj = M.pontBeszur(d, kId, pId, { szoveg: szoveg.slice(hely), szint: p.szint });
      if (!uj) return { pont: pId, hely }; // a kártya megtelt: nem bontunk
      p.szoveg = M.vag(szoveg.slice(0, hely), MAX.pont);
      return { pont: uj.id, hely: 0 };
    });
    if (er.kilep) kilep(); else fokusz(kId, er.pont, er.hely);
    return;
  }

  if (e.key === 'Tab') {
    e.preventDefault();
    const hely = kurzorHely(el);
    valtoztat((d) => M.behuz(d, kId, pId, e.shiftKey ? -1 : 1));
    fokusz(kId, pId, hely);
    return;
  }

  if (e.key === 'Backspace') {
    const sel = window.getSelection();
    if (!sel.isCollapsed || kurzorHely(el) !== 0) return;
    e.preventDefault();
    const er = valtoztat((d) => {
      const kk = M.kartyaKeres(d, kId);
      const p = kk.pontok[i];
      if (p.szint > 0) { M.behuz(d, kId, pId, -1); return { pont: pId, hely: 0 }; }
      const kotve = pontraKotve(d, kId, pId);
      if (i === 0) {
        if (p.szoveg === '' && !kotve) M.pontTorol(d, kId, pId);
        return { cim: true };
      }
      const elozo = kk.pontok[i - 1];
      if (kotve && p.szoveg !== '') return { pont: elozo.id, hely: 'vege' }; // amire madzag van kötve, azt nem olvasztjuk be
      const hely = elozo.szoveg.length;
      if (hely + p.szoveg.length > MAX.pont) return { pont: pId, hely: 0 }; // nem férne el egy pontban: nem olvasztjuk össze (szöveg nem veszhet el)
      elozo.szoveg += p.szoveg;
      M.pontTorol(d, kId, pId);
      return { pont: elozo.id, hely };
    });
    if (er.cim) fokusz(kId, 'cim', 'vege'); else fokusz(kId, er.pont, er.hely);
    return;
  }

  if (e.key === 'ArrowUp' && sorHelyzet(el).elso) {
    e.preventDefault();
    if (i > 0) fokusz(kId, k.pontok[i - 1].id, 'vege'); else fokusz(kId, 'cim', 'vege');
  } else if (e.key === 'ArrowDown' && i < k.pontok.length - 1 && sorHelyzet(el).utolso) {
    e.preventDefault();
    fokusz(kId, k.pontok[i + 1].id, 'vege');
  }
}

function billentyu(e) {
  const el = e.target.closest ? e.target.closest('.szov') : null;
  if (!el || !el.isContentEditable || e.isComposing) return;
  const h = hol(el);
  if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); kilep(); return; }
  if (h.mezo === 'cim') cimBillentyu(e, el, h);
  else if (h.mezo === 'pont') pontBillentyu(e, el, h);
  else if (h.mezo === 'tucimke' && e.key === 'Enter') { e.preventDefault(); kilep(); }
}

// ── beillesztés ────────────────────────────────────────────────────────────

const URL_MINTA = /^https?:\/\/\S+$/i;

function beilleszt(e) {
  const el = e.target.closest ? e.target.closest('.szov') : null;
  if (!el || !el.isContentEditable) return;
  e.preventDefault();
  e.stopPropagation();
  const nyers = ((e.clipboardData || window.clipboardData).getData('text/plain') || '').replace(/\r\n?/g, '\n');
  const h = hol(el);
  if (h.kartya && URL_MINTA.test(nyers.trim()) && A.kampok.linkCsatol) { A.kampok.linkCsatol(h.kartya, nyers.trim()); return; }
  const sorok = nyers.split('\n').map((s) => s.trim().replace(/^[-•*–]\s+/, '')).filter((s) => s !== '');
  if (!sorok.length) return;
  if (h.mezo !== 'pont' || sorok.length === 1) { document.execCommand('insertText', false, sorok.join(' ')); return; }
  document.execCommand('insertText', false, sorok[0]); // több sor: az első a kurzorhoz, a többi új alpont
  const k = M.kartyaKeres(A.doc, h.kartya);
  const p = k && k.pontok.find((x) => x.id === h.pont);
  if (!p) return;
  let utolso = h.pont;
  valtoztat((d) => {
    for (const s of sorok.slice(1, 200)) {
      const uj = M.pontBeszur(d, h.kartya, utolso, { szoveg: s, szint: p.szint });
      if (!uj) break; // a kártya megtelt
      utolso = uj.id;
    }
  });
  fokusz(h.kartya, utolso, 'vege');
}

// ── bekötés ────────────────────────────────────────────────────────────────

export function szerkesztInit() {
  const { vilag } = retegek();

  vilag.addEventListener('focusin', (e) => {
    const el = e.target.closest ? e.target.closest('.szov') : null;
    if (!el || A.ujrarajzol) return;
    szovegKezd();
    const tarto = el.closest('.k, .t');
    if (tarto) tarto.classList.add('szerk');
  });

  vilag.addEventListener('focusout', (e) => {
    const el = e.target.closest ? e.target.closest('.szov') : null;
    if (!el || A.ujrarajzol) return;
    el.removeAttribute('contenteditable');
    if (szovegBe(el)) jelez('doc', { ok: 'szoveg' });
    const tarto = el.closest('.k, .t');
    const kov = e.relatedTarget && e.relatedTarget.closest ? e.relatedTarget.closest('.k, .t') : null;
    if (tarto && kov === tarto) return; // ugyanazon a kártyán belül lépett tovább
    if (tarto) tarto.classList.remove('szerk');
    if (tarto && tarto.classList.contains('k') && document.hasFocus()) kartyaTakarit(tarto.dataset.id);
    if (!kov) szovegLezar(false); else szovegLezar(true);
  });

  vilag.addEventListener('input', (e) => {
    const el = e.target.closest ? e.target.closest('.szov') : null;
    if (!el) return;
    if (szovegBe(el)) jelez('doc', { ok: 'szoveg' });
  });

  vilag.addEventListener('keydown', billentyu);
  vilag.addEventListener('paste', beilleszt);
}
