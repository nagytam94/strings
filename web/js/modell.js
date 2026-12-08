// modell.js — a tábla tiszta adatműveletei (DOM nélkül; node-ból is tesztelhető).
// A séma a `redstring/1`; a szerver ugyanezt ellenőrzi.

export const FORMATUM = 'redstring/1';
export const MAX_SZINT = 3;
// a szerver határai — a felület ezeken belül marad, különben a mentést a szerver visszadobná
export const MAX_PONT = 300;
export const MAX_KARTYA = 2000;
export const MAX_TU = 2000;
export const MAX_MADZAG = 5000;
export const MAX_LINK = 50;
export const MAX_CIM = 500;      // kártyacím
export const MAX_SZOVEG = 4000;  // alpont szövege
export const MAX_CIMKE = 200;    // tű- és madzagcímke
export const ALAP_SZEL = 260;
export const MIN_SZEL = 160;
export const MAX_SZEL = 800;
export const MAX_KOORD = 10000000;   // a séma koordináta-határa (±) — a szerverével egyező
export const MAX_KERET = 60;         // keretek (csoportok) a táblán
export const MIN_KERET_SZ = 120;
export const MIN_KERET_M = 80;
export const MAX_KERET_MERET = 6000;
export const JELLEGEK = ['felteves', 'ellentmond'];   // a madzag jellege; a hiánya: sima kapcsolat
export const SZINEK = ['piros', 'narancs', 'sarga', 'zold', 'turkiz', 'kek', 'lila', 'szurke'];   // a tű és a madzag színe (zárt készlet; a szerver sémájával egyező)
export const SZIN_NEVEK = { piros: 'piros', narancs: 'narancs', sarga: 'sárga', zold: 'zöld', turkiz: 'türkiz', kek: 'kék', lila: 'lila', szurke: 'szürke' };

const ABC = 'abcdefghijklmnopqrstuvwxyz0123456789';

export function ujId(elotag) {
  const bajtok = new Uint8Array(10);
  if (globalThis.crypto && globalThis.crypto.getRandomValues) globalThis.crypto.getRandomValues(bajtok);
  else for (let i = 0; i < bajtok.length; i += 1) bajtok[i] = Math.floor(Math.random() * 256);
  let s = elotag;
  for (const b of bajtok) s += ABC[b % ABC.length];
  return s;
}

export function uresTabla(cim = 'Fő tábla') {
  return {
    formatum: FORMATUM,
    cim,
    nezet: { kx: 0, ky: 0, nagyitas: 1 },
    jelolesek: [{ id: 'kutatas', nev: 'Kutatást igényel' }],
    kartyak: [],
    tuk: [],
    madzagok: [],
  };
}

export const masol = (obj) => JSON.parse(JSON.stringify(obj));

/**
 * Szöveg a megadott hosszra vágva úgy, hogy a szerver elfogadja: a vágás nem tör ketté karaktert
 * (pl. emojit — az a JS-ben két egység), és párját vesztett fél-karakter sem marad benne.
 */
export function vag(szoveg, max) {
  let s = String(szoveg === null || szoveg === undefined ? '' : szoveg);
  if (s.length > max) {
    s = s.slice(0, max);
    const utolso = s.charCodeAt(s.length - 1);
    if (utolso >= 0xd800 && utolso <= 0xdbff) s = s.slice(0, -1); // a pár első fele maradt a végén
  }
  return typeof s.toWellFormed === 'function' ? s.toWellFormed() : s;
}

const kerek = (n) => Math.round(n * 100) / 100;

// ── keresés ────────────────────────────────────────────────────────────────

export const kartyaKeres = (doc, id) => doc.kartyak.find((k) => k.id === id) || null;
export const tuKeres = (doc, id) => doc.tuk.find((t) => t.id === id) || null;
export const madzagKeres = (doc, id) => doc.madzagok.find((m) => m.id === id) || null;
export const keretKeres = (doc, id) => (doc.keretek || []).find((c) => c.id === id) || null;

export function pontKeres(doc, kartyaId, pontId) {
  const k = kartyaKeres(doc, kartyaId);
  if (!k) return null;
  return k.pontok.find((p) => p.id === pontId) || null;
}

/** Egy azonosító fajtája a táblán: 'kartya' | 'tu' | 'madzag' | 'keret' | null. */
export function fajta(doc, id) {
  if (kartyaKeres(doc, id)) return 'kartya';
  if (tuKeres(doc, id)) return 'tu';
  if (madzagKeres(doc, id)) return 'madzag';
  if (keretKeres(doc, id)) return 'keret';
  return null;
}

// ── végpontok ──────────────────────────────────────────────────────────────

export function vegpontEgyezik(a, b) {
  if (!a || !b) return false;
  if (a.tu || b.tu) return a.tu === b.tu;
  return a.kartya === b.kartya && (a.pont || null) === (b.pont || null);
}

export function vegpontErvenyes(doc, v) {
  if (!v || typeof v !== 'object') return false;
  if (v.tu) return !!tuKeres(doc, v.tu);
  if (!v.kartya) return false;
  const k = kartyaKeres(doc, v.kartya);
  if (!k) return false;
  return v.pont ? k.pontok.some((p) => p.id === v.pont) : true;
}

const vegpontMasolat = (v) => (v.tu ? { tu: v.tu } : v.pont ? { kartya: v.kartya, pont: v.pont } : { kartya: v.kartya });

/** A végpont olvasható neve (a szerver `vegpont_neve` függvényével egyező alak). */
export function vegpontNeve(doc, v) {
  if (v.tu) {
    const t = tuKeres(doc, v.tu);
    return `tű „${(t && t.cimke) || '(névtelen)'}”`;
  }
  const k = kartyaKeres(doc, v.kartya);
  const cim = (k && k.cim) || '(névtelen kártya)';
  if (!v.pont) return `„${cim}”`;
  const p = k && k.pontok.find((x) => x.id === v.pont);
  let sz = (p && p.szoveg) || '';
  if (sz.length > 60) sz = `${sz.slice(0, 60)}…`;
  return `„${cim} › ${sz}”`;
}

