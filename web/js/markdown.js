// Kicsi, biztonságos Markdown-elemző: szövegből ADATFÁT ad, nem HTML-t.
// A hívó maga építi DOM-má (szövegcsomópontokkal), így nincs XSS-felület.
// Tiszta függvény, nincs DOM-hozzáférés. Futásidő a bemenet hosszával lineáris
// (a mélység korlátos: blokkoknál MAX_MELYSEG, inline-nál MAX_INLINE).

const MAX_MELYSEG = 8; // lista/idézet egymásba ágyazásának felső határa
const MAX_INLINE = 5; // kiemelés/link egymásba ágyazásának felső határa
const MAX_URL_CEL = 2000; // a (...) célrész ennél hosszabb nem link

// ---- URL-szűrő: CSAK http:// és https:// (minden más szöveg marad) ----
const URL_MINTA = /^https?:\/\/[^\s\u0000-\u001f\u007f-\u009f<>"`\\]+$/i;

export function biztonsagosUrl(url) {
  if (typeof url !== 'string' || url.length === 0 || url.length > 8000) return false;
  if (!URL_MINTA.test(url)) return false;
  try {
    const p = new URL(url).protocol;
    return p === 'http:' || p === 'https:';
  } catch {
    return false;
  }
}

// ---- karakter-segédek ----
function szokoz(c) { return c === ' ' || c === '\t' || c === '\n' || c === undefined; }
function betuSzam(c) {
  if (c === undefined) return false;
  const k = c.charCodeAt(0);
  if (k < 128) return (k >= 48 && k <= 57) || (k >= 65 && k <= 90) || (k >= 97 && k <= 122);
  return /[\p{L}\p{N}]/u.test(c);
}
function irasjel(k) { return (k >= 33 && k <= 47) || (k >= 58 && k <= 64) || (k >= 91 && k <= 96) || (k >= 123 && k <= 126); }

function elejeSzokoz(s) { let n = 0; while (n < s.length && s.charCodeAt(n) === 32) n++; return n; }

// ---- INLINE ----
function pushSz(ki, s) {
  if (!s) return;
  const u = ki[ki.length - 1];
  if (u && u.t === 'sz') u.s += s; else ki.push({ t: 'sz', s });
}

// A bemenet egyetlen ellenőrző menetben megkapja a párosított [] és () helyét.
function parosit(text, nyit, zar) {
  const par = new Int32Array(text.length).fill(-1);
  const verem = [];
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    if (c === 92) { i++; continue; }
    if (c === nyit) verem.push(i);
    else if (c === zar && verem.length) par[verem.pop()] = i;
  }
  return par;
}

function celToken(dest) {
  let d = dest.trim();
  if (d.startsWith('<')) {
    const v = d.indexOf('>');
    return v > 0 ? d.slice(1, v) : d;
  }
  for (let i = 0; i < d.length; i++) {
    const c = d[i];
    if (c === ' ' || c === '\t' || c === '\n') return d.slice(0, i);
  }
  return d;
}

