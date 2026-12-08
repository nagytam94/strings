// kezeles.js — egér, érintőpad és billentyűzet: pásztázás, nagyítás, mozgatás, madzagkötés, kihúzás, kijelölés.

import { A, valtoztat, jelez, kijelol, kijelolValt, lepesRogzit, pillanatkep, visszavon, ujra, docCsere } from './allapot.js';
import * as M from './modell.js';
import * as G from './geometria.js';
import { sv, h } from './dom.js';
import { retegek, nezetAlkalmaz, nezetMozgat, nezetCel, nezetMegall, vilagPont, kartyaEl, tuEl, keretEl as csEl, keretHelyez, kartyaMeret, madzagUtemez, vegpontHely, fokusz } from './rajz.js';
import { szerkeszt, szerkesztesben, bevitelben, kilep } from './szerkeszto.js';
import { ujKartyaItt, ujTuItt, kijeloltTorol, nagyitLepes, nagyitasBeallit, mindLatszik, jelolesValt, rogzitValt, ujLevesz, tuMeretValt, tuSzinValt, madzagSzinValt,
  kihuzMellette, madzagCimkeSzerk, tuAtnevez, tuMod, egerVagyKozep, keretKijeloltekKore, keretAtnevez, ujKeretItt } from './tettek.js';

import { fokuszBe, fokuszKi, fokuszban } from './kereses.js';
import { HIANY_SZOVEG } from './kutatas_kepesseg.js';

const KUSZOB = 4;         // ennyi képpont mozgás után húzás a kattintás
let akt = null;           // a folyamatban lévő mozdulat
let gumi = null;          // a húzott madzag ideiglenes vonala
let celEl = null;         // a kiemelt célpont
let keretEl = null;       // a kijelölő keret
let szellem = null;       // a kihúzott alpont árnyéka
let beszurEl = null;      // átrendezésnél a beszúrás helyét jelző sor
let gesztus = null;       // WebKit-csippentés közben a kiinduló nagyítás

const tav = (e, a) => Math.hypot(e.clientX - a.x0, e.clientY - a.y0);

// ── segédek ────────────────────────────────────────────────────────────────

function vegpontElembol(el) {
  const veg = el.closest('[data-veg]');
  if (!veg) return null;
  if (veg.dataset.veg === 'tu') return { tu: veg.closest('.t').dataset.id };
  const k = veg.closest('.k').dataset.id;
  return veg.dataset.veg === 'kartya' ? { kartya: k } : { kartya: k, pont: veg.closest('.p').dataset.id };
}

/** Amire a madzag ejthető az adott elem alatt: tű, alpont-sor vagy kártya. */
function celpontElembol(el) {
  if (!el || !el.closest) return null;
  const t = el.closest('.t');
  if (t) return { v: { tu: t.dataset.id }, el: t };
  const p = el.closest('.p');
  if (p) return { v: { kartya: p.closest('.k').dataset.id, pont: p.dataset.id }, el: p };
  const k = el.closest('.k');
  return k ? { v: { kartya: k.dataset.id }, el: k } : null;
}

function celKiemel(el) {
  if (celEl === el) return;
  if (celEl) celEl.classList.remove('cel');
  celEl = el;
  if (celEl) celEl.classList.add('cel');
}

function fog(e) {
  const { tabla } = retegek();
  try { tabla.setPointerCapture(e.pointerId); } catch { /* a mutató már nincs meg */ }
  A.huzas = true;
}

function takarit(e) {
  const { tabla } = retegek();
  if (e) { try { tabla.releasePointerCapture(e.pointerId); } catch { /* nem volt megfogva */ } }
  tabla.classList.remove('huz', 'pasztaz', 'madzag-huz', 'kihuz');
  if (gumi) { gumi.remove(); gumi = null; }
  if (keretEl) { keretEl.remove(); keretEl = null; }
  if (szellem) { szellem.remove(); szellem = null; }
  if (beszurEl) { beszurEl.classList.remove('beszur', 'beszur-utan'); beszurEl = null; }
  celKiemel(null);
  akt = null;
  A.huzas = false;
}

/**
 * A rendszer megszakította a mozdulatot (pointercancel): a félbemaradt mozgatás / átméretezés visszaáll a
 * kiinduló állapotra — különben a tábla úgy változna meg, hogy sem mentés, sem visszavonási lépés nem készül róla.
 */
function megszakit(e) {
  const a = akt;
  takarit(e);
  if (a && (a.tipus === 'elem' || a.tipus === 'meret' || a.tipus === 'csmeret') && a.elotte && a.elotte !== pillanatkep()) {
    docCsere(JSON.parse(a.elotte), { kulso: false });
  }
}

// ── lenyomás ───────────────────────────────────────────────────────────────

