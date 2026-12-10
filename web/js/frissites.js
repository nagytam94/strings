// frissites.js — a „Frissítés” sor és a fogaskerék-jelzés tiszta (DOM nélküli) logikája; a rajzolás a beallitasok.js-ben van.
// A szerver képe: GET `frissites` → { elerheto, verzio, legfrissebb, uj, utolso_kereses, auto, hely_irhato, parancs, jegyzet_url,
// utolso_eredmeny, hiba, keres_folyamatban }. Belső (nem publikus) buildben `elerheto: false` → semmi nem látszik.

/** A verzió-szöveg a Swift-hídnak: ugyanaz a minta, mint ott (csak számok, 2–4 tag) — a híd amúgy is ellenőrzi. */
export const VERZIO_MINTA = /^[0-9]+(\.[0-9]+){1,3}$/;

/** Ezt írja a felület a tiltott frissítő gomb mellé (futó Kutasd ki). */
export const KUTATAS_FUT_SZOVEG = 'Fut egy Kutasd ki — várd meg, vagy állítsd le.';
/** Ezt írja ki, ha a frissítés miatti kilépés elmaradt (Mégsem a mentés-kérdésnél). */
export const FRISSITES_ELMARAD_SZOVEG = 'A frissítés elmaradt: a Strings nem lépett ki.';

/**
 * A „Frissítés” sor nézet-modellje, vagy null (a sor rejtve: nincs adat / régi szerver / belső build).
 * `hidVan`: az oldalt a Strings app tölti be (van natív híd), ezért cserélhet magán.
 */
export function frissitesNezet(adat, hidVan) {
  if (!adat || adat.elerheto !== true) return null;
  const uj = adat.uj === true && typeof adat.legfrissebb === 'string' && VERZIO_MINTA.test(adat.legfrissebb);
  let allapot;
  if (uj) allapot = { fajta: 'van', szoveg: `Új verzió: ${adat.legfrissebb}` };
  else if (adat.hiba && !adat.legfrissebb) allapot = { fajta: 'nincs', szoveg: 'Nem sikerült megnézni' };
  else if (adat.legfrissebb) allapot = { fajta: 'van', szoveg: 'Naprakész' };
  else allapot = { fajta: 'var', szoveg: 'Még nem kerestem' };
  // a gomb csak akkor, ha az app maga cserélheti magát (híd + írható hely); különben az egysoros parancs
  const gomb = uj && adat.hely_irhato === true && !!hidVan;
  return {
    verzio: String(adat.verzio || ''),
    uj,
    legfrissebb: uj ? adat.legfrissebb : (adat.legfrissebb || null),
    allapot,
    hiba: typeof adat.hiba === 'string' && adat.hiba ? adat.hiba : '',
    frissitGomb: gomb,
    kutatasFut: adat.kutatas_fut === true,          // fut egy „Kutasd ki” munkás: a frissítő gomb tiltva (a szerver is 409-et adna)
    kutatasFutSzoveg: KUTATAS_FUT_SZOVEG,
    parancsKell: uj && !gomb && typeof adat.parancs === 'string' && adat.parancs !== '',
    parancsOka: !hidVan ? 'nincs-hid' : 'nem-irhato',
    parancs: typeof adat.parancs === 'string' ? adat.parancs : '',
    jegyzetUrl: typeof adat.jegyzet_url === 'string' && /^https:\/\//.test(adat.jegyzet_url) ? adat.jegyzet_url : '',
    auto: adat.auto === true,
    eredmeny: eredmenyNezet(adat.utolso_eredmeny),
    utolsoKereses: typeof adat.utolso_kereses === 'string' ? adat.utolso_kereses : '',
  };
}

/** A frissítő-napló utolsó eredménye: { ok, szoveg } vagy null. */
export function eredmenyNezet(e) {
  if (!e || typeof e !== 'object' || typeof e.szoveg !== 'string' || !e.szoveg) return null;
  return { ok: e.ok === true, szoveg: e.szoveg };
}

/** Kell-e pötty a fogaskerékre (új verzió, publikus buildben)? */
export const pottyKell = (adat) => !!adat && adat.elerheto === true && adat.uj === true;

/** A fogaskerék-gomb `aria-label`-je és `title`-je a jelzéssel / nélküle. */
export function fogaskerekFelirat(adat) {
  if (!pottyKell(adat)) return { aria: 'Beállítások', title: 'Beállítások (⌘,)' };
  const v = typeof adat.legfrissebb === 'string' ? ` (${adat.legfrissebb})` : '';
  return { aria: `Beállítások — elérhető frissítés${v}`, title: `Beállítások (⌘,) — elérhető frissítés${v}` };
}

/** Az utolsó keresés ideje (ISO) → „2026. 12. 10. 12:00” a felhasználó időzónájában; hibás érték → ''. */
export function idoSzoveg(iso) {
  const d = new Date(iso);
  if (!iso || Number.isNaN(d.getTime())) return '';
  return d.toLocaleString('hu-HU', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
}