// ── létrehozás ─────────────────────────────────────────────────────────────

export function ujKartya(doc, x, y, adat = {}) {
  if (doc.kartyak.length >= MAX_KARTYA) return null;
  const k = {
    id: ujId('k-'),
    x: kerek(x),
    y: kerek(y),
    szel: adat.szel || ALAP_SZEL,
    cim: vag(adat.cim, MAX_CIM),
    jelolesek: [],
    pontok: (adat.pontok || []).slice(0, MAX_PONT).map((p) => ({ id: ujId('p-'), szoveg: vag(p.szoveg, MAX_SZOVEG), szint: p.szint || 0, jelolesek: [] })),
    linkek: [],
  };
  szintRendez(k);
  doc.kartyak.push(k);
  return k;
}

export function ujTu(doc, x, y, cimke = '') {
  if (doc.tuk.length >= MAX_TU) return null;
  const t = { id: ujId('t-'), x: kerek(x), y: kerek(y), cimke: vag(cimke, MAX_CIMKE) };
  doc.tuk.push(t);
  return t;
}

/** Új madzag a és b között; null, ha a két vég azonos, érvénytelen, vagy már van ilyen (bármelyik irányban). */
export function ujMadzag(doc, a, b, fajtaNev = 'madzag') {
  if (!vegpontErvenyes(doc, a) || !vegpontErvenyes(doc, b) || vegpontEgyezik(a, b)) return null;
  if (doc.madzagok.length >= MAX_MADZAG) return null;
  const van = doc.madzagok.some(
    (m) => (m.fajta || 'madzag') === fajtaNev
      && ((vegpontEgyezik(m.a, a) && vegpontEgyezik(m.b, b)) || (vegpontEgyezik(m.a, b) && vegpontEgyezik(m.b, a))),
  );
  if (van) return null;
  const m = { id: ujId('m-'), a: vegpontMasolat(a), b: vegpontMasolat(b), cimke: '', fajta: fajtaNev };
  doc.madzagok.push(m);
  return m;
}

// ── a madzag jellege ───────────────────────────────────────────────────────

/** A madzag jellege: 'kapcsolat' (az alap — a mező nem tárolódik) | 'felteves' | 'ellentmond'. Az ágnak nincs jellege. */
export const madzagJelleg = (m) => (m && m.fajta !== 'ag' && JELLEGEK.includes(m.jelleg) ? m.jelleg : 'kapcsolat');

export function jellegBeallit(doc, madzagId, jelleg) {
  const m = madzagKeres(doc, madzagId);
  const cel = JELLEGEK.includes(jelleg) ? jelleg : 'kapcsolat';
  if (!m || m.fajta === 'ag' || madzagJelleg(m) === cel) return false;
  if (cel === 'kapcsolat') delete m.jelleg; else m.jelleg = cel;
  delete m.uj;
  return true;
}

// ── a tű és a madzag színe ─────────────────────────────────────────────────

/** Ismert szín-kulcs-e (a zárt készletből). */
export const szinErvenyes = (s) => typeof s === 'string' && SZINEK.includes(s);

/** A tű színe: a hiánya (vagy ismeretlen érték) = piros. */
export const tuSzin = (t) => (t && szinErvenyes(t.szin) ? t.szin : 'piros');

/**
 * A madzag TÉNYLEGES színe: a kimondott `szin` (a `piros` is) › a tű `a` vége › a tű `b` vége › piros.
 * `forras`: 'sajat' (kimondott) | 'tu' (a tűtől örökölt) | 'alap' (nincs semmi: a mai piros kinézet, az `ellentmond` sötétje is).
 * Az ágnak nincs színe (sötét cérna): null.
 */
export function madzagSzin(doc, m) {
  if (!m || m.fajta === 'ag') return null;
  if (szinErvenyes(m.szin)) return { szin: m.szin, forras: 'sajat' };
  for (const v of [m.a, m.b]) {
    const t = v && v.tu ? tuKeres(doc, v.tu) : null;
    if (t) { const sz = tuSzin(t); return { szin: sz, forras: sz === 'piros' ? 'alap' : 'tu' }; }
  }
  return { szin: 'piros', forras: 'alap' };
}

/** A tű színének beállítása; `piros` = a mező törlése (a tűn a piros a hiány). Igaz, ha változott. */
export function tuSzinBeallit(doc, tuId, szin) {
  const t = tuKeres(doc, tuId);
  if (!t || !szinErvenyes(szin) || tuSzin(t) === szin) return false;
  if (szin === 'piros') delete t.szin; else t.szin = szin;
  return true;
}

/** A madzag színének beállítása; null = automatikus (a mező törlése); a `piros` tárolódik. Az ágnak nincs színe. */
export function madzagSzinBeallit(doc, madzagId, szin) {
  const m = madzagKeres(doc, madzagId);
  if (!m || m.fajta === 'ag') return false;
  if (szin === null || szin === undefined) {
    if (!('szin' in m)) return false;
    delete m.szin;
    delete m.uj;
    return true;
  }
  if (!szinErvenyes(szin) || m.szin === szin) return false;
  m.szin = szin;
  delete m.uj;
  return true;
}

// ── keretek (csoportok) ────────────────────────────────────────────────────

const keretMeret = (n, min) => Math.max(min, Math.min(MAX_KERET_MERET, Math.round(Number(n) || 0)));

