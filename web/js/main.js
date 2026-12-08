// main.js — a Strings felület belépője: betöltés a mentésből, a modulok bekötése, mentés-figyelés.

import { A, figyel, jelez, docCsere, visszavon, ujra, veremAtvezet, kijelol } from './allapot.js';
import { masol } from './modell.js';
import * as G from './geometria.js';
import { $ } from './dom.js';
import { rajzInit, rajzol, nezetAlkalmaz, nezetMozgat, nezetCel, nezetMozog, tablaMeret, kijelolesRajzol, madzagUtemez } from './rajz.js';
import { kezelesInit } from './kezeles.js';
import { szerkesztInit, bevitelben } from './szerkeszto.js';
import { feluletInit, allapotJelzo, hibaLap, ertesit, csakOlvashatoJelzes } from './feluletek.js';
import { linkInit } from './linkek.js';
import { csatolmanyInit } from './csatolmany.js';
import { kutatasInit, kutatasok } from './kutatas.js';
import { kutatasAllapot } from './kutatas_kepesseg.js';
import { keresesInit } from './kereses.js';
import { mentoIndit } from './api.js';
import { beallitasokInit, temaInit } from './beallitasok.js';

async function indul() {
  const parameterek = new URLSearchParams(window.location.search);
  const kertNev = parameterek.get('t') || 'fo';
  A.nev = /^[a-z0-9][a-z0-9-]{0,39}$/.test(kertNev) ? kertNev : 'fo';
  const ujCim = parameterek.get('cim'); // új tábla létrehozásakor a váltó adja át a címét
  temaInit();   // a kinézet a tema-elo.js-ből már fent van; ez az állapotba veszi, és a szerver beállításával egyezteti
  rajzInit($('#tabla'));

  const mento = mentoIndit({
    nev: A.nev,
    ujCim: ujCim ? ujCim.slice(0, 60) : null,
    docLekero: () => {
      const { sz, m } = tablaMeret();
      A.doc.nezet = G.nezette(nezetCel(), sz, m); // a nézet a mentéssel utazik, de önmagában nem „piszkít”
      return A.doc;
    },
    docCsere: (doc, opts) => docCsere(doc, opts),
    // csak olvasható módban a „mentve” nem igaz állítás: a jelző mindig a „csak olvasható”-t mutatja
    jelzo: (s, uzenet) => allapotJelzo(A.csakOlvashato ? 'olvas' : s, uzenet),
    kepessegJelzo: (allapot, { kepessegek, kutatasOk, kutatasAllapot: kutAllapot }) => {
      A.kepessegek = new Set(kepessegek);
      A.kutatas = kutatasAllapot(kepessegek, kutatasOk, kutAllapot);
      A.csakOlvashato = allapot === 'nincs';
      csakOlvashatoJelzes(A.csakOlvashato);
      if (A.csakOlvashato) allapotJelzo('olvas');
    },
    foglalt: () => A.huzas,
    veremAtvezet,
    ertesit,
  });

  window.redstring = {
    // az app Szerkesztés menüje is ezt hívja: szövegbevitel közben a mező saját visszavonása megy
    visszavon: () => (bevitelben() ? document.execCommand('undo') : visszavon()),
    ujra: () => (bevitelben() ? document.execCommand('redo') : ujra()),
    azonnalMent: () => mento.ment({ kenyszer: true }),
    allapot: () => masol(A.doc),
    verzio: () => mento.verzio(),
    mentve: () => !mento.piszkos(),
    nezet: () => ({ ...A.nezet }),
    kepessegek: () => Array.from(A.kepessegek),   // mit tud a szerver (a szín-választó csak `szin` esetén él)
    csakOlvashato: () => A.csakOlvashato,          // képesség nélküli (régi) szerver: a tábla nem mentődik
    nezetMozog: () => nezetMozog(),   // fut-e éppen sima nézetmozgás
    // a nézet eltolása képernyő-képponttal, azonnal (a görgő már nagyít; a próbák ezzel hoznak látótérbe)
    nezetTol: (dx, dy) => { const n = nezetCel(); nezetMozgat({ z: n.z, tx: n.tx - (Number(dx) || 0), ty: n.ty - (Number(dy) || 0) }, { azonnal: true }); },
    kutatasok: () => kutatasok(),   // a folyamatban lévő kutatás-kérések (a próbák is ezt nézik)
    // az app ⌘A menüpontja: szövegbevitel közben hamis (ott a mező szövege jelölődik ki), különben minden kártya és tű
    mindKijelol: () => {
      if (bevitelben() || !A.doc) return false;
      kijelol([...A.doc.kartyak.map((k) => k.id), ...A.doc.tuk.map((t) => t.id)]);
      return true;
    },
  };

  feluletInit({ mento });
  beallitasokInit();
  kezelesInit();
  szerkesztInit();
  linkInit();
  csatolmanyInit();
  keresesInit();
  kutatasInit();

  figyel('doc', (adat) => {
    if (adat.ok === 'szoveg') madzagUtemez(); else rajzol();
    if (adat.ok !== 'kulso') mento.jelez();
  });
  figyel('kijeloles', kijelolesRajzol);

  try {
    A.doc = await mento.betolt();
  } catch (hiba) {
    allapotJelzo('hiba', hiba.message);
    hibaLap(hiba.message, () => window.location.reload());
    return;
  }

  if (ujCim) { // a cím csak a létrehozáshoz kellett: a címsorból kivesszük
    parameterek.delete('cim');
    const q = parameterek.toString();
    window.history.replaceState(null, '', `${window.location.pathname}${q ? `?${q}` : ''}`);
  }

  const { sz, m } = tablaMeret();
  A.nezet = G.nezetbol(A.doc.nezet, sz, m);
  nezetAlkalmaz();
  rajzol();
  jelez('nezet');
  jelez('kijeloles');

  window.addEventListener('pagehide', () => { mento.ment({ keepalive: true, kenyszer: true }); });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) mento.ment({ keepalive: true, kenyszer: true });
    else mento.figyel();
  });

  document.documentElement.classList.add('kesz');

  // A felület a repóból frissül, a háttérprogram csak újraindításkor: a képességet a mentő kérdezi le (api.js `egeszsegLekerdez`),
  // és ha a háttérprogram régi (nincs `szin` képesség), a tábla csak olvasható + tartós jelzés (a régi 0.3 előtti értesítés ebbe olvadt:
  // az is képesség nélküli szerver).
}

indul();