function le(e) {
  if (e.button === 2) return;
  nezetMegall();   // a futó nézetmozgás ott áll meg, ahol a kattintás érte
  const cel = e.target;
  if (!cel.closest) return;
  if (A.kampok.menuZar) A.kampok.menuZar();
  const szov = cel.closest('.szov');
  if (szov && szov.isContentEditable && szov === document.activeElement) return; // szerkesztett mezőben a böngésző dolga
  if (cel.closest('.m-cimke-szerk')) return;
  if (szerkesztesben()) kilep();
  else if (document.activeElement && document.activeElement.tagName === 'INPUT') document.activeElement.blur();
  const alap = { x0: e.clientX, y0: e.clientY };

  if (e.button === 1) { e.preventDefault(); panKezd(e, alap); return; }

  const vegEl = cel.closest('[data-veg]');
  if (vegEl) {
    e.preventDefault();
    if (vegEl.dataset.veg === 'tu' && e.altKey) { elemLe(e, vegEl.closest('.t').dataset.id, null, alap); return; }
    akt = { tipus: 'madzag', honnan: vegpontElembol(vegEl), cel: null, mozgott: false, ...alap };
    const { madzagReteg, tabla } = retegek();
    gumi = sv('path', { class: 'm-gumi' });
    madzagReteg.append(gumi);
    tabla.classList.add('madzag-huz');
    fog(e);
    return;
  }

  const potty = cel.closest('.p-potty');
  if (potty) {
    e.preventDefault();
    const sor = potty.closest('.p');
    akt = { tipus: 'kihuz?', kartya: sor.closest('.k').dataset.id, pont: sor.dataset.id, ...alap };
    fog(e);
    return;
  }

  const meret = cel.closest('.k-meret');
  if (meret) {
    e.preventDefault();
    const id = meret.closest('.k').dataset.id;
    const k = M.kartyaKeres(A.doc, id);
    akt = { tipus: 'meret', id, szel0: k.szel || M.ALAP_SZEL, elotte: pillanatkep(), ...alap };
    kijelol([id]);
    fog(e);
    return;
  }

  if (cel.closest('button, .l, input')) return; // gomb, link-csempe: a kattintás-kezelők dolga

  const csMeret = cel.closest('.cs-meret');
  if (csMeret) { // a keret átméretezése a jobb alsó sarkánál
    e.preventDefault();
    const id = csMeret.closest('.cs').dataset.id;
    const c = M.keretKeres(A.doc, id);
    if (!c) return;
    akt = { tipus: 'csmeret', id, sz0: c.sz, m0: c.m, elotte: pillanatkep(), ...alap };
    kijelol([id]);
    fog(e);
    return;
  }
  const csFej = cel.closest('.cs-fej');
  if (csFej) { e.preventDefault(); elemLe(e, csFej.closest('.cs').dataset.id, null, alap); return; } // a keret a fejlécénél fogható

  const elem = cel.closest('.k, .t');
  if (elem) {
    e.preventDefault();
    // a sor / fejléc üres részére kattintva is a hozzá tartozó szöveg szerkeszthető (a kurzor a végére áll)
    let mezo = szov;
    let mezoHely = null;
    if (!mezo) {
      const sor = cel.closest('.p');
      const fej = cel.closest('.k-fej');
      mezo = sor ? sor.querySelector('.p-szoveg') : fej ? fej.querySelector('.k-cim') : null;
      mezoHely = 'vege';
    }
    elemLe(e, elem.dataset.id, mezo, alap, mezoHely);
    return;
  }

  const madzag = cel.closest('.m');
  if (madzag) {
    e.preventDefault();
    if (e.shiftKey) kijelolValt(madzag.dataset.id); else kijelol([madzag.dataset.id]);
    ujLevesz(madzag.dataset.id);
    return;
  }

  // üres terület
  e.preventDefault();
  if (A.mod === 'tu') {
    tuMod(false);
    const v = vilagPont(e.clientX, e.clientY);
    ujTuItt(v.x, v.y);
    return;
  }
  if (e.shiftKey) {
    const { tabla } = retegek();
    keretEl = h('div', { class: 'keret' });
    tabla.append(keretEl);
    akt = { tipus: 'keret', alapKij: new Set(A.kijelolt), ...alap };
    fog(e);
    return;
  }
  panKezd(e, alap);
}

function panKezd(e, alap) {
  akt = { tipus: 'pan', tx0: A.nezet.tx, ty0: A.nezet.ty, mozgott: false, ...alap };
  retegek().tabla.classList.add('pasztaz');
  fog(e);
}

function elemLe(e, id, szov, alap, szovHely = null) {
  if (e.shiftKey) { kijelolValt(id); return; }
  if (!A.kijelolt.has(id)) kijelol([id]);
  akt = { tipus: 'elem?', id, szov, szovHely, ...alap };
  fog(e);
}

// ── mozgás ─────────────────────────────────────────────────────────────────

