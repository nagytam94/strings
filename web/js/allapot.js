// allapot.js — a felület közös állapota: a tábla, a nézet, a kijelölés és a visszavonás-verem.

import { tartalomEgyezik } from './modell.js';

export const A = {
  nev: 'fo',
  doc: null,                       // a tábla (élő objektum; az elemeket mindig id szerint keresd, ne tárolj rájuk mutatót)
  nezet: { z: 1, tx: 0, ty: 0 },   // képernyő = világ · z + (tx, ty)
  kijelolt: new Set(),             // kártya-, tű- és madzag-azonosítók
  mod: null,                       // null | 'tu' (tű-lerakás)
  vissza: [],
  ujra: [],
  szerkElotte: null,               // a szövegszerkesztés ELŐTTI állapot (JSON) — egy visszavonási lépés lesz belőle
  huzas: false,                    // épp húzás van folyamatban (a külső változások alkalmazása megvárja)
  ujrarajzol: false,               // a megjelenítő épp cseréli a DOM-ot (a fókusz-események ilyenkor nem számítanak)
  eger: { x: 0, y: 0, bent: false },   // az utolsó egérhely a táblán (képernyő-koordináta)
  kepessegek: new Set(),           // amit a szerver tud (GET /api/egeszseg `kepessegek`, pl. 'szin'): a régi háttérprogram a nem ismert mezőt mentéskor eldobná
  kutatas: { tilt: false, ok: '' },   // a „Kutasd ki” tiltott-e (a szerver `kutatas_ok`-ot küldött: nincs Claude Code / nincs belépve)
  csakOlvashato: false,            // a szerver nem tud `szin`-t (régi háttérprogram): a tábla NEM mentődik, különben a színek elvesznének
  kampok: {},                      // modulok közti hívások (pl. link beillesztése), a körkörös import elkerülésére
};

const MAX_VEREM = 100;
const figyelok = { doc: new Set(), nezet: new Set(), kijeloles: new Set() };

export function figyel(mi, fn) { figyelok[mi].add(fn); }
export function jelez(mi, adat = {}) { for (const fn of figyelok[mi]) fn(adat); }

export const pillanatkep = () => JSON.stringify(A.doc);

function verembe(json) {
  A.vissza.push(json);
  if (A.vissza.length > MAX_VEREM) A.vissza.shift();
  A.ujra.length = 0;
}

/** Egy korábbi állapot (JSON) felvétele visszavonási lépésként — húzásnál, ahol a tábla menet közben már változott. */
export function lepesRogzit(elotteJson) {
  if (elotteJson && elotteJson !== pillanatkep()) verembe(elotteJson);
}

/** A folyamatban lévő szövegszerkesztés lezárása egy visszavonási lépésként; `folytat`: a szerkesztés megy tovább. */
export function szovegLezar(folytat = false) {
  if (A.szerkElotte === null) return;
  const most = pillanatkep();
  if (A.szerkElotte !== most) verembe(A.szerkElotte);
  A.szerkElotte = folytat ? most : null;
}

export function szovegKezd() {
  if (A.szerkElotte === null) A.szerkElotte = pillanatkep();
}

/**
 * A tábla módosítása: `fn(doc)` helyben változtat; a változás visszavonható lépés lesz, és a figyelők értesülnek.
 * `ok`: a változás fajtája a megjelenítőnek ('szerkezet' = újrarajzolás kell).
 */
export function valtoztat(fn, { visszavonhato = true, ok = 'szerkezet' } = {}) {
  const szerkesztes = A.szerkElotte !== null;
  if (szerkesztes) szovegLezar(true);
  const elotte = visszavonhato ? pillanatkep() : null;
  const eredmeny = fn(A.doc);
  if (visszavonhato && elotte !== pillanatkep()) verembe(elotte);
  if (szerkesztes) A.szerkElotte = pillanatkep();
  jelez('doc', { ok });
  return eredmeny;
}

function leptet(honnan, hova) {
  szovegLezar(false);
  let cel = null;
  while (honnan.length && !cel) { // az a lépés, ami már nem változtatna semmit (pl. a külső fél is megtette), kimarad
    const jelolt = JSON.parse(honnan.pop());
    if (!tartalomEgyezik(jelolt, A.doc)) cel = jelolt;
  }
  if (!cel) return false;
  hova.push(pillanatkep());
  const nezet = A.doc.nezet;
  A.doc = cel;
  A.doc.nezet = nezet;
  A.kijelolt.clear();
  jelez('doc', { ok: 'csere' });
  jelez('kijeloles');
  return true;
}

export const visszavon = () => leptet(A.vissza, A.ujra);
export const ujra = () => leptet(A.ujra, A.vissza);

/**
 * Külső változás átvezetése a visszavonás-vermeken: `fn(tabla) → tabla` minden eltárolt állapotra ráfésüli azt,
 * amit a másik fél (ügynök, másik ablak) közben írt. Enélkül a visszavonás egy külső változás ELŐTTI teljes
 * állapotot tenne vissza, és a külső kártyát a következő mentés törölné.
 */
export function veremAtvezet(fn) {
  const at = (json) => JSON.stringify(fn(JSON.parse(json)));
  A.vissza = A.vissza.map(at);
  A.ujra = A.ujra.map(at);
  if (A.szerkElotte !== null) A.szerkElotte = at(A.szerkElotte);
}

/** A teljes tábla cseréje (külső változás összefésülése, mentés visszatöltése). */
export function docCsere(ujDoc, { visszavonhato = false, kulso = true } = {}) {
  szovegLezar(true);
  if (visszavonhato) verembe(pillanatkep());
  A.doc = ujDoc;
  if (A.szerkElotte !== null) A.szerkElotte = pillanatkep();
  for (const id of Array.from(A.kijelolt)) {
    const van = ujDoc.kartyak.some((k) => k.id === id) || ujDoc.tuk.some((t) => t.id === id) || ujDoc.madzagok.some((m) => m.id === id)
      || (ujDoc.keretek || []).some((c) => c.id === id);
    if (!van) A.kijelolt.delete(id);
  }
  jelez('doc', { ok: kulso ? 'kulso' : 'csere' });
  jelez('kijeloles');
}

export function kijelol(idk, { hozza = false } = {}) {
  if (!hozza) A.kijelolt.clear();
  for (const id of idk) A.kijelolt.add(id);
  jelez('kijeloles');
}

export function kijelolValt(id) {
  if (A.kijelolt.has(id)) A.kijelolt.delete(id);
  else A.kijelolt.add(id);
  jelez('kijeloles');
}