/** Új keret; null, ha a tábla megtelt. A méret a határok közé kerül. */
export function ujKeret(doc, x, y, sz, m, cim = '') {
  if (!Array.isArray(doc.keretek)) doc.keretek = [];
  if (doc.keretek.length >= MAX_KERET) return null;
  const c = { id: ujId('c-'), x: kerek(x), y: kerek(y), sz: keretMeret(sz, MIN_KERET_SZ), m: keretMeret(m, MIN_KERET_M), cim: vag(cim, MAX_CIM) };
  doc.keretek.push(c);
  return c;
}

export function keretAtmeretez(doc, id, sz, m) {
  const c = keretKeres(doc, id);
  if (!c) return false;
  const ujSz = keretMeret(sz, MIN_KERET_SZ);
  const ujM = keretMeret(m, MIN_KERET_M);
  if (c.sz === ujSz && c.m === ujM) return false;
  c.sz = ujSz; c.m = ujM;
  return true;
}

/** Melyik keretben van az (x, y) pont: a `keretek[]` sorrendjében az ELSŐ találat id-je, vagy null. */
export function keretPontban(doc, x, y) {
  const c = (doc.keretek || []).find((k) => x >= k.x && x <= k.x + k.sz && y >= k.y && y <= k.y + k.m);
  return c ? c.id : null;
}

/**
 * A keret tagjai — LEVEZETETT, nem tárolt (a szerver ugyanezt a szabályt használja): kártya akkor tag, ha a felső
 * élének közepe a keretben van; tű akkor, ha a pontja. Egymást fedő kereteknél a lista szerinti első keret nyer.
 */
export function keretTagok(doc, keretId) {
  return {
    kartyak: doc.kartyak.filter((k) => keretPontban(doc, k.x + (k.szel || ALAP_SZEL) / 2, k.y) === keretId).map((k) => k.id),
    tuk: doc.tuk.filter((t) => keretPontban(doc, t.x, t.y) === keretId).map((t) => t.id),
  };
}

// ── javaslat (kutatásból született kártya) ─────────────────────────────────

/** A javaslat elfogadása: a kártya rendes kártya lesz (a `javaslat` és az `uj` jelző lekerül). Igaz, ha változott. */
export function javaslatElfogad(doc, kartyaId) {
  const k = kartyaKeres(doc, kartyaId);
  if (!k || !k.javaslat) return false;
  delete k.javaslat;
  delete k.uj;
  return true;
}

// ── pontok ─────────────────────────────────────────────────────────────────

/** A szinteket rendbe teszi: az első pont 0. szintű, és egyik sem lép egynél többet beljebb az előzőnél. */
export function szintRendez(k) {
  let elozo = -1;
  for (const p of k.pontok) {
    let sz = Number.isInteger(p.szint) ? p.szint : 0;
    sz = Math.max(0, Math.min(MAX_SZINT, sz, elozo + 1));
    p.szint = sz;
    elozo = sz;
  }
}

/** Az i. pont leszármazottainak indexei (a közvetlenül utána álló, nála beljebb húzott pontok). */
export function leszarmazottak(pontok, i) {
  const ki = [];
  const alap = pontok[i].szint;
  for (let j = i + 1; j < pontok.length && pontok[j].szint > alap; j += 1) ki.push(j);
  return ki;
}

/** Új pont a megadott pont UTÁN (null: a lista végére; '' : a lista elejére). */
export function pontBeszur(doc, kartyaId, utanPontId, adat = {}) {
  const k = kartyaKeres(doc, kartyaId);
  if (!k || k.pontok.length >= MAX_PONT) return null;
  const p = { id: ujId('p-'), szoveg: vag(adat.szoveg, MAX_SZOVEG), szint: adat.szint || 0, jelolesek: [] };
  if (utanPontId === '') k.pontok.unshift(p);
  else {
    const i = utanPontId ? k.pontok.findIndex((x) => x.id === utanPontId) : -1;
    if (i < 0) k.pontok.push(p);
    else k.pontok.splice(i + 1, 0, p);
  }
  szintRendez(k);
  return p;
}

/** Pont törlése a rákötött madzagokkal együtt; a leszármazottak maradnak (a szintjük rendeződik). */
export function pontTorol(doc, kartyaId, pontId) {
  const k = kartyaKeres(doc, kartyaId);
  if (!k) return false;
  const i = k.pontok.findIndex((p) => p.id === pontId);
  if (i < 0) return false;
  k.pontok.splice(i, 1);
  szintRendez(k);
  doc.madzagok = doc.madzagok.filter((m) => !(m.a.pont === pontId && m.a.kartya === kartyaId) && !(m.b.pont === pontId && m.b.kartya === kartyaId));
  return true;
}

/** Beljebb (+1) / kijjebb (−1) húzás a leszármazottakkal együtt. Igaz, ha változott. */
export function behuz(doc, kartyaId, pontId, irany) {
  const k = kartyaKeres(doc, kartyaId);
  if (!k) return false;
  const i = k.pontok.findIndex((p) => p.id === pontId);
  if (i < 0) return false;
  const p = k.pontok[i];
  const csoport = [i, ...leszarmazottak(k.pontok, i)];
  if (irany > 0) {
    if (i === 0 || p.szint >= k.pontok[i - 1].szint + 1) return false;
    if (csoport.some((j) => k.pontok[j].szint + 1 > MAX_SZINT)) return false;
  } else if (p.szint === 0) return false;
  for (const j of csoport) k.pontok[j].szint += irany > 0 ? 1 : -1;
  return true;
}

/**
 * Alpont áthelyezése a kártyán belül a leszármazottaival együtt: az `eleId` pont ELÉ kerül (null: a lista végére).
 * A mozgatott pont a célhely szintjét veszi fel (a lista végén a legfelső szintet), a leszármazottai vele tolódnak.
 * Igaz, ha változott.
 */
