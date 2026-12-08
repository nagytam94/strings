// kutatas_kepesseg.js — a „Kutasd ki” elérhetősége a szerver jelzése szerint (tiszta függvény, külön tesztelve).

export const HIANY_SZOVEG = 'A kutatáshoz Claude Code kell: telepítsd, jelentkezz be (`claude`), majd indítsd újra a Stringset.';

export const ELLENORZES_SZOVEG = 'Kutasd ki (ellenőrzés…)';

/** A szerver `/api/egeszseg` válaszából: `{tilt: bool, ok: string, ellenorzes?: true}`.
 * `kutatas_allapot === 'ellenorzes'`: a szerver még méri a képességet (háttérben) — addig tiltott, `ellenorzes: true`;
 * a felület néhány másodpercenként újrakérdez.
 * A szerver, ha tud a képességről, vagy felsorolja (`kepessegek` ∋ `kutatas`), vagy megmondja, miért nincs (`kutatas_ok`).
 * Egyik sem (régi szerver, vagy nem érkezett válasz): a kutatás NEM tiltott — a régi viselkedés marad, a hibát a kérés mondja. */
export function kutatasAllapot(kepessegek, kutatasOk, allapot = null) {
  if (allapot === 'ellenorzes') return { tilt: true, ok: '', ellenorzes: true };
  const lista = Array.isArray(kepessegek) ? kepessegek : [];
  if (lista.includes('kutatas')) return { tilt: false, ok: '' };
  if (typeof kutatasOk === 'string') return { tilt: true, ok: kutatasOk };
  return { tilt: false, ok: '' };
}