function mozog(e) {
  A.eger.x = e.clientX; A.eger.y = e.clientY; A.eger.bent = true;
  if (!akt) { kartyaFolott(e); return; }
  const z = A.nezet.z;
  const dx = e.clientX - akt.x0;
  const dy = e.clientY - akt.y0;

  if (akt.tipus === 'pan') {
    if (!akt.mozgott && Math.hypot(dx, dy) > 3) akt.mozgott = true;
    A.nezet = { z, tx: akt.tx0 + dx, ty: akt.ty0 + dy };
    nezetAlkalmaz();
    jelez('nezet');
    return;
  }

  if (akt.tipus === 'elem?') {
    if (tav(e, akt) <= KUSZOB) return;
    const mozgo = new Map();
    const felvesz = (x, fajta) => { if (x && !x.rogzitett && !mozgo.has(x.id)) mozgo.set(x.id, { id: x.id, x: x.x, y: x.y, fajta }); };
    for (const id of A.kijelolt) {
      const c = M.keretKeres(A.doc, id);
      if (c) { // a keret viszi a benne lévő kártyákat és tűket
        const tagok = M.keretTagok(A.doc, id);
        felvesz(c, 'keret');
        for (const kid of tagok.kartyak) felvesz(M.kartyaKeres(A.doc, kid), 'kartya');
        for (const tid of tagok.tuk) felvesz(M.tuKeres(A.doc, tid), 'tu');
      } else if (M.kartyaKeres(A.doc, id)) felvesz(M.kartyaKeres(A.doc, id), 'kartya');
      else felvesz(M.tuKeres(A.doc, id), 'tu');
    }
    const elemek = Array.from(mozgo.values());
    if (!elemek.length) { akt.tipus = 'semmi'; return; }
    akt = { ...akt, tipus: 'elem', elotte: pillanatkep(), elemek };
    retegek().tabla.classList.add('huz');
  }

  if (akt.tipus === 'elem') {
    for (const r of akt.elemek) {
      const x = Math.round(r.x + dx / z);
      const y = Math.round(r.y + dy / z);
      const cel = r.fajta === 'keret' ? M.keretKeres(A.doc, r.id) : r.fajta === 'kartya' ? M.kartyaKeres(A.doc, r.id) : M.tuKeres(A.doc, r.id);
      if (!cel) continue;
      cel.x = x; cel.y = y;
      const el = r.fajta === 'keret' ? csEl(r.id) : r.fajta === 'kartya' ? kartyaEl(r.id) : tuEl(r.id);
      if (el) { el.style.left = `${x}px`; el.style.top = `${y}px`; }
    }
    madzagUtemez();
    return;
  }

  if (akt.tipus === 'csmeret') {
    const c = M.keretKeres(A.doc, akt.id);
    if (!c) return;
    c.sz = G.korlat(Math.round(akt.sz0 + dx / z), M.MIN_KERET_SZ, M.MAX_KERET_MERET);
    c.m = G.korlat(Math.round(akt.m0 + dy / z), M.MIN_KERET_M, M.MAX_KERET_MERET);
    const el = csEl(akt.id);
    if (el) keretHelyez(el, c);
    return;
  }

  if (akt.tipus === 'meret') {
    const k = M.kartyaKeres(A.doc, akt.id);
    if (!k) return;
    k.szel = G.korlat(Math.round(akt.szel0 + dx / z), M.MIN_SZEL, M.MAX_SZEL);
    const el = kartyaEl(akt.id);
    if (el) el.style.width = `${k.szel}px`;
    madzagUtemez();
    return;
  }

  if (akt.tipus === 'madzag') {
    if (!akt.mozgott && tav(e, akt) > KUSZOB) akt.mozgott = true;
    const v = vilagPont(e.clientX, e.clientY);
    const a = vegpontHely(A.doc, akt.honnan, v);
    if (a) gumi.setAttribute('d', G.madzagUt(a, v).d);
    const alatta = document.elementFromPoint(e.clientX, e.clientY);
    let c = celpontElembol(alatta);
    if (c) {
      const h0 = akt.honnan;
      const ugyanaz = M.vegpontEgyezik(c.v, h0);
      const sajatKartya = !c.v.tu && !h0.tu && c.v.kartya === h0.kartya && (!c.v.pont || !h0.pont);
      if (ugyanaz || sajatKartya) c = null;
    }
    celKiemel(c ? c.el : null);
    akt.cel = c ? c.v : null;
    akt.uresre = !!alatta && !!alatta.closest('#tabla') && !alatta.closest('.k, .t');
    return;
  }

  if (akt.tipus === 'kihuz?') {
    if (tav(e, akt) <= KUSZOB + 1) return;
    akt.vanGyerek = !!M.gyerekKartya(A.doc, akt.kartya, akt.pont); // már kihúzott pont: csak átrendezhető
    const kk = M.kartyaKeres(A.doc, akt.kartya);
    const ii = kk ? kk.pontok.findIndex((x) => x.id === akt.pont) : -1;
    if (ii < 0) { akt.tipus = 'semmi'; return; }
    akt.csoport = new Set([ii, ...M.leszarmazottak(kk.pontok, ii)].map((j) => kk.pontok[j].id));
    const p = kk.pontok[ii];
    szellem = h('div', { class: 'szellem' }, (p && p.szoveg) || 'alpont');
    document.body.append(szellem);
    retegek().tabla.classList.add('kihuz');
    akt.tipus = 'kihuz';
  }

  if (akt.tipus === 'kihuz') {
    szellem.style.left = `${e.clientX + 10}px`;
    szellem.style.top = `${e.clientY + 8}px`;
    const kint = kivulVan(e, akt.kartya);
    const masik = kint ? masikKartya(e, akt.kartya) : null; // másik kártya fölött: oda költözik az alpont
    szellem.classList.toggle('kint', kint && !masik && !akt.vanGyerek);
    celKiemel(masik ? kartyaEl(masik) : null);
    beszurJelol(kint ? (masik ? beszurHely(e, akt, masik) : null) : beszurHely(e, akt));
    akt.celKartya = masik;
    return;
  }

  if (akt.tipus === 'keret') {
    const { tabla } = retegek();
    const r = tabla.getBoundingClientRect();
    const t = G.teglalap({ x: akt.x0 - r.left, y: akt.y0 - r.top }, { x: e.clientX - r.left, y: e.clientY - r.top });
    Object.assign(keretEl.style, { left: `${t.x}px`, top: `${t.y}px`, width: `${t.sz}px`, height: `${t.m}px` });
    const p = G.vilagba(A.nezet, t.x, t.y);
    const vt = { x: p.x, y: p.y, sz: t.sz / z, m: t.m / z };
    const talalat = [];
    for (const k of A.doc.kartyak) { const m = kartyaMeret(k); if (G.metszi(vt, { x: k.x, y: k.y, sz: m.sz, m: m.m })) talalat.push(k.id); }
    for (const tu of A.doc.tuk) if (G.metszi(vt, { x: tu.x - 8, y: tu.y - 8, sz: 16, m: 16 })) talalat.push(tu.id);
    kijelol([...akt.alapKij, ...talalat]);
  }
}