export function pontAthelyez(doc, kartyaId, pontId, eleId) {
  const k = kartyaKeres(doc, kartyaId);
  if (!k) return false;
  const i = k.pontok.findIndex((p) => p.id === pontId);
  if (i < 0) return false;
  const mozgo = [i, ...leszarmazottak(k.pontok, i)].map((j) => k.pontok[j]);
  if (eleId && mozgo.some((p) => p.id === eleId)) return false; // önmaga (vagy a saját leszármazottja) elé nem tehető
  const elotte = JSON.stringify(k.pontok.map((p) => [p.id, p.szint]));
  const maradek = k.pontok.filter((p) => !mozgo.includes(p));
  const hely = eleId ? maradek.findIndex((p) => p.id === eleId) : maradek.length;
  if (hely < 0) return false;
  const delta = (eleId ? maradek[hely].szint : 0) - mozgo[0].szint;
  for (const p of mozgo) p.szint = Math.max(0, Math.min(MAX_SZINT, p.szint + delta));
  maradek.splice(hely, 0, ...mozgo);
  k.pontok = maradek;
  szintRendez(k);
  return JSON.stringify(k.pontok.map((p) => [p.id, p.szint])) !== elotte;
}

/** A kártya és a SAJÁT alpontja közé madzag nem köthető: az ilyet (áthelyezés után keletkezhet) kidobja. */
function sajatKartyaSzur(doc) {
  doc.madzagok = doc.madzagok.filter((m) => m.a.tu || m.b.tu || m.a.kartya !== m.b.kartya || (m.a.pont && m.b.pont));
}

/** A kártya ágakon lelógó leszármazott kártyái (önmagával együtt). */
function agLeszarmazottak(doc, kartyaId, ki = new Set()) {
  if (ki.has(kartyaId)) return ki;
  ki.add(kartyaId);
  for (const m of doc.madzagok) if (m.fajta === 'ag' && m.a.kartya === kartyaId) agLeszarmazottak(doc, m.b.kartya, ki);
  return ki;
}

/**
 * Alpont áthelyezése MÁSIK kártyára a leszármazottaival együtt: a cél `eleId` pontja ELÉ kerül (null: a végére).
 * A rákötött madzagok és az ágak (a gyerek-kártyák) vele mennek. Nem tehető a saját gyerek-kártyájára (vagy annak
 * leszármazottjára), és megtelt kártyára sem. Ugyanazon a kártyán belül a `pontAthelyez` dolgozik. Igaz, ha változott.
 */
export function pontAtKartyara(doc, honnanId, pontId, celId, eleId = null) {
  if (honnanId === celId) return pontAthelyez(doc, honnanId, pontId, eleId);
  const honnan = kartyaKeres(doc, honnanId);
  const cel = kartyaKeres(doc, celId);
  if (!honnan || !cel) return false;
  const i = honnan.pontok.findIndex((p) => p.id === pontId);
  if (i < 0) return false;
  const mozgo = [i, ...leszarmazottak(honnan.pontok, i)].map((j) => honnan.pontok[j]);
  if (cel.pontok.length + mozgo.length > MAX_PONT) return false;
  for (const p of mozgo) {
    const gy = gyerekKartya(doc, honnanId, p.id);
    if (gy && agLeszarmazottak(doc, gy).has(celId)) return false; /* kör lenne az ágakban */
  }
  const hely = eleId ? cel.pontok.findIndex((p) => p.id === eleId) : cel.pontok.length;
  if (hely < 0) return false;
  const delta = (eleId ? cel.pontok[hely].szint : 0) - mozgo[0].szint;
  honnan.pontok = honnan.pontok.filter((p) => !mozgo.includes(p));
  for (const p of mozgo) p.szint = Math.max(0, Math.min(MAX_SZINT, p.szint + delta));
  cel.pontok.splice(hely, 0, ...mozgo);
  szintRendez(honnan);
  szintRendez(cel);
  const idk = new Set(mozgo.map((p) => p.id));
  for (const m of doc.madzagok) {
    for (const veg of [m.a, m.b]) if (veg.kartya === honnanId && veg.pont && idk.has(veg.pont)) veg.kartya = celId;
  }
  sajatKartyaSzur(doc);
  tisztit(doc);
  return true;
}

// ── kihúzás: alpontból gyerek-kártya ───────────────────────────────────────

/** Van-e már a pontból induló ág (azaz ki van-e húzva gyerek-kártyává)? A gyerek id-jét adja, vagy null. */
export function gyerekKartya(doc, kartyaId, pontId) {
  const m = doc.madzagok.find((x) => x.fajta === 'ag' && x.a.kartya === kartyaId && x.a.pont === pontId);
  return m ? m.b.kartya : null;
}

/** A kártya szülője: {kartya, pont} vagy null (az ág az egyetlen forrás). */
export function szuloPont(doc, kartyaId) {
  const m = doc.madzagok.find((x) => x.fajta === 'ag' && x.b.kartya === kartyaId && !x.b.pont);
  return m ? { kartya: m.a.kartya, pont: m.a.pont } : null;
}

/**
 * Az alpontból gyerek-kártya lesz az (x, y) helyen: a címe a pont szövege (a kártyacím hosszáig), a pontjai a pont leszármazottai
 * (a szülőről átköltöznek, a rájuk kötött madzagokkal együtt); a pont a szülőn marad, és ág köti a gyerekhez.
 * Az új kártya id-jét adja; null, ha a pont nincs meg, vagy már ki van húzva.
 */
