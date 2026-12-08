// api.js — a szerver hívása és a mentés: késleltetett automata mentés, változat-ütközés összefésüléssel,
// külső változás (pl. ügynök tett fel kártyát) figyelése.

import { masol, osszefesul, tartalomEgyezik, uresTabla } from './modell.js';

// Relatív alap: önálló appként `/api/…`, egy befogadó felület moduljaként a modul útvonala alatt ugyanez.
const ALAP = new URL('api/', document.baseURI);

export async function keres(ut, { method = 'GET', body = null, keepalive = false, idokorlat = 10000 } = {}) {
  const vezerlo = new AbortController();
  const ora = setTimeout(() => vezerlo.abort(), idokorlat);
  try {
    const torzs = body === null ? null : JSON.stringify(body);
    const v = await fetch(new URL(ut, ALAP), {
      method,
      headers: torzs === null ? {} : { 'Content-Type': 'application/json' },
      body: torzs,
      cache: 'no-store',
      // a böngésző a lapzárást túlélő (keepalive) kérést 64 KiB fölött el sem indítja: nagy táblánál sima kérés megy
      keepalive: keepalive && (torzs === null || new Blob([torzs]).size < KEEPALIVE_MAX),
      signal: vezerlo.signal,
    });
    let adat = null;
    try { adat = await v.json(); } catch { adat = null; }
    return { ok: v.ok, status: v.status, adat };
  } catch (hiba) {
    return { ok: false, status: 0, adat: { hiba: hiba && hiba.name === 'AbortError' ? 'a szerver nem válaszolt időben' : 'a szerver nem érhető el' } };
  } finally {
    clearTimeout(ora);
  }
}

export const apiUrl = (ut) => new URL(ut, ALAP).toString();

/** Nyers bájtok (kép) feltöltése; a válasz alakja, mint a `keres`-é. */
export async function feltolt(ut, blob, { idokorlat = 60000 } = {}) {
  const vezerlo = new AbortController();
  const ora = setTimeout(() => vezerlo.abort(), idokorlat);
  try {
    const v = await fetch(new URL(ut, ALAP), {
      method: 'POST', headers: { 'Content-Type': blob.type || 'application/octet-stream' }, body: blob, cache: 'no-store', signal: vezerlo.signal,
    });
    let adat = null;
    try { adat = await v.json(); } catch { adat = null; }
    return { ok: v.ok, status: v.status, adat };
  } catch (hiba) {
    return { ok: false, status: 0, adat: { hiba: hiba && hiba.name === 'AbortError' ? 'a szerver nem válaszolt időben' : 'a szerver nem érhető el' } };
  } finally {
    clearTimeout(ora);
  }
}

const KEEPALIVE_MAX = 60000;
const UJRA_MAX = 5;      // kért (kilépés előtti) mentésnél ennyiszer fésül össze és ment újra, ha közben más is írt
const KESES = 700;       // ennyivel az utolsó változás után ment
const FIGYELES = 2500;   // ilyen gyakran néz rá, változott-e kívülről
const KUTATAS_UJRA_MS = 2000;   // `kutatas_allapot: ellenorzes` esetén ennyi időnként kérdezünk újra…
const KUTATAS_UJRA_MAX = 20;    // …legfeljebb ennyiszer (40 s): utána a felület az utolsó állapotnál marad
const EGESZSEG_UJRA = [1000, 2000, 4000, 8000, 15000];   // a képesség-lekérdezés újrapróbálásai (ms; az utolsó ismétlődik)
const KEPESSEG_VAR = 4000;   // a mentés ennyit vár a képesség-válaszra, mielőtt feladja (a válasz érkezésekor újraindul)
export const CSAK_OLVASHATO = 'A tábla most csak olvasható (a Strings frissült, és a háttérprogram még a régi): lépj ki (⌘Q), és nyisd meg újra.';
const egyezik = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/**
 * A tábla mentője. `docLekero()` az élő táblát adja (a mentő másolja); `docCsere(doc)` a felületre teszi az
 * összefésült állapotot; `jelzo(allapot, uzenet)` az állapotjelzőt állítja ('mentve' | 'ment' | 'hiba');
 * `foglalt()` igaz, amíg húzás folyik (a külső változás alkalmazása megvárja); `veremAtvezet(fn)` a külső
 * változást a visszavonás-vermekre is ráfésüli; `ertesit(szoveg)` rövid üzenet a felhasználónak.
 */