/**
 * Kártya fölött a madzag nem fog eseményt: a kártya tartalma (szöveg, csempe, gomb) mindig kattintható — a madzag a
 * kártyán kívül fogható meg. A tábla osztálya kapcsolja ki a madzag megfogható sávját, amíg a mutató kártya fölött van.
 */
function kartyaFolott(e) {
  const t = e.target;
  if (!t || !t.closest) return;
  const folott = t.closest('.m')
    ? document.elementsFromPoint(e.clientX, e.clientY).some((el) => el.closest && el.closest('.k'))
    : !!t.closest('.k');
  retegek().tabla.classList.toggle('kartya-folott', folott);
}

/** A mutató alatti MÁSIK kártya azonosítója (alpont áthúzásakor a célkártya), vagy null. */
function masikKartya(e, sajatId) {
  const el = document.elementFromPoint(e.clientX, e.clientY);
  const k = el && el.closest ? el.closest('.k') : null;
  return k && k.dataset.id !== sajatId ? k.dataset.id : null;
}

/**
 * Hova kerülne az áthelyezett alpont a `kartyaId` kártyán (alapból a sajátján): {ele: pontId | null (a lista végére),
 * sor: a jelölendő sor (vagy null, ha a célkártyának nincs sora), utan: a sor alá}.
 */
function beszurHely(e, a, kartyaId = a.kartya) {
  const k = kartyaEl(kartyaId);
  if (!k) return null;
  const sajat = kartyaId === a.kartya;
  const sorok = Array.from(k.querySelectorAll('.p')).filter((el) => !sajat || !a.csoport.has(el.dataset.id));
  if (!sorok.length) return sajat ? null : { ele: null, sor: null, utan: true };
  for (const el of sorok) {
    const r = el.getBoundingClientRect();
    if (e.clientY < r.top + r.height / 2) return { ele: el.dataset.id, sor: el, utan: false };
  }
  return { ele: null, sor: sorok[sorok.length - 1], utan: true };
}

function beszurJelol(hely) {
  if (beszurEl) beszurEl.classList.remove('beszur', 'beszur-utan');
  beszurEl = hely && hely.sor ? hely.sor : null;
  if (beszurEl) beszurEl.classList.add(hely.utan ? 'beszur-utan' : 'beszur');
  if (akt) akt.ele = hely ? hely.ele : undefined;
}

function kivulVan(e, kartyaId) {
  const el = kartyaEl(kartyaId);
  if (!el) return true;
  const r = el.getBoundingClientRect();
  return e.clientX < r.left - 6 || e.clientX > r.right + 6 || e.clientY < r.top - 6 || e.clientY > r.bottom + 6;
}

// ── felengedés ─────────────────────────────────────────────────────────────