function inline(text, melyseg, linkben) {
  const ki = [];
  const fmt = melyseg < MAX_INLINE;
  const n = text.length;
  let i = 0;
  let kezd = 0; // a még ki nem írt sima szöveg kezdete
  let szogletPar = null;
  let kerekPar = null;
  const nincsZaro = Object.create(null); // kulcs -> már nem található záró
  let backtickok = null; // hossz -> [pozíciók], mutatóval

  const ki_ = (vege) => { if (vege > kezd) pushSz(ki, text.slice(kezd, vege)); };

  function zaroKeres(ch, db, innen) {
    const kulcs = ch + db;
    if (nincsZaro[kulcs]) return -1;
    const c0 = ch.charCodeAt(0);
    let j = innen;
    while (j < n) {
      const c = text.charCodeAt(j);
      if (c === 92) { j += 2; continue; }
      if (c !== c0) { j++; continue; }
      let k = j;
      while (k < n && text.charCodeAt(k) === c0) k++;
      const hossz = k - j;
      let poz = -1;
      if (db === 1 && hossz === 1) poz = j;
      else if (db === 2 && hossz >= 2) poz = k - 2;
      if (poz > innen && !szokoz(text[poz - 1]) && !(ch === '_' && betuSzam(text[poz + db]))) return poz;
      j = k;
    }
    nincsZaro[kulcs] = true;
    return -1;
  }

  function kodKeres(hossz, innen) {
    if (!backtickok) {
      backtickok = new Map();
      let j = 0;
      while (j < n) {
        if (text.charCodeAt(j) !== 96) { j++; continue; }
        let k = j;
        while (k < n && text.charCodeAt(k) === 96) k++;
        const h = k - j;
        let l = backtickok.get(h);
        if (!l) { l = { p: [], m: 0 }; backtickok.set(h, l); }
        l.p.push(j);
        j = k;
      }
    }
    const l = backtickok.get(hossz);
    if (!l) return -1;
    while (l.m < l.p.length && l.p[l.m] < innen) l.m++;
    return l.m < l.p.length ? l.p[l.m] : -1;
  }

  while (i < n) {
    const c = text.charCodeAt(i);
    switch (c) {
      case 92: { // \
        if (i + 1 < n && irasjel(text.charCodeAt(i + 1))) { ki_(i); kezd = i + 1; i += 2; } else i++;
        break;
      }
      case 10: { // kemény sortörés (a bekezdés-összefűzőtől)
        ki_(i); ki.push({ t: 'tores' }); i++; kezd = i;
        break;
      }
      case 96: { // `
        let k = i;
        while (k < n && text.charCodeAt(k) === 96) k++;
        const hossz = k - i;
        const z = kodKeres(hossz, k);
        if (z < 0) { i = k; break; }
        let s = text.slice(k, z).replace(/\n/g, ' ');
        if (s.length > 2 && s[0] === ' ' && s[s.length - 1] === ' ' && s.trim() !== '') s = s.slice(1, -1);
        ki_(i); ki.push({ t: 'kodsz', s });
        i = z + hossz; kezd = i;
        break;
      }
      case 42: case 95: { // * _
        const ch = c === 42 ? '*' : '_';
        let k = i;
        while (k < n && text.charCodeAt(k) === c) k++;
        const r = k - i;
        if (!fmt) { i = k; break; }
        const db = r >= 2 ? 2 : 1;
        const elozo = i > 0 ? text[i - 1] : undefined;
        if (szokoz(text[k]) || (ch === '_' && betuSzam(elozo))) { i = k; break; }
        const z = zaroKeres(ch, db, k);
        if (z < 0) { i = k; break; }
        const belso = inline(text.slice(i + db, z), melyseg + 1, linkben);
        if (belso.length) {
          ki_(i);
          ki.push({ t: db === 2 ? 'eros' : 'dolt', sor: belso });
          i = z + db; kezd = i;
        } else i = k;
        break;
      }
      case 126: { // ~~
        let k = i;
        while (k < n && text.charCodeAt(k) === 126) k++;
        if (!fmt || k - i < 2 || szokoz(text[k])) { i = k; break; }
        const z = zaroKeres('~', 2, k);
        if (z < 0) { i = k; break; }
        const belso = inline(text.slice(i + 2, z), melyseg + 1, linkben);
        if (belso.length) {
          ki_(i); ki.push({ t: 'athuzott', sor: belso });
          i = z + 2; kezd = i;
        } else i = k;
        break;
      }
      case 33: // !
      case 91: { // [
        if (!fmt) { i++; break; }
        const kep = c === 33;
        const nyit = kep ? i + 1 : i;
        if (kep && text.charCodeAt(nyit) !== 91) { i++; break; }
        if (!szogletPar) szogletPar = parosit(text, 91, 93);
        const m = szogletPar[nyit];
        if (m < 0) { i = nyit + 1; break; }
        // [[wiki]]
        if (!kep && text.charCodeAt(i + 1) === 91 && szogletPar[i + 1] === m - 1 && m - 1 > i + 2) {
          const bel = text.slice(i + 2, m - 1);
          const cso = bel.indexOf('|');
          const cel = (cso >= 0 ? bel.slice(0, cso) : bel).trim();
          const mutat = (cso >= 0 ? bel.slice(cso + 1) : bel).trim();
          if (cel) {
            ki_(i);
            ki.push(mutat && mutat !== cel ? { t: 'wiki', s: mutat, cel } : { t: 'wiki', s: cel, cel });
            i = m + 1; kezd = i;
            break;
          }
        }
        if (linkben && !kep) { i++; break; }
        if (text.charCodeAt(m + 1) === 40) {
          if (!kerekPar) kerekPar = parosit(text, 40, 41);
          const p = kerekPar[m + 1];
          if (p > 0 && p - (m + 2) <= MAX_URL_CEL) {
            const url = celToken(text.slice(m + 2, p));
            if (biztonsagosUrl(url)) {
              ki_(i);
              if (kep) {
                ki.push({ t: 'kep', alt: text.slice(nyit + 1, m).replace(/\n/g, ' '), url });
              } else {
                let sor = inline(text.slice(i + 1, m), melyseg + 1, true);
                if (!sor.length) sor = [{ t: 'sz', s: url }];
                ki.push({ t: 'link', sor, url });
              }
              i = p + 1; kezd = i;
              break;
            }
          }
        }
        i = nyit + 1; // elutasítva: sima szöveg, a belseje tovább elemződik
        break;
      }
      case 104: case 72: { // h H: csupasz http(s)://
        if (!fmt || linkben || (i > 0 && betuSzam(text[i - 1]))) { i++; break; }
        const elo = text.slice(i, i + 8).toLowerCase();
        if (!(elo.startsWith('http://') || elo.startsWith('https://'))) { i++; break; }
        let k = i;
        while (k < n) {
          const d = text.charCodeAt(k);
          if (d <= 32 || (d >= 127 && d <= 159) || d === 60 || d === 62 || d === 34 || d === 96 || d === 92) break;
          k++;
        }
        let ny = 0; let zr = 0;
        for (let j = i; j < k; j++) { const d = text.charCodeAt(j); if (d === 40) ny++; else if (d === 41) zr++; }
        while (k > i) {
          const ut = text[k - 1];
          if (ut === ')' && zr > ny) { zr--; k--; }
          else if ('.,;:!?\'*_~'.includes(ut)) k--;
          else break;
        }
        const url = text.slice(i, k);
        if (biztonsagosUrl(url)) {
          ki_(i); ki.push({ t: 'link', sor: [{ t: 'sz', s: url }], url });
          i = k; kezd = i;
        } else i = Math.max(k, i + 1);
        break;
      }
      default: i++;
    }
  }
  ki_(n);
  return ki;
}