export function kihuz(doc, kartyaId, pontId, x, y) {
  const k = kartyaKeres(doc, kartyaId);
  if (!k) return null;
  const i = k.pontok.findIndex((p) => p.id === pontId);
  if (i < 0 || gyerekKartya(doc, kartyaId, pontId)) return null;
  if (doc.kartyak.length >= MAX_KARTYA || doc.madzagok.length >= MAX_MADZAG) return null;
  const p = k.pontok[i];
  const lesz = leszarmazottak(k.pontok, i);
  const koltozok = lesz.map((j) => k.pontok[j]);
  const alap = p.szint + 1;
  const gyerek = {
    id: ujId('k-'),
    x: kerek(x),
    y: kerek(y),
    szel: k.szel || ALAP_SZEL,
    cim: vag(p.szoveg, MAX_CIM),
    jelolesek: [],
    pontok: koltozok.map((q) => ({ ...q, szint: Math.max(0, q.szint - alap) })),
    linkek: [],
  };
  szintRendez(gyerek);
  if (lesz.length) k.pontok.splice(lesz[0], lesz.length);
  const koltozoIdk = new Set(koltozok.map((q) => q.id));
  for (const m of doc.madzagok) {
    for (const veg of [m.a, m.b]) {
      if (veg.kartya === kartyaId && veg.pont && koltozoIdk.has(veg.pont)) veg.kartya = gyerek.id;
    }
  }
  doc.kartyak.push(gyerek);
  doc.madzagok.push({ id: ujId('m-'), a: { kartya: kartyaId, pont: pontId }, b: { kartya: gyerek.id }, cimke: '', fajta: 'ag' });
  return gyerek.id;
}

/**
 * A gyerek-kártya visszahúzása a szülőjébe (a `kihuz` fordítottja): a gyerek pontjai a szülő alpontja alá kerülnek
 * (eggyel beljebb), a címe az alpont szövege lesz, a linkjei és a jelölései átkerülnek, a gyerekre kötött madzagok
 * az alpontra kötődnek át, a gyerek-kártya és az ága megszűnik. Hamis, ha nincs szülője, vagy nem fér vissza.
 */
export function gyerekVissza(doc, gyerekId) {
  const sz = szuloPont(doc, gyerekId);
  const gy = kartyaKeres(doc, gyerekId);
  const szulo = sz ? kartyaKeres(doc, sz.kartya) : null;
  if (!sz || !gy || !szulo) return false;
  const i = szulo.pontok.findIndex((p) => p.id === sz.pont);
  if (i < 0) return false;
  const p = szulo.pontok[i];
  // A gyerek címe a kihúzáskor az alpont szövegének ELEJE volt (a kártyacím határára vágva). Ha a kettő már nem ez a
  // pár, valamelyiket azóta átírták — hogy melyiket, az nem tudható, ezért EGYIK SEM vész el: az alpont szövege marad,
  // a gyerek eltérő címe pedig külön sorként, az alpont első alpontjaként kerül vissza.
  const cimSor = gy.cim && gy.cim !== vag(p.szoveg, MAX_CIM)
    ? [{ id: ujId('p-'), szoveg: vag(gy.cim, MAX_SZOVEG), szint: 0, jelolesek: [] }] : [];
  if (szulo.pontok.length + gy.pontok.length + cimSor.length > MAX_PONT) return false;
  if ((szulo.linkek || []).length + (gy.linkek || []).length > MAX_LINK) return false;
  p.jelolesek = Array.from(new Set([...(p.jelolesek || []), ...(gy.jelolesek || [])]));
  const alap = p.szint + 1;
  const hely = i + 1 + leszarmazottak(szulo.pontok, i).length;
  szulo.pontok.splice(hely, 0, ...[...cimSor, ...gy.pontok].map((q) => ({ ...q, szint: Math.min(MAX_SZINT, q.szint + alap) })));
  szintRendez(szulo);
  szulo.linkek = [...(szulo.linkek || []), ...(gy.linkek || [])];
  doc.madzagok = doc.madzagok.filter((m) => !(m.fajta === 'ag' && m.b.kartya === gyerekId && !m.b.pont));
  for (const m of doc.madzagok) {
    for (const veg of [m.a, m.b]) {
      if (veg.tu || veg.kartya !== gyerekId) continue;
      veg.kartya = sz.kartya;
      if (!veg.pont) veg.pont = sz.pont;
    }
  }
  doc.kartyak = doc.kartyak.filter((k) => k.id !== gyerekId);
  sajatKartyaSzur(doc);
  tisztit(doc);
  return true;
}

// ── törlés ─────────────────────────────────────────────────────────────────

/** Kártyák / tűk / madzagok / keretek törlése id szerint; a törölt elemekre kötött madzagok is mennek (a keret tagjai maradnak). */
export function torol(doc, idk) {
  const halmaz = new Set(idk);
  if (!halmaz.size) return false;
  const keretDb = () => (doc.keretek || []).length;
  const elotte = doc.kartyak.length + doc.tuk.length + doc.madzagok.length + keretDb();
  if (doc.keretek) doc.keretek = doc.keretek.filter((c) => !halmaz.has(c.id));
  doc.kartyak = doc.kartyak.filter((k) => !halmaz.has(k.id));
  doc.tuk = doc.tuk.filter((t) => !halmaz.has(t.id));
  doc.madzagok = doc.madzagok.filter((m) => !halmaz.has(m.id));
  tisztit(doc);
  return doc.kartyak.length + doc.tuk.length + doc.madzagok.length + keretDb() !== elotte;
}