function fel(e) {
  if (!akt) return;
  const a = akt;

  if (a.tipus === 'pan') {
    takarit(e);
    if (!a.mozgott) kijelol([]);
    return;
  }

  if (a.tipus === 'elem?') { // kattintás (nem lett belőle húzás)
    takarit(e);
    if (A.kijelolt.size > 1) kijelol([a.id]); // több kijelölt közül egyre kattintva az az egy marad kijelölve
    ujLevesz(a.id);
    if (a.szov && document.body.contains(a.szov)) szerkeszt(a.szov, a.szovHely || { x: e.clientX, y: e.clientY });
    else if (a.szov) { const k = kartyaEl(a.id); if (k) fokusz(a.id, 'cim', 'vege'); }
    return;
  }

  if (a.tipus === 'elem') {
    takarit(e);
    // amit mozgattunk, az kerül felülre
    const mozgott = new Set(a.elemek.map((r) => r.id));
    const d = A.doc;
    d.kartyak = [...d.kartyak.filter((k) => !mozgott.has(k.id)), ...d.kartyak.filter((k) => mozgott.has(k.id))];
    for (const id of mozgott) { const k = M.kartyaKeres(d, id); if (k && k.uj) delete k.uj; }
    lepesRogzit(a.elotte);
    jelez('doc', { ok: 'szerkezet' });
    return;
  }

  if (a.tipus === 'meret' || a.tipus === 'csmeret') {
    takarit(e);
    lepesRogzit(a.elotte);
    jelez('doc', { ok: 'szerkezet' });
    return;
  }

  if (a.tipus === 'madzag') {
    const v = vilagPont(e.clientX, e.clientY);
    takarit(e);
    if (a.cel) {
      const m = valtoztat((d) => M.ujMadzag(d, a.honnan, a.cel));
      if (m) kijelol([m.id]);
    } else if (a.mozgott && a.uresre) { // üres helyre ejtve: új kártya, odakötve
      let uj = null;
      valtoztat((d) => {
        uj = M.ujKartya(d, Math.round(v.x - M.ALAP_SZEL / 2), Math.round(v.y), {});
        if (uj) M.ujMadzag(d, a.honnan, { kartya: uj.id });
      });
      if (uj) { kijelol([uj.id]); fokusz(uj.id, 'cim', 0); }
    }
    return;
  }

  if (a.tipus === 'kihuz') {
    const kint = kivulVan(e, a.kartya);
    const v = vilagPont(e.clientX, e.clientY);
    takarit(e);
    if (kint) {
      if (a.celKartya) { // másik kártyára ejtve: az alpont (a leszármazottaival, madzagjaival, ágával) átköltözik
        let megszunt = 0;
        valtoztat((d) => {
          const elotte = d.madzagok.length;
          const ok = M.pontAtKartyara(d, a.kartya, a.pont, a.celKartya, a.ele === undefined ? null : a.ele);
          megszunt = elotte - d.madzagok.length;
          return ok;
        });
        // a pont arra a kártyára költözött, amelyikhez kötve volt: az a madzag értelmét vesztette — szólunk róla
        if (megszunt > 0 && A.kampok.ertesit) A.kampok.ertesit(`${megszunt} madzag megszűnt: az alpont arra a kártyára került, amelyikhez kötve volt (⌘Z visszavonja).`, { ido: 7000 });
        return;
      }
      if (a.vanGyerek) return;
      const id = valtoztat((d) => M.kihuz(d, a.kartya, a.pont, Math.round(v.x - M.ALAP_SZEL / 2), Math.round(v.y)));
      if (id) kijelol([id]);
    } else if (a.ele !== undefined) { // a kártyán belül ejtve: átrendezés
      valtoztat((d) => M.pontAthelyez(d, a.kartya, a.pont, a.ele));
    }
    return;
  }

  takarit(e);
}

// ── dupla kattintás, kattintás, helyi menü ─────────────────────────────────

function dupla(e) {
  // a lenyomáskor megfogott mutató (setPointerCapture) miatt a dupla kattintás célja maga a tábla lehet —
  // ezért a kattintás HELYÉN lévő elemet nézzük (különben pl. a keret fejlécén új kártya születne átnevezés helyett)
  const alatta = e.target === retegek().tabla ? document.elementFromPoint(e.clientX, e.clientY) : null;
  const cel = alatta || e.target;
  if (!cel.closest) return;
  const m = cel.closest('.m');
  if (m) { madzagCimkeSzerk(m.dataset.id); return; }
  const csFej = cel.closest('.cs-fej');
  if (csFej) { keretAtnevez(csFej.closest('.cs').dataset.id); return; }
  if (cel.closest('.k, .t, .cs-meret, button, input')) return;
  const v = vilagPont(e.clientX, e.clientY);
  ujKartyaItt(v.x - M.ALAP_SZEL / 2, v.y - 22);
}

function kattint(e) {
  const jv = e.target.closest ? e.target.closest('.jv-ok, .jv-nem') : null;
  if (jv) { // javaslat-kártya: elfogadás vagy elvetés
    const id = jv.closest('.k').dataset.id;
    if (jv.classList.contains('jv-ok')) valtoztat((d) => M.javaslatElfogad(d, id));
    else { kijelol([id]); kijeloltTorol(); }
    return;
  }
  const jel = e.target.closest ? e.target.closest('.jel') : null;
  if (!jel) return;
  const k = jel.closest('.k');
  const p = jel.closest('.p');
  if (k) jelolesValt(k.dataset.id, p ? p.dataset.id : null, jel.dataset.jeloles);
}

/** A „Kutasd ki” menüpont: képesség nélkül látszik, de tiltott (a súgó-szöveg a menüben alatta és a `title`-ben áll). */
function kutasdTetel(cimke, tett) {
  if (A.kutatas.ellenorzes) return { cimke: `${cimke} (ellenőrzés…)`, ikon: 'nagyito', letiltva: true, cim: 'A Claude Code elérhetőségét még ellenőrzi a szerver…' };
  if (A.kutatas.tilt) return { cimke, ikon: 'nagyito', letiltva: true, cim: `${HIANY_SZOVEG} (${A.kutatas.ok})` };
  return { cimke, ikon: 'nagyito', tett };
}