// ---- BLOKKOK ----
function felosztSor(sor) {
  let s = sor.trim();
  if (s.startsWith('|')) s = s.slice(1);
  if (s.endsWith('|') && !s.endsWith('\\|')) s = s.slice(0, -1);
  const cellak = [];
  let akt = '';
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (c === '\\' && s[i + 1] === '|') { akt += '|'; i++; }
    else if (c === '|') { cellak.push(akt.trim()); akt = ''; }
    else akt += c;
  }
  cellak.push(akt.trim());
  return cellak;
}

function elvalasztoSor(sor) {
  if (sor.indexOf('-') < 0 || sor.indexOf('|') < 0) return null;
  const cellak = felosztSor(sor);
  for (const c of cellak) if (!/^:?-+:?$/.test(c)) return null;
  return cellak;
}

function tablaKezdet(sorok, i) {
  const s = sorok[i];
  if (i + 1 >= sorok.length || s.indexOf('|') < 0) return false;
  const e = elvalasztoSor(sorok[i + 1]);
  return !!e && e.length === felosztSor(s).length;
}

function vonalE(s) {
  const t = s.trim();
  if (t.length < 3) return false;
  const c = t[0];
  if (c !== '-' && c !== '*' && c !== '_') return false;
  let db = 0;
  for (let i = 0; i < t.length; i++) {
    const d = t[i];
    if (d === c) db++;
    else if (d !== ' ' && d !== '\t') return false;
  }
  return db >= 3;
}

function kerites(s) { // s: a sor behúzás nélkül -> null | {ch, hossz, info}
  const c = s[0];
  if (c !== '`' && c !== '~') return null;
  let k = 0;
  while (k < s.length && s[k] === c) k++;
  if (k < 3) return null;
  const info = s.slice(k).trim();
  if (c === '`' && info.indexOf('`') >= 0) return null;
  return { ch: c, hossz: k, info };
}

function cimsor(s) { // s: behúzás nélkül -> null | {szint, szoveg}
  let k = 0;
  while (k < s.length && s[k] === '#') k++;
  if (k < 1 || k > 6) return null;
  if (k < s.length && s[k] !== ' ' && s[k] !== '\t') return null;
  let t = s.slice(k).trim();
  let v = t.length;
  while (v > 0 && t[v - 1] === '#') v--;
  if (v < t.length && (v === 0 || t[v - 1] === ' ' || t[v - 1] === '\t')) t = t.slice(0, v).trimEnd();
  return { szint: k, szoveg: t };
}