/** Kidobja a lógó (nem létező elemre mutató) madzagokat és a szabálytalan ágakat. */
export function tisztit(doc) {
  for (const t of doc.tuk) if ('szin' in t && (!szinErvenyes(t.szin) || t.szin === 'piros')) delete t.szin; /* a tű pirosa a hiány */
  const gyerekek = new Set();
  const pontok = new Set();
  doc.madzagok = doc.madzagok.filter((m) => {
    if (!vegpontErvenyes(doc, m.a) || !vegpontErvenyes(doc, m.b) || vegpontEgyezik(m.a, m.b)) return false;
    if ('jelleg' in m && (m.fajta === 'ag' || !JELLEGEK.includes(m.jelleg))) delete m.jelleg; /* az ágnak nincs jellege */
    if ('szin' in m && (m.fajta === 'ag' || !szinErvenyes(m.szin))) delete m.szin; /* az ágnak nincs színe; az ismeretlen kulcs = automatikus */
    if (m.fajta !== 'ag') return true;
    if (!m.a.pont || m.b.pont || m.b.tu || m.a.kartya === m.b.kartya) return false;
    const pk = `${m.a.kartya}/${m.a.pont}`;
    if (gyerekek.has(m.b.kartya) || pontok.has(pk)) return false;
    gyerekek.add(m.b.kartya);
    pontok.add(pk);
    return true;
  });
  // kör az ágakban: a kört záró ágat dobjuk (a gyerektől felfelé lépkedve visszaérnénk hozzá)
  const szulo = new Map();
  doc.madzagok = doc.madzagok.filter((m) => {
    if (m.fajta !== 'ag') return true;
    let lep = m.a.kartya;
    const latott = new Set([m.b.kartya]);
    while (lep) {
      if (latott.has(lep)) return false;
      latott.add(lep);
      lep = szulo.get(lep);
    }
    szulo.set(m.b.kartya, m.a.kartya);
    return true;
  });
  return doc;
}

// ── tű mérete ──────────────────────────────────────────────────────────────

/** A tű mérete: 'fo' (fő téma) | 'tema' (az alap — a mező nem tárolódik) | 'jelzo' (kis jelző). */
export const tuMeret = (t) => (t && (t.meret === 'fo' || t.meret === 'jelzo') ? t.meret : 'tema');

export function tuMeretBeallit(doc, tuId, meret) {
  const t = tuKeres(doc, tuId);
  if (!t || tuMeret(t) === meret) return false;
  if (meret === 'fo' || meret === 'jelzo') t.meret = meret; else delete t.meret;
  return true;
}

// ── jelölés ────────────────────────────────────────────────────────────────

/** Jelölés ki/be kártyán (pontId nélkül) vagy ponton. Az új állapotot adja (igaz = jelölt). */
export function jelolValt(doc, kartyaId, pontId, jelolesId = 'kutatas') {
  const cel = pontId ? pontKeres(doc, kartyaId, pontId) : kartyaKeres(doc, kartyaId);
  if (!cel) return false;
  if (!Array.isArray(cel.jelolesek)) cel.jelolesek = [];
  const i = cel.jelolesek.indexOf(jelolesId);
  if (i >= 0) {
    cel.jelolesek.splice(i, 1);
    return false;
  }
  cel.jelolesek.push(jelolesId);
  return true;
}

/** A jelölt elemek sorban: [{kartya, pont|null}]. */
export function jeloltek(doc, jelolesId = 'kutatas') {
  const ki = [];
  for (const k of doc.kartyak) {
    if ((k.jelolesek || []).includes(jelolesId)) ki.push({ kartya: k.id, pont: null });
    for (const p of k.pontok) if ((p.jelolesek || []).includes(jelolesId)) ki.push({ kartya: k.id, pont: p.id });
  }
  return ki;
}

// ── összefésülés (helyi szerkesztés + külső változás) ──────────────────────

const egyezik = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/** Egy elem mezőnként: amit csak az egyik fél írt át, az érvényesül; ha ugyanazt a mezőt mindketten, a helyi marad. */
function mezoFesul(a, e, o, kihagy = []) {
  const ki = {};
  for (const kulcs of new Set([...Object.keys(e), ...Object.keys(o)])) {
    if (kihagy.includes(kulcs)) continue;
    const ertek = egyezik(e[kulcs], a[kulcs]) ? o[kulcs] : e[kulcs];
    if (ertek !== undefined) ki[kulcs] = ertek;
  }
  return ki;
}

/**
 * Egy lista (kártyák, tűk, madzagok, egy kártya pontjai vagy linkjei) fésülése azonosító szerint. A sorrend a helyi;
 * a másik fél új eleme a saját előzője mögé kerül. `elemFesul(a, e, o)`: ha ugyanazt az elemet mindketten
 * módosították (nélküle a helyi elem marad).
 */
function sorFesul(alap, enyem, ovek, elemFesul = null) {
  if (egyezik(enyem, alap)) return ovek;
  if (egyezik(ovek, alap)) return enyem;
  const A = new Map(alap.map((x) => [x.id, x]));
  const O = new Map(ovek.map((x) => [x.id, x]));
  const E = new Set(enyem.map((x) => x.id));
  const ki = [];
  for (const e of enyem) {
    const a = A.get(e.id);
    const o = O.get(e.id);
    if (!a) ki.push(e); // én hoztam létre
    else if (!o) { if (!egyezik(e, a)) ki.push(e); } // ők törölték: csak akkor marad, ha én közben módosítottam
    else if (egyezik(e, a)) ki.push(o); // én nem nyúltam hozzá: az övék
    else if (egyezik(o, a) || !elemFesul) ki.push(e);
    else ki.push(elemFesul(a, e, o));
  }
  ovek.forEach((o, i) => { // ők hozták létre
    if (A.has(o.id) || E.has(o.id)) return;
    let hely = i === 0 ? 0 : ki.length;
    for (let j = i - 1; j >= 0; j -= 1) {
      const elozo = ki.findIndex((x) => x.id === ovek[j].id);
      if (elozo >= 0) { hely = elozo + 1; break; }
    }
    ki.splice(hely, 0, o);
  });
  return ki;
}

const pontFesul = (a, e, o) => mezoFesul(a, e, o);

function kartyaFesul(a, e, o) {
  const ki = mezoFesul(a, e, o, ['pontok', 'linkek']);
  ki.pontok = sorFesul(a.pontok || [], e.pontok || [], o.pontok || [], pontFesul);
  ki.linkek = sorFesul(a.linkek || [], e.linkek || [], o.linkek || []);
  return ki;
}