/** A „Szín” sor a helyi menübe: a tűn 8 minta; a madzagon + „automatikus”. A szerver képessége nélkül nem ír színt: letiltott sor. */
function szinSor(t, elem, valaszt, madzagon) {
  if (!A.kepessegek.has('szin')) {
    t.push({ cimke: 'Szín (az app újraindítása után érhető el)', letiltva: true });
    t.push({ elvalaszto: true });
    return;
  }
  const mostani = madzagon ? (elem && M.szinErvenyes(elem.szin) ? elem.szin : null) : M.tuSzin(elem);
  if (madzagon) t.push({ cimke: 'Szín: automatikus (a tű színe)', pipa: mostani === null, tett: () => valaszt(null) });
  t.push({ szinek: M.SZINEK.map((k) => ({ kulcs: k, nev: M.SZIN_NEVEK[k], pipa: mostani === k, tett: () => valaszt(k) })) });
  t.push({ elvalaszto: true });
}

function helyiMenu(e) {
  const cel = e.target;
  if (!cel.closest || !A.kampok.menuNyit) return;
  const szov = cel.closest('.szov');
  if (szov && szov.isContentEditable && szov === document.activeElement) return; // szerkesztés közben a böngésző menüje (helyesírás, beillesztés)
  e.preventDefault();
  const v = vilagPont(e.clientX, e.clientY);
  const d = A.doc;
  const t = [];
  const m = cel.closest('.m');
  const tu = cel.closest('.t');
  const p = cel.closest('.p');
  const k = cel.closest('.k');
  const cs = cel.closest('.cs-fej');
  const ujTabla = (idk) => A.kampok.tablaKijeloltekbol && A.kampok.tablaKijeloltekbol(idk, e.clientX, e.clientY);

  if (cs) {
    const id = cs.closest('.cs').dataset.id;
    kijelol([id]);
    const tagok = () => { const g = M.keretTagok(A.doc, id); return [...g.kartyak, ...g.tuk]; };
    t.push({ cimke: 'Átnevezés…', tett: () => keretAtnevez(id) });
    t.push({ cimke: 'A benne lévők kijelölése', tett: () => kijelol(tagok()) });
    t.push({ cimke: 'Új tábla a keretből…', ikon: 'plusz', tett: () => ujTabla([id, ...tagok()]) });
    t.push({ elvalaszto: true });
    t.push({ cimke: 'Keret törlése (a tartalma marad)', veszely: true, tett: kijeloltTorol });
  } else if (m) {
    const id = m.dataset.id;
    kijelol([id]);
    const madzag = M.madzagKeres(d, id);
    if (!m.classList.contains('ag')) {
      t.push({ cimke: 'Címke…', tett: () => madzagCimkeSzerk(id) });
      t.push({ elvalaszto: true });
      for (const [ertek, nev] of [['kapcsolat', 'Jelleg: kapcsolat'], ['felteves', 'Jelleg: feltevés'], ['ellentmond', 'Jelleg: ellentmond']]) {
        t.push({ cimke: nev, pipa: M.madzagJelleg(madzag) === ertek, tett: () => valtoztat((dd) => M.jellegBeallit(dd, id, ertek)) });
      }
      t.push({ elvalaszto: true });
      szinSor(t, madzag, (sz) => madzagSzinValt(id, sz), true);
    } else if (madzag) {
      t.push({ cimke: 'Gyerek-kártya visszahúzása a szülőbe', ikon: 'ag', tett: () => valtoztat((dd) => M.gyerekVissza(dd, madzag.b.kartya)) });
    }
    t.push({ cimke: m.classList.contains('ag') ? 'Ág leválasztása' : 'Madzag törlése', veszely: true, tett: kijeloltTorol });
  } else if (tu) {
    const id = tu.dataset.id;
    const elem = M.tuKeres(d, id);
    kijelol([id]);
    t.push({ cimke: 'Átnevezés', tett: () => tuAtnevez(id) });
    t.push({ cimke: fokuszban() ? 'Fókusz ki' : 'Fókusz: ez és ami hozzá van kötve', tett: () => (fokuszban() ? fokuszKi() : fokuszBe(id)) });
    const meret = M.tuMeret(elem);
    t.push({ elvalaszto: true });
    for (const [ertek, nev] of [['fo', 'Méret: fő téma'], ['tema', 'Méret: téma'], ['jelzo', 'Méret: jelző']]) {
      t.push({ cimke: nev, pipa: meret === ertek, tett: () => tuMeretValt(id, ertek) });
    }
    t.push({ elvalaszto: true });
    szinSor(t, elem, (sz) => tuSzinValt(id, sz), false);
    t.push({ cimke: elem && elem.rogzitett ? 'Rögzítés feloldása' : 'Rögzítés a helyén', ikon: 'lakat', tett: () => rogzitValt(id) });
    t.push({ elvalaszto: true });
    t.push({ cimke: 'Tű törlése', veszely: true, tett: kijeloltTorol });
  } else if (k) {
    const kId = k.dataset.id;
    const kartya = M.kartyaKeres(d, kId);
    if (!A.kijelolt.has(kId)) kijelol([kId]);
    const kutat = (pontId) => A.kampok.kutatastKer && A.kampok.kutatastKer(kId, pontId);
    const lEl = cel.closest('.l');
    if (lEl) { // link-csempén: a link saját tettei
      const lId = lEl.dataset.link;
      t.push({ cimke: 'Megnyitás', ikon: 'kinyit', tett: () => lEl.click() });
      t.push({ cimke: 'Link frissítése (cím, kép)', tett: () => A.kampok.linkFrissit && A.kampok.linkFrissit(kId, lId) });
      t.push({ cimke: 'Link levétele', veszely: true, tett: () => valtoztat((dd) => { const kk = M.kartyaKeres(dd, kId); if (kk) kk.linkek = kk.linkek.filter((x) => x.id !== lId); }) });
      t.push({ elvalaszto: true });
    }
    if (p) {
      const pId = p.dataset.id;
      const pont = M.pontKeres(d, kId, pId);
      for (const j of d.jelolesek || []) {
        t.push({ cimke: `Alpont: ${j.nev.toLowerCase()}`, ikon: j.id === 'kutatas' ? 'nagyito' : null, pipa: (pont.jelolesek || []).includes(j.id), tett: () => jelolesValt(kId, pId, j.id) });
      }
      t.push(kutasdTetel('Alpont: kutasd ki', () => kutat(pId)));
      if (!M.gyerekKartya(d, kId, pId)) t.push({ cimke: 'Kihúzás gyerek-kártyává', ikon: 'ag', tett: () => kihuzMellette(kId, pId) });
      t.push({ cimke: 'Alpont törlése', veszely: true, tett: () => valtoztat((dd) => M.pontTorol(dd, kId, pId)) });
      t.push({ elvalaszto: true });
    }
    for (const j of d.jelolesek || []) {
      t.push({ cimke: `Kártya: ${j.nev.toLowerCase()}`, ikon: j.id === 'kutatas' ? 'nagyito' : null, pipa: (kartya.jelolesek || []).includes(j.id), tett: () => jelolesValt(kId, null, j.id) });
    }
    t.push(kutasdTetel('Kártya: kutasd ki', () => kutat(null)));
    if (A.kutatas.tilt && !A.kutatas.ellenorzes) t.push({ megjegyzes: HIANY_SZOVEG });
    t.push({ cimke: fokuszban() ? 'Fókusz ki' : 'Fókusz: ez és ami hozzá van kötve', tett: () => (fokuszban() ? fokuszKi() : fokuszBe(kId)) });
    if (M.szuloPont(d, kId)) t.push({ cimke: 'Visszahúzás a szülő kártyába', ikon: 'ag', tett: () => valtoztat((dd) => M.gyerekVissza(dd, kId)) });
    t.push({ cimke: 'Új alpont', ikon: 'plusz', tett: () => { const uj = valtoztat((dd) => M.pontBeszur(dd, kId, null, {})); if (uj) fokusz(kId, uj.id, 0); } });
    t.push({ cimke: 'Link vagy mappa csatolása…', ikon: 'link', tett: () => A.kampok.linkKer && A.kampok.linkKer(kId, e.clientX, e.clientY) });
    t.push({ cimke: kartya.rogzitett ? 'Rögzítés feloldása' : 'Rögzítés a helyén', ikon: 'lakat', tett: () => rogzitValt(kId) });
    t.push({ elvalaszto: true });
    t.push({ cimke: A.kijelolt.size > 1 ? `Keret a kijelöltek köré (${A.kijelolt.size})` : 'Keret a kártya köré', tett: () => keretKijeloltekKore() });
    t.push({ cimke: A.kijelolt.size > 1 ? 'Új tábla a kijelöltekből…' : 'Új tábla ebből a kártyából…', ikon: 'plusz', tett: () => ujTabla(Array.from(A.kijelolt)) });
    t.push({ elvalaszto: true });
    t.push({ cimke: A.kijelolt.size > 1 ? `A kijelöltek törlése (${A.kijelolt.size})` : 'Kártya törlése', veszely: true, tett: kijeloltTorol });
  } else {
    t.push({ cimke: 'Új kártya ide', ikon: 'plusz', tett: () => ujKartyaItt(v.x - M.ALAP_SZEL / 2, v.y - 22) });
    t.push({ cimke: 'Új tű ide', ikon: 'tu', tett: () => ujTuItt(v.x, v.y) });
    t.push({ cimke: 'Új keret ide', tett: () => ujKeretItt(v.x, v.y) });
    t.push({ elvalaszto: true });
    t.push({ cimke: 'Minden látszik', ikon: 'mind', tett: mindLatszik });
  }
  A.kampok.menuNyit(e.clientX, e.clientY, t);
}