function listaJel(sor) { // null | {lead, rendezett, szam, ci, szoveg}
  const lead = elejeSzokoz(sor);
  const c = sor[lead];
  let m;
  let rendezett = false;
  let szam = 0;
  if (c === '-' || c === '*' || c === '+') m = 1;
  else if (c >= '0' && c <= '9') {
    let d = lead;
    while (d < sor.length && d - lead < 9 && sor[d] >= '0' && sor[d] <= '9') d++;
    if (sor[d] !== '.' && sor[d] !== ')') return null;
    szam = parseInt(sor.slice(lead, d), 10);
    m = d - lead + 1;
    rendezett = true;
  } else return null;
  const utan = sor[lead + m];
  if (utan !== undefined && utan !== ' ' && utan !== '\t') return null;
  let sp = 0;
  while (lead + m + sp < sor.length && sor[lead + m + sp] === ' ') sp++;
  const rest = sor.slice(lead + m + sp);
  return { lead, rendezett, szam, ci: lead + m + (sp > 4 ? 1 : sp), szoveg: sp > 4 ? sor.slice(lead + m + 1) : rest };
}

function blokkKezdet(sorok, i, melyseg, bekezdesMegszakit) {
  const s = sorok[i].trimStart();
  if (s === '') return false;
  if (s[0] === '#' && cimsor(s)) return true;
  if (kerites(s)) return true;
  if (vonalE(s)) return true;
  if (melyseg < MAX_MELYSEG) {
    if (s[0] === '>') return true;
    const j = listaJel(sorok[i]);
    if (j && (!bekezdesMegszakit || (j.szoveg.trim() !== '' && (!j.rendezett || j.szam === 1)))) return true;
  }
  return tablaKezdet(sorok, i);
}

function csakEz(t, ch) { for (let i = 0; i < t.length; i++) if (t[i] !== ch) return false; return true; }

function sorKiegyenlit(s) { return s.replace(/^[ \t]+/, (m) => m.replace(/\t/g, '    ')); }

function listaElemez(sorok, i0, melyseg) {
  const elso = listaJel(sorok[i0]);
  const n0 = elso.lead;
  const rendezett = elso.rendezett;
  const elemek = [];
  let akt = null;
  let fuggo = 0;
  let i = i0;
  const n = sorok.length;
  const uj = (jel) => { akt = { ci: jel.ci, sorok: [jel.szoveg] }; elemek.push(akt); fuggo = 0; };
  while (i < n) {
    const sor = sorok[i];
    if (sor.trim() === '') { fuggo++; i++; continue; }
    const lead = elejeSzokoz(sor);
    const jel = listaJel(sor);
    if (akt && lead >= n0 + 2) {
      // behúzott: az aktuális elem folytatása
      for (let q = 0; q < fuggo; q++) akt.sorok.push('');
      fuggo = 0;
      akt.sorok.push(sor.slice(Math.min(lead, akt.ci)));
      i++;
      continue;
    }
    if (!akt) { uj(jel); i++; continue; }
    if (vonalE(sor)) break;
    if (jel) {
      if (jel.rendezett === rendezett) { uj(jel); i++; continue; }
      break;
    }
    if (lead > n0 && fuggo === 0) { akt.sorok.push(sor.trim()); i++; continue; }
    const s = sor.trimStart();
    if (fuggo > 0 || s[0] === '#' || s[0] === '>' || kerites(s) || tablaKezdet(sorok, i)) break;
    akt.sorok.push(s); // lusta folytatás
    i++;
  }
  const kimenet = elemek.map((e) => {
    let pipa = null;
    const e0 = e.sorok[0];
    if (e0.length >= 3 && e0[0] === '[' && e0[2] === ']' && (e0[1] === ' ' || e0[1] === 'x' || e0[1] === 'X') && (e0.length === 3 || e0[3] === ' ')) {
      pipa = e0[1] !== ' ';
      e.sorok[0] = e0.slice(3).trimStart();
    }
    const blokkok = blokkokElemez(e.sorok, melyseg + 1, Infinity, []).blokkok;
    let sor = [];
    if (blokkok.length && blokkok[0].t === 'bek') sor = blokkok.shift().sor;
    return { sor, pipa, gyerekek: blokkok };
  });
  return { blokk: { t: 'lista', rendezett, elemek: kimenet }, kovetkezo: i };
}