/** A lista a határra vágva: előbb a helyben létrehozott elemekből enged (a másik fél adatát nem mi töröljük). */
function hatarol(lista, max, sajatUj) {
  let kimaradt = 0;
  while (lista.length > max) {
    let i = lista.length - 1;
    while (i >= 0 && !sajatUj(lista[i])) i -= 1;
    lista.splice(i >= 0 ? i : lista.length - 1, 1);
    kimaradt += 1;
  }
  return kimaradt;
}

/**
 * Az összefésült táblát a séma szabályai közé hozza (különben a szerver visszadobná, és a mentés megakadna):
 * egy pont egyetlen kártyán él, a madzag követi az átköltözött pontot, a darabszámok a határon belül maradnak.
 * A határ miatt kimaradt elemek számát adja.
 */
function rendbetesz(ki, alap, enyem, ovek) {
  const helyek = (doc) => {
    const m = new Map();
    for (const k of doc.kartyak) for (const p of k.pontok) m.set(p.id, { kartya: k.id, pont: p });
    return m;
  };
  const HA = helyek(alap);
  const HE = helyek(enyem);
  const HO = helyek(ovek);

  // ugyanaz a pont két kártyán: az egyik fél átköltöztette (kihúzás) — ott marad, ahová költözött
  const hol = new Map();
  for (const k of ki.kartyak) {
    for (const p of k.pontok) {
      if (!hol.has(p.id)) hol.set(p.id, []);
      hol.get(p.id).push(k.id);
    }
  }
  for (const [pid, kartyak] of hol) {
    if (kartyak.length < 2) continue;
    const a = HA.get(pid);
    const e = HE.get(pid);
    const o = HO.get(pid);
    let cel = kartyak[0];
    if (a && e && e.kartya !== a.kartya && kartyak.includes(e.kartya)) cel = e.kartya;
    else if (a && o && o.kartya !== a.kartya && kartyak.includes(o.kartya)) cel = o.kartya;
    let megvan = false;
    for (const k of ki.kartyak) {
      if (!kartyak.includes(k.id)) continue;
      k.pontok = k.pontok.filter((p) => {
        if (p.id !== pid) return true;
        if (k.id !== cel || megvan) return false;
        megvan = true;
        return true;
      });
    }
  }

  // ugyanaz a LINK két kártyán (az egyik fél visszahúzta a gyereket a szülőbe, a másik közben szerkesztette a gyereket):
  // egy link egyetlen kártyán él — ott marad, ahová valamelyik fél költöztette (különben az első helyén)
  const linkHelyek = (doc) => {
    const m = new Map();
    for (const k of doc.kartyak) for (const l of k.linkek || []) m.set(l.id, k.id);
    return m;
  };
  const LA = linkHelyek(alap);
  const LE = linkHelyek(enyem);
  const LO = linkHelyek(ovek);
  const linkHol = new Map();
  for (const k of ki.kartyak) {
    for (const l of k.linkek || []) {
      if (!linkHol.has(l.id)) linkHol.set(l.id, []);
      linkHol.get(l.id).push(k.id);
    }
  }
  for (const [lid, kartyak] of linkHol) {
    if (kartyak.length < 2) continue;
    let cel = kartyak[0];
    if (LA.has(lid) && LE.has(lid) && LE.get(lid) !== LA.get(lid) && kartyak.includes(LE.get(lid))) cel = LE.get(lid);
    else if (LA.has(lid) && LO.has(lid) && LO.get(lid) !== LA.get(lid) && kartyak.includes(LO.get(lid))) cel = LO.get(lid);
    let megvan = false;
    for (const k of ki.kartyak) {
      if (!kartyak.includes(k.id)) continue;
      k.linkek = k.linkek.filter((l) => {
        if (l.id !== lid) return true;
        if (k.id !== cel || megvan) return false;
        megvan = true;
        return true;
      });
    }
  }

  // a pont tartalma (szöveg, jelölés) akkor is mezőnként fésül, ha közben másik kártyára költözött
  const holVan = new Map();
  for (const k of ki.kartyak) {
    for (const p of k.pontok) {
      holVan.set(p.id, k.id);
      const a = HA.get(p.id);
      const e = HE.get(p.id);
      const o = HO.get(p.id);
      if (!a || !e || !o) continue;
      const f = mezoFesul(a.pont, e.pont, o.pont, ['id', 'szint']);
      p.szoveg = f.szoveg === undefined ? p.szoveg : f.szoveg;
      p.jelolesek = f.jelolesek === undefined ? [] : f.jelolesek;
    }
  }

  // a madzag követi a pontját
  for (const m of ki.madzagok) {
    for (const veg of [m.a, m.b]) {
      if (veg && veg.pont && holVan.has(veg.pont) && holVan.get(veg.pont) !== veg.kartya) veg.kartya = holVan.get(veg.pont);
    }
  }

  // jelölések: csak definiált, egyszer
  const defek = new Set();
  ki.jelolesek = ki.jelolesek.filter((j) => (defek.has(j.id) ? false : defek.add(j.id)));
  const jelSzur = (lista) => Array.from(new Set((lista || []).filter((j) => defek.has(j))));

  // darabszámok
  const uj = (regi, masik) => {
    const R = new Set(regi.map((x) => x.id));
    const Mk = new Set(masik.map((x) => x.id));
    return (x) => !R.has(x.id) && !Mk.has(x.id);
  };
  let kimaradt = 0;
  const sajatPont = (p) => !HA.has(p.id) && !HO.has(p.id);
  for (const k of ki.kartyak) {
    kimaradt += hatarol(k.pontok, MAX_PONT, sajatPont);
    if (!Array.isArray(k.linkek)) k.linkek = [];
    const oK = ovek.kartyak.find((x) => x.id === k.id);
    const aK = alap.kartyak.find((x) => x.id === k.id);
    kimaradt += hatarol(k.linkek, MAX_LINK, uj((aK && aK.linkek) || [], (oK && oK.linkek) || []));
    k.jelolesek = jelSzur(k.jelolesek);
    for (const p of k.pontok) p.jelolesek = jelSzur(p.jelolesek);
    szintRendez(k);
  }
  kimaradt += hatarol(ki.kartyak, MAX_KARTYA, uj(alap.kartyak, ovek.kartyak));
  kimaradt += hatarol(ki.tuk, MAX_TU, uj(alap.tuk, ovek.tuk));
  if (ki.keretek) kimaradt += hatarol(ki.keretek, MAX_KERET, uj(alap.keretek || [], ovek.keretek || []));
  tisztit(ki);
  kimaradt += hatarol(ki.madzagok, MAX_MADZAG, uj(alap.madzagok, ovek.madzagok));
  return kimaradt;
}