// ── görgő, csippentés ──────────────────────────────────────────────────────

function gorgo(e) {
  e.preventDefault();
  const { tabla } = retegek();
  const r = tabla.getBoundingClientRect();
  const px = e.clientX - r.left;
  const py = e.clientY - r.top;
  const most = nezetCel();
  if (e.ctrlKey) {
    // csippentés a tapipadon (a böngésző Ctrl-os görgőként jelenti): az ujjat követi, azonnal
    if (gesztus !== null) return; // a WebKit-csippentést a gesture-események viszik
    const kitevo = -e.deltaY * (e.deltaMode === 1 ? 0.05 : 0.002) * 10;
    nezetMozgat(G.nagyit(most, px, py, most.z * 2 ** G.korlat(kitevo, -1, 1)), { azonnal: true });
    return;
  }
  if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
    // Shift + görgő vagy oldalra görgetés: tologatás (az ujjat követi, azonnal)
    const lep = e.deltaMode === 1 ? 16 : 1;
    let dx = e.deltaX * lep;
    let dy = e.shiftKey ? e.deltaY * lep : 0;
    if (e.shiftKey && !dx) { dx = dy; dy = 0; }
    nezetMozgat({ z: most.z, tx: most.tx - dx, ty: most.ty - dy }, { azonnal: true });
    return;
  }
  // a görgő nagyít, az egér alatti pont a helyén marad; a lépések a cél-nézetre halmozódnak, a mozgás sima
  nezetMozgat(G.nagyit(most, px, py, most.z * 2 ** G.gorgoKitevo(e.deltaY, e.deltaMode)));
}

