// kutatas_atmenet.js — mikor szóljon a felület egy kutatás végéről (tiszta függvény; node-ból is tesztelhető).
//
// Egy kérés befejezéséről értesítünk, ha a felület előbb élőnek (`var`/`fut`) látta, VAGY ha ezen a felületen indult
// (`sajat`) — mert a gyorsan elbukó kérést (pl. azonnali hálózati hiba) a POST utáni első lekérdezés már KÉSZ/HIBA
// állapotban kapja, és élő állapotot soha nem látunk belőle. A betöltéskor már lezárt régi kérésekről nem szólunk.

export const eloAllapot = (a) => a === 'var' || a === 'fut';

/** @returns {'kesz'|'hiba'|null} milyen értesítés jár a kérésnek (null: egyik sem). */
export function befejezes(elozo, sajat, allapot) {
  if (eloAllapot(allapot)) return null;
  if (!eloAllapot(elozo) && !(elozo === undefined && sajat)) return null;
  if (allapot === 'kesz') return 'kesz';
  return 'hiba';
}