/**
 * Háromutas összefésülés: `alap` = az utolsó közös állapot, `enyem` = a helyi, `ovek` = a szerveré.
 * Elemenként (azonosító szerint), azon belül mezőnként és alpontonként: amit csak az egyik fél változtatott,
 * az érvényesül; ha ugyanazt a mezőt mindketten, a helyi marad; a nézet mindig a helyi. Az eredmény mindig
 * szabályos tábla. `jelent(n)`: ha a tábla megtelt, és n elem nem fért be.
 */
export function osszefesul(alap, enyem, ovek, jelent = null) {
  const ki = masol({
    formatum: FORMATUM,
    cim: egyezik(enyem.cim, alap.cim) ? ovek.cim : enyem.cim,
    nezet: enyem.nezet || ovek.nezet || { kx: 0, ky: 0, nagyitas: 1 },
    jelolesek: sorFesul(alap.jelolesek || [], enyem.jelolesek || [], ovek.jelolesek || []),
    kartyak: sorFesul(alap.kartyak, enyem.kartyak, ovek.kartyak, kartyaFesul),
    tuk: sorFesul(alap.tuk, enyem.tuk, ovek.tuk, mezoFesul),
    madzagok: sorFesul(alap.madzagok, enyem.madzagok, ovek.madzagok),
  });
  /* keretek: a mező csak akkor kerül a táblába, ha valamelyik félnél van (a régi tábla bájtra ugyanaz marad) */
  if (enyem.keretek || ovek.keretek) {
    ki.keretek = masol(sorFesul(alap.keretek || [], enyem.keretek || [], ovek.keretek || [], mezoFesul));
  }
  const kimaradt = rendbetesz(ki, alap, enyem, ovek);
  if (kimaradt && jelent) jelent(kimaradt);
  return ki;
}

/** Két tábla tartalma egyezik-e a nézetet NEM számítva (a nézet változása nem „piszkítja” a táblát). */
export function tartalomEgyezik(a, b) {
  if (!a || !b) return false;
  const le = (d) => JSON.stringify({ ...d, nezet: null });
  return le(a) === le(b);
}

// ── méretek ────────────────────────────────────────────────────────────────

/** A kártya becsült magassága (ha nincs mért): fejléc + sorok. */
export const becsultMagassag = (k) => 46 + 22 * (k.pontok.length + (k.linkek || []).length * 2);

/** A tábla befoglaló téglalapja; `meret(k)` adhat mért {sz, m} értéket. null, ha üres a tábla. */
export function hatarok(doc, meret = null) {
  let x0 = Infinity; let y0 = Infinity; let x1 = -Infinity; let y1 = -Infinity;
  for (const k of doc.kartyak) {
    const m = (meret && meret(k)) || { sz: k.szel || ALAP_SZEL, m: becsultMagassag(k) };
    x0 = Math.min(x0, k.x); y0 = Math.min(y0, k.y - 8);
    x1 = Math.max(x1, k.x + m.sz); y1 = Math.max(y1, k.y + m.m);
  }
  for (const c of doc.keretek || []) {
    x0 = Math.min(x0, c.x); y0 = Math.min(y0, c.y - 26);
    x1 = Math.max(x1, c.x + c.sz); y1 = Math.max(y1, c.y + c.m);
  }
  for (const t of doc.tuk) {
    x0 = Math.min(x0, t.x - 16); y0 = Math.min(y0, t.y - 22);
    x1 = Math.max(x1, t.x + 40 + 12 * Math.max(4, (t.cimke || '').length)); y1 = Math.max(y1, t.y + 22);
  }
  return Number.isFinite(x0) ? { x0, y0, x1, y1 } : null;
}

// ── kijelölésből új tábla ──────────────────────────────────────────────────

/**
 * Új tábla a megadott elemekből (kártyák, tűk, keretek) — MÁSOLAT: a köztük futó madzagokkal és ágakkal,
 * a jelölés-fajtákkal; a nézet a kiválasztottak közepére áll. Az eredeti tábla nem változik.
 */
export function kijeloltbolTabla(doc, idk, cim) {
  const H = new Set(idk);
  const uj = uresTabla(vag(cim, MAX_CIM) || 'Új tábla');
  if (Array.isArray(doc.jelolesek) && doc.jelolesek.length) uj.jelolesek = masol(doc.jelolesek);
  uj.kartyak = masol(doc.kartyak.filter((k) => H.has(k.id)));
  uj.tuk = masol(doc.tuk.filter((t) => H.has(t.id)));
  const keretek = (doc.keretek || []).filter((c) => H.has(c.id));
  if (keretek.length) uj.keretek = masol(keretek);
  uj.madzagok = masol(doc.madzagok);
  tisztit(uj); /* csak a kiválasztottak közti madzagok maradnak */
  const h = hatarok(uj);
  const hatarba = (n) => Math.max(-MAX_KOORD, Math.min(MAX_KOORD, kerek(n)));
  if (h) uj.nezet = { kx: hatarba((h.x0 + h.x1) / 2), ky: hatarba((h.y0 + h.y1) / 2), nagyitas: 1 };
  return uj;
}