function blokkokElemez(sorok, melyseg, hatar, ki) {
  const n = sorok.length;
  let i = 0;
  let csonkolt = false;
  while (i < n) {
    if (sorok[i].trim() === '') { i++; continue; }
    if (ki.length >= hatar) { csonkolt = true; break; }
    const sor = sorok[i];
    const lead = elejeSzokoz(sor);
    const s = sor.slice(lead);

    const ker = kerites(s);
    if (ker) {
      const nyelv = ker.info.split(/\s/, 1)[0].replace(/[^\w+#.\-]/g, '').slice(0, 40);
      const tartalom = [];
      i++;
      while (i < n) {
        const t = sorok[i].trim();
        if (t.length >= ker.hossz && csakEz(t, ker.ch)) break;
        const l = Math.min(elejeSzokoz(sorok[i]), lead);
        tartalom.push(l ? sorok[i].slice(l) : sorok[i]);
        i++;
      }
      if (i < n) i++; // záró kerítés
      ki.push({ t: 'kod', nyelv, szoveg: tartalom.join('\n') });
      continue;
    }
    if (s[0] === '#') {
      const c = cimsor(s);
      if (c) { ki.push({ t: 'cim', szint: c.szint, sor: inline(c.szoveg, 0, false) }); i++; continue; }
    }
    if (vonalE(s)) { ki.push({ t: 'vonal' }); i++; continue; }
    if (melyseg < MAX_MELYSEG && s[0] === '>') {
      const bel = [];
      while (i < n && sorok[i].trimStart()[0] === '>') {
        let t = sorok[i].trimStart().slice(1);
        if (t[0] === ' ') t = t.slice(1);
        bel.push(t);
        i++;
      }
      ki.push({ t: 'idezet', blokkok: blokkokElemez(bel, melyseg + 1, Infinity, []).blokkok });
      continue;
    }
    if (melyseg < MAX_MELYSEG && listaJel(sor)) {
      const r = listaElemez(sorok, i, melyseg);
      ki.push(r.blokk);
      i = r.kovetkezo;
      continue;
    }
    if (tablaKezdet(sorok, i)) {
      const fej = felosztSor(sor);
      const oszlop = fej.length;
      const sorokKi = [];
      i += 2;
      while (i < n && sorok[i].trim() !== '' && sorok[i].indexOf('|') >= 0) {
        const c = felosztSor(sorok[i]);
        const sorCella = [];
        for (let q = 0; q < oszlop; q++) sorCella.push(inline(c[q] || '', 0, false));
        sorokKi.push(sorCella);
        i++;
      }
      ki.push({ t: 'tabla', fej: fej.map((x) => inline(x, 0, false)), sorok: sorokKi });
      continue;
    }
    // bekezdés
    const reszek = [];
    while (i < n && sorok[i].trim() !== '' && (reszek.length === 0 || !blokkKezdet(sorok, i, melyseg, true))) {
      let l = sorok[i].trim();
      let kemeny = false;
      if (l.endsWith('\\')) { kemeny = true; l = l.slice(0, -1); }
      else if (sorok[i].endsWith('  ')) kemeny = true;
      reszek.push(l, kemeny ? '\n' : ' ');
      i++;
    }
    reszek.pop(); // az utolsó elválasztó
    ki.push({ t: 'bek', sor: inline(reszek.join(''), 0, false) });
  }
  return { blokkok: ki, csonkolt };
}

export function mdElemez(szoveg, opciok) {
  if (typeof szoveg !== 'string' || szoveg === '') return { blokkok: [], csonkolt: false };
  try {
    const maxBlokk = opciok && typeof opciok === 'object' && opciok.maxBlokk !== undefined ? opciok.maxBlokk : 5000;
    const hatar = Number.isFinite(maxBlokk) && maxBlokk >= 0 ? Math.floor(maxBlokk) : 5000;
    let t = szoveg;
    if (t.charCodeAt(0) === 0xfeff) t = t.slice(1);
    const sorok = t.split(/\r\n|\r|\n/);
    for (let i = 0; i < sorok.length; i++) if (sorok[i].indexOf('\t') >= 0) sorok[i] = sorKiegyenlit(sorok[i]);
    const ki = [];
    let rest = sorok;
    if (sorok[0].trimEnd() === '---') {
      for (let j = 1; j < sorok.length; j++) {
        const z = sorok[j].trimEnd();
        if (z === '---' || z === '...') {
          if (hatar > 0) ki.push({ t: 'fejlec', szoveg: sorok.slice(1, j).join('\n') });
          rest = sorok.slice(j + 1);
          break;
        }
      }
    }
    const r = blokkokElemez(rest, 0, hatar, ki);
    return { blokkok: r.blokkok, csonkolt: r.csonkolt };
  } catch {
    return { blokkok: [], csonkolt: false };
  }
}