function gesztusKezd(e) { e.preventDefault(); gesztus = A.nezet.z; }
function gesztusValt(e) {
  e.preventDefault();
  if (gesztus === null) return;
  const r = retegek().tabla.getBoundingClientRect();
  A.nezet = G.nagyit(A.nezet, e.clientX - r.left, e.clientY - r.top, gesztus * e.scale);
  nezetAlkalmaz();
  jelez('nezet');
}
function gesztusVeg(e) { e.preventDefault(); gesztus = null; }

// ── billentyűk ─────────────────────────────────────────────────────────────

function billentyu(e) {
  if (e.isComposing || e.defaultPrevented) return;
  const mod = e.metaKey || e.ctrlKey;
  if (mod && (e.key === '=' || e.key === '+')) { e.preventDefault(); nagyitLepes(1.25); return; }
  if (mod && e.key === '-') { e.preventDefault(); nagyitLepes(0.8); return; }
  if (mod && e.key === '0') { e.preventDefault(); nagyitasBeallit(1); return; }
  if (bevitelben()) return;

  if (mod && e.key.toLowerCase() === 'z') { e.preventDefault(); if (e.shiftKey) ujra(); else visszavon(); return; }
  if (mod && e.key.toLowerCase() === 'y') { e.preventDefault(); ujra(); return; }
  if (mod && e.key.toLowerCase() === 'a') { e.preventDefault(); kijelol([...A.doc.kartyak.map((k) => k.id), ...A.doc.tuk.map((t) => t.id)]); return; }
  if (mod || e.altKey) return;

  if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); kijeloltTorol(); return; }
  if (e.key === 'Escape') {
    if (A.kampok.menuZar) A.kampok.menuZar();
    if (A.mod) tuMod(false);
    kijelol([]);
    return;
  }
  if (e.key === 'Enter' && A.kijelolt.size === 1) {
    const id = Array.from(A.kijelolt)[0];
    if (M.kartyaKeres(A.doc, id)) { e.preventDefault(); fokusz(id, 'cim', 'vege'); } else if (M.tuKeres(A.doc, id)) { e.preventDefault(); tuAtnevez(id); }
    return;
  }
  if (e.key === 'n' || e.key === 'N') { e.preventDefault(); const v = egerVagyKozep(); ujKartyaItt(v.x - M.ALAP_SZEL / 2, v.y - 22); return; }
  if (e.key === 't' || e.key === 'T') { e.preventDefault(); tuMod(); return; }
  if (e.key === '?') { e.preventDefault(); if (A.kampok.sugoValt) A.kampok.sugoValt(); return; }
  if (e.key === '!' || (e.shiftKey && e.code === 'Digit1')) { e.preventDefault(); mindLatszik(); }
}

// ── bekötés ────────────────────────────────────────────────────────────────

export function kezelesInit() {
  const { tabla } = retegek();
  tabla.addEventListener('pointerdown', le);
  tabla.addEventListener('pointermove', mozog);
  tabla.addEventListener('pointerup', fel);
  tabla.addEventListener('pointercancel', megszakit);
  tabla.addEventListener('pointerleave', () => { A.eger.bent = false; });
  tabla.addEventListener('dblclick', dupla);
  tabla.addEventListener('click', kattint);
  tabla.addEventListener('contextmenu', helyiMenu);
  tabla.addEventListener('wheel', gorgo, { passive: false });
  tabla.addEventListener('gesturestart', gesztusKezd);
  tabla.addEventListener('gesturechange', gesztusValt);
  tabla.addEventListener('gestureend', gesztusVeg);
  document.addEventListener('keydown', billentyu);
}
