// geometria.js — a vászon és a madzag számításai (tiszta függvények; node-ból is tesztelhető).
// Nézet: képernyő = világ · z + (tx, ty).

export const MIN_Z = 0.2;
export const MAX_Z = 3;

export const korlat = (n, also, felso) => Math.max(also, Math.min(felso, n));

export const vilagba = (nezet, px, py) => ({ x: (px - nezet.tx) / nezet.z, y: (py - nezet.ty) / nezet.z });
export const kepernyore = (nezet, x, y) => ({ x: x * nezet.z + nezet.tx, y: y * nezet.z + nezet.ty });

/** Nagyítás úgy, hogy a (px, py) képernyőpont alatti világpont a helyén marad. */
export function nagyit(nezet, px, py, ujZ) {
  const z = korlat(ujZ, MIN_Z, MAX_Z);
  const v = vilagba(nezet, px, py);
  return { z, tx: px - v.x * z, ty: py - v.y * z };
}

/** A görgő egy eseményének nagyítás-kitevője (2 alapú; felfelé görgetés = közelítés). Gyök-szerű görbe: a lassú
 *  kattanás is érezhető lépés, a gyors pörgetés pedig nem száll el (az egér gyorsítása nagyságrendeket szór). */
export const GORGO_ERO = 0.04;
export const GORGO_MAX = 0.45;
export function gorgoKitevo(deltaY, deltaMode = 0) {
  const d = Math.abs(Number(deltaY) || 0) * (deltaMode === 1 ? 8 : deltaMode === 2 ? 120 : 1);
  if (!d) return 0;
  return -Math.sign(deltaY) * Math.min(GORGO_MAX, GORGO_ERO * d ** 0.6);
}

/** Időfüggő közelítés a cél-nézethez: `dt` ms alatt a hátralévő út (1 − e^(−dt/tau)) részét teszi meg. A három tag
 *  ugyanazzal az aránnyal lép, ezért a nagyítás horgonya (az egér alatti pont) a mozgás minden képkockáján a helyén marad. */
export function nezetKozelit(akt, cel, dt, tau) {
  const k = 1 - Math.exp(-Math.max(0, dt) / tau);
  const n = { z: akt.z + (cel.z - akt.z) * k, tx: akt.tx + (cel.tx - akt.tx) * k, ty: akt.ty + (cel.ty - akt.ty) * k };
  const kesz = Math.abs(cel.z - n.z) <= 0.002 * cel.z && Math.abs(cel.tx - n.tx) <= 0.5 && Math.abs(cel.ty - n.ty) <= 0.5;
  return { nezet: kesz ? cel : n, kesz };
}

/** A befoglaló téglalap illesztése a (sz × m) méretű nézetbe, margóval; a nagyítás legfeljebb `maxZ`. */
export function illeszt(hatar, sz, m, margo = 80, maxZ = 1) {
  if (!hatar) return { z: 1, tx: sz / 2, ty: m / 2 };
  const w = Math.max(1, hatar.x1 - hatar.x0);
  const h = Math.max(1, hatar.y1 - hatar.y0);
  const z = korlat(Math.min((sz - 2 * margo) / w, (m - 2 * margo) / h, maxZ), MIN_Z, MAX_Z);
  return { z, tx: sz / 2 - ((hatar.x0 + hatar.x1) / 2) * z, ty: m / 2 - ((hatar.y0 + hatar.y1) / 2) * z };
}

/** A tárolt nézet (közép + nagyítás) ↔ képernyő-transzform, (sz × m) méretű nézetablakra. */
export const nezetbol = (t, sz, m) => {
  const z = korlat(Number(t && t.nagyitas) || 1, MIN_Z, MAX_Z);
  return { z, tx: sz / 2 - (Number(t && t.kx) || 0) * z, ty: m / 2 - (Number(t && t.ky) || 0) * z };
};
export const nezette = (nezet, sz, m) => ({
  kx: Math.round(((sz / 2 - nezet.tx) / nezet.z) * 100) / 100,
  ky: Math.round(((m / 2 - nezet.ty) / nezet.z) * 100) / 100,
  nagyitas: Math.round(nezet.z * 1000) / 1000,
});

/** A madzag belógása: a távolsággal nő, de korlátos. Az ág (sötét cérna) feszesebb. */
export function belogas(a, b, fajta = 'madzag') {
  const tav = Math.hypot(b.x - a.x, b.y - a.y);
  const laza = fajta === 'ag' ? 0.05 : 0.13;
  return korlat(4 + tav * laza, 0, fajta === 'ag' ? 26 : 84);
}

/**
 * A madzag útja két pont között: másodfokú görbe, a vezérlőpont a felezőpont ALATT (a madzag lefelé lóg).
 * Vissza: { d, kozep } — az SVG út és a görbe felezőpontja (címkének).
 */
export function madzagUt(a, b, fajta = 'madzag') {
  const s = belogas(a, b, fajta);
  const cx = (a.x + b.x) / 2;
  const cy = (a.y + b.y) / 2 + s;
  const f = (n) => Math.round(n * 10) / 10;
  return {
    d: `M${f(a.x)} ${f(a.y)}Q${f(cx)} ${f(cy)} ${f(b.x)} ${f(b.y)}`,
    kozep: { x: 0.25 * a.x + 0.5 * cx + 0.25 * b.x, y: 0.25 * a.y + 0.5 * cy + 0.25 * b.y },
  };
}

/**
 * A kártya-szintű madzagvég helye a kártya ({x, y, sz, m}) szélén: alapból a TETEJÉNEK közepe (a tűfej);
 * ha a másik vég a kártya alja ALATT van, az ALJÁNAK közepe — így a lefelé menő madzag nem fut át a kártyán.
 */
export function kartyaHorgony(r, masik = null) {
  const lent = !!masik && masik.y > r.y + r.m;
  return { x: r.x + r.sz / 2, y: lent ? r.y + r.m : r.y };
}

/** Két téglalap ({x, y, sz, m}) metszi-e egymást. */
export const metszi = (r1, r2) => r1.x < r2.x + r2.sz && r2.x < r1.x + r1.sz && r1.y < r2.y + r2.m && r2.y < r1.y + r1.m;

/** Két sarokpontból rendezett téglalap. */
export const teglalap = (p, q) => ({ x: Math.min(p.x, q.x), y: Math.min(p.y, q.y), sz: Math.abs(p.x - q.x), m: Math.abs(p.y - q.y) });