export function mentoIndit({ nev, docLekero, docCsere, jelzo, foglalt, veremAtvezet = null, ertesit = null, ujCim = null, kepessegJelzo = null }) {
  let alap = null;        // az utolsó közös állapot a szerverrel
  let verzio = null;
  let piszkos = false;
  let idozito = null;
  let folyamat = null;
  let hibak = 0;
  let leallt = false;

  // A SZERVER képességei (GET /api/egeszseg `kepessegek`). A `szin` mezőt a RÉGI háttérprogram már olvasáskor eldobja, és az első
  // mentés a lemezről is törölné a színeket — ezért képesség nélkül SEMMI nem íródik (csak olvasható), és a válasz megérkezéséig
  // sem: 'ismeretlen' → 'van' (mentés mehet) | 'nincs' (csak olvasható). A kérés hibája (nincs válasz) NEM 'nincs': újrapróbáljuk,
  // a mentés addig vár (a szerver nélkül úgysem tudna kiírni).
  let kepesseg = 'ismeretlen';
  let kepessegFeloldo = null;
  const kepessegSzam = new Promise((fel) => { kepessegFeloldo = fel; });

  const ut = `tabla/${encodeURIComponent(nev)}`;

  /** A képesség eldőlését várja (legfeljebb `ms`-ig); az eredmény 'van' | 'nincs' | 'ismeretlen'. */
  function kepessegVar(ms) {
    if (kepesseg !== 'ismeretlen') return Promise.resolve(kepesseg);
    let ora = null;
    const lejar = new Promise((fel) => { ora = setTimeout(() => fel('ismeretlen'), ms); });
    return Promise.race([kepessegSzam, lejar]).finally(() => clearTimeout(ora));
  }

  async function egeszsegLekerdez() {
    for (let i = 0, kutatasProba = 0; !leallt; i += 1) {
      const v = await keres('egeszseg', { idokorlat: 5000 }); // eslint-disable-line no-await-in-loop
      if (v.ok || v.status === 404) {   // válasz érkezett (a 404: a legrégebbi szerver, ott nincs ilyen út → képesség nincs)
        const lista = v.ok && v.adat && Array.isArray(v.adat.kepessegek) ? v.adat.kepessegek.filter((k) => typeof k === 'string') : [];
        const kutAllapot = v.ok && v.adat && typeof v.adat.kutatas_allapot === 'string' ? v.adat.kutatas_allapot : null;
        kepesseg = lista.includes('szin') ? 'van' : 'nincs';
        kepessegFeloldo(kepesseg);
        if (kepessegJelzo) kepessegJelzo(kepesseg, { kepessegek: lista, verzio: v.ok && v.adat ? v.adat.verzio : null, kutatasOk: v.ok && v.adat && typeof v.adat.kutatas_ok === 'string' ? v.adat.kutatas_ok : null, kutatasAllapot: kutAllapot });
        if (kepesseg === 'van' && piszkos) utemez(0);   // ami a várakozás alatt gyűlt, most megy
        // a szerver még méri a kutatás képességét (háttérben): pár másodpercenként újrakérdezünk, időkorláttal
        if (kutAllapot === 'ellenorzes' && kutatasProba < KUTATAS_UJRA_MAX) {
          kutatasProba += 1;
          await new Promise((fel) => { setTimeout(fel, KUTATAS_UJRA_MS); }); // eslint-disable-line no-await-in-loop
          continue; // eslint-disable-line no-continue
        }
        return;
      }
      await new Promise((fel) => { setTimeout(fel, EGESZSEG_UJRA[Math.min(i, EGESZSEG_UJRA.length - 1)]); }); // eslint-disable-line no-await-in-loop
    }
  }

  async function betolt() {
    let v = await keres(ut);
    if (v.status === 404) {
      const letre = await keres(ut, { method: 'PUT', body: { tabla: ujCim ? uresTabla(ujCim) : (nev === 'fo' ? uresTabla() : uresTabla(nev)), elozo: null } });
      if (!letre.ok && letre.status !== 409) throw new Error((letre.adat && letre.adat.hiba) || 'a táblát nem sikerült létrehozni');
      v = await keres(ut);
    }
    if (!v.ok) throw new Error((v.adat && v.adat.hiba) || `a tábla nem tölthető be (HTTP ${v.status})`);
    alap = v.adat.tabla;
    verzio = v.adat.verzio;
    jelzo('mentve');
    return masol(alap);
  }

  function utemez(keses = KESES) {
    clearTimeout(idozito);
    idozito = setTimeout(() => { ment(); }, keses);
  }

  /** A felület jelzi, hogy a tábla változott. */
  function jelez() {
    piszkos = true;
    jelzo('ment');
    utemez();
  }

  function fesul(ovek, ujVerzio) {
    const enyem = docLekero();
    const regi = alap;
    let kimaradt = 0;
    const ossz = osszefesul(regi, enyem, ovek, (n) => { kimaradt += n; });
    alap = ovek;
    verzio = ujVerzio;
    if (!tartalomEgyezik(ossz, enyem)) docCsere(ossz);
    // a visszavonás eltárolt állapotai is megkapják a külső változást — a ⌘Z így nem törli, amit más írt
    if (veremAtvezet && !tartalomEgyezik(ovek, regi)) veremAtvezet((kep) => osszefesul(regi, kep, ovek));
    piszkos = !tartalomEgyezik(ossz, ovek);
    if (kimaradt && ertesit) ertesit(`A tábla megtelt: ${kimaradt} elem nem fért be az összefésüléskor.`);
  }

  async function egyMentes({ keepalive, kenyszer }) {
    const kuldott = masol(docLekero());
    if (!kenyszer && !piszkos) return true;
    if (tartalomEgyezik(kuldott, alap) && !(kenyszer && !egyezik(kuldott.nezet, alap.nezet))) {
      piszkos = false;
      jelzo('mentve');
      return true;
    }
    piszkos = false;
    const csakNezet = tartalomEgyezik(kuldott, alap); // kért mentésnél a nézet (hol állt a tábla) is kimegy
    const v = await keres(ut, { method: 'PUT', body: { tabla: kuldott, elozo: verzio }, keepalive });
    if (v.ok) {
      alap = kuldott;
      verzio = v.adat.verzio;
      hibak = 0;
      if (piszkos) { jelzo('ment'); utemez(); } else jelzo('mentve', v.adat.tukor_hiba ? `a Markdown-tükör nem íródott ki: ${v.adat.tukor_hiba}` : '');
      return true;
    }
    if (v.status === 409 && v.adat && v.adat.tabla) { // közben más is írt: összefésüljük, és újra mentünk
      fesul(v.adat.tabla, v.adat.verzio);
      if (!piszkos) { jelzo('mentve'); return true; }
      jelzo('ment');
      return 'ujra';
    }
    if (csakNezet) return true; // csak a nézet nem íródott ki: tartalom nem veszett el, emiatt nem riasztunk
    piszkos = true;
    hibak += 1;
    jelzo('hiba', (v.adat && v.adat.hiba) || `HTTP ${v.status}`);
    utemez(Math.min(15000, 1500 * 2 ** Math.min(hibak, 4)));
    return false;
  }

  async function korok({ keepalive, kenyszer }) {
    let er = await egyMentes({ keepalive, kenyszer });
    // kért mentésnél (kilépés, visszatöltés előtt) az összefésült állapotot azonnal újra mentjük — a hívó az
    // eredményre vár, és csak az `true`, ami tényleg a lemezen van
    for (let i = 0; er === 'ujra' && kenyszer && i < UJRA_MAX; i += 1) er = await egyMentes({ keepalive, kenyszer }); // eslint-disable-line no-await-in-loop
    if (er === 'ujra') { utemez(120); return false; }
    return er;
  }

  /**
   * Mentés most. Egyszerre egy megy; ami közben változik, a következő kör viszi.
   * Igaz, ha a tábla a lemezen van; hamis, ha (még) nem sikerült kiírni.
   */
  async function ment({ keepalive = false, kenyszer = false } = {}) {
    clearTimeout(idozito);
    idozito = null;
    // a kapu: képesség nélkül / a válasz előtt nem megy ki PUT (a lapzáró, keepalive mentés nem várhat: ismeretlenül nem ír)
    const kep = keepalive ? kepesseg : await kepessegVar(KEPESSEG_VAR);
    if (kep === 'nincs') return csakOlvashatoMent();
    if (kep !== 'van') { if (piszkos) jelzo('ment'); return !piszkos; }
    while (folyamat) await folyamat; // eslint-disable-line no-await-in-loop
    folyamat = korok({ keepalive, kenyszer });
    try { return await folyamat; } finally { folyamat = null; }
  }

  /** Csak olvasható mód: nem ír a lemezre; igaz, ha nincs nem mentett változás (a kilépés ilyenkor nyugodtan mehet). */
  function csakOlvashatoMent() {
    piszkos = !tartalomEgyezik(masol(docLekero()), alap);
    jelzo(piszkos ? 'ment' : 'mentve');
    return !piszkos;
  }

  async function figyel() {
    if (document.hidden || folyamat || foglalt() || alap === null) return;
    const v = await keres(`${ut}/verzio`, { idokorlat: 4000 });
    if (!v.ok || !v.adat || v.adat.verzio === verzio || folyamat || foglalt()) return;
    const t = await keres(ut);
    if (!t.ok || folyamat || foglalt() || t.adat.verzio === verzio) return;
    fesul(t.adat.tabla, t.adat.verzio);
    if (piszkos) { jelzo('ment'); utemez(120); } else jelzo('mentve');
  }

  const figyelo = setInterval(() => { figyel(); }, FIGYELES);

  async function mentesek() {
    const v = await keres(`${ut}/mentesek`);
    if (!v.ok) throw new Error((v.adat && v.adat.hiba) || 'a mentések listája nem érhető el');
    return v.adat.mentesek;
  }

  /** Korábbi mentés visszatöltése a szerveren (a lecserélt állapotról előbb mentés készül). */
  async function visszaallit(mentesId) {
    if ((await kepessegVar(KEPESSEG_VAR)) === 'nincs') throw new Error(`${CSAK_OLVASHATO} A visszatöltés most nem megy.`);
    // ha a mostani állapot nincs a lemezen, a visszatöltés felülírná a nem mentett munkát — ilyenkor megállunk
    if (!(await ment({ kenyszer: true }))) throw new Error('a mostani állapotot nem sikerült elmenteni, ezért a visszatöltés elmaradt');
    const v = await keres(`${ut}/visszaallit`, { method: 'POST', body: { mentes: mentesId, elozo: verzio } });
    if (!v.ok) throw new Error((v.adat && v.adat.hiba) || 'a visszatöltés nem sikerült');
    alap = v.adat.tabla;
    verzio = v.adat.verzio;
    piszkos = false;
    docCsere(masol(alap), { visszavonhato: true }); // ⌘Z visszahozza a visszatöltés előtti állapotot
    jelzo('mentve');
    return true;
  }

  async function exportal() {
    if ((await kepessegVar(KEPESSEG_VAR)) === 'nincs') throw new Error(`${CSAK_OLVASHATO} Az export most nem megy.`);
    if (!(await ment({ kenyszer: true }))) throw new Error('a táblát nem sikerült elmenteni, ezért az export elmaradt (a régi állapotot írná ki)');
    const v = await keres(`${ut}/export`, { method: 'POST', body: {} });
    if (!v.ok) throw new Error((v.adat && v.adat.hiba) || 'az export nem sikerült');
    return v.adat;
  }

  egeszsegLekerdez();   // a betöltéssel egy időben indul: a mentés a válaszig nem megy ki

  return {
    betolt, jelez, ment, mentesek, visszaallit, exportal, figyel, kepessegVar,
    kepesseg: () => kepesseg,
    allj: () => { leallt = true; clearInterval(figyelo); clearTimeout(idozito); },
    verzio: () => verzio,
    piszkos: () => piszkos || !!folyamat,
  };
}

export const linkAdat = async (url) => {
  const v = await keres(`link?url=${encodeURIComponent(url)}`, { idokorlat: 8000 });
  if (!v.ok) throw new Error((v.adat && v.adat.hiba) || 'a link nem ismerhető fel');
  return v.adat;
};

export const felfed = (ut) => keres('felfed', { method: 'POST', body: { ut } });
