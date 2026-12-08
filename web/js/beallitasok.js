// beallitasok.js — a Beállítások-panel (fogaskerék-gomb és ⌘,): kinézet, Claude (Kutasd ki), AI-hozzáférés, adatmappa, névjegy.
// A szerver végpontjai: GET/POST `beallitasok`, POST `beallitasok/kutatas-ellenorzes | parancs | mappa-megnyit | mappa-csere | mappa-alap`.
// Felhasználói / szerver-szöveg CSAK szövegcsomópontként kerül a DOM-ba (a `h` építő), innerHTML nincs.

import { h, ikon, $ } from './dom.js';
import { keres } from './api.js';
import { KINEZETEK, MODOK, alkalmaz, mentettBetolt, mentettIr, mostani, modFeloldas, rendszerFigyel } from './temak.js';

const GITHUB = 'https://github.com/nagytam94/strings';
const hid = () => (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.redstring) || null;
const hibaSzoveg = (v, alap) => (v && v.adat && v.adat.hiba) || alap;
const FIGYEL_MS = 1500;
const FIGYEL_MAX = 14;

const S = {
  adat: null,          // a szerver képe (GET beallitasok)
  hiba: '',            // a panel tetején látszó hiba (nem sikerült kérés)
  csere: null,         // mappa-csere megerősítésre vár: { ut } | { mezo: true, ut: '' } (böngészőben nincs natív választó)
  csereEredmeny: null, // a kész mappa-csere összegzése
  parancsUzenet: '',   // a parancs-bekötés kimenete
  foglalt: '',         // épp futó művelet kulcsa (gomb letiltásához)
  figyelDb: 0,
  figyelOra: null,
};

const panel = () => $('#beallitasok-panel');
const nyitva = () => { const p = panel(); return !!p && !p.hidden; };

// ── adatok ─────────────────────────────────────────────────────────────────

async function hivas(ut, body = null, idokorlat = 10000) {
  return keres(ut, body === null ? { idokorlat } : { method: 'POST', body, idokorlat });
}

async function betolt() {
  const v = await keres('beallitasok');
  if (v.ok && v.adat && v.adat.beallitasok) { S.adat = v.adat; S.hiba = ''; }
  else S.hiba = v.status === 404 ? 'A háttérprogram régi, ezt még nem tudja: lépj ki (⌘Q), és nyisd meg újra a Stringset.' : hibaSzoveg(v, 'A beállítások nem olvashatók.');
  rajzol();
  figyelIndit();
}

/** Amíg a szerver még mér (Claude-ellenőrzés), néhány másodpercenként újrakérdez (legfeljebb FIGYEL_MAX-szor). */
function figyelIndit() {
  clearTimeout(S.figyelOra);
  const k = S.adat && S.adat.kutatas;
  const meg = k && (k.allapot === 'ellenorzes' || (k.allapot === 'van' && !k.claude && !k.kornyezet_ki));
  if (!nyitva() || !meg || S.figyelDb >= FIGYEL_MAX) return;
  S.figyelDb += 1;
  S.figyelOra = setTimeout(betolt, FIGYEL_MS);
}

async function ir(valtozas) {
  const v = await hivas('beallitasok', valtozas);
  if (v.ok && v.adat && v.adat.beallitasok) { S.adat = v.adat; S.hiba = ''; }
  else S.hiba = hibaSzoveg(v, 'A beállítás nem mentődött.');
  rajzol();
  return v.ok;
}

// ── kinézet ────────────────────────────────────────────────────────────────

async function kinezetValaszt(kinezet, mod) {
  alkalmaz(kinezet, mod);                 // azonnal: a felület nem vár a szerverre
  mentettIr(kinezet, mod);
  rajzol();
  await ir({ kinezet, mod });
}

function csempe(k, aktiv, mod) {
  const tenyleges = modFeloldas(k.id, mod);
  const b = h('button', { class: 'bea-csempe', type: 'button', role: 'radio', 'aria-checked': k.id === aktiv ? 'true' : 'false', 'data-f': `k-${k.id}`,
    title: `${k.nev} — ${k.motto}` },
    h('span', { class: 'bea-minta', 'data-kinezet': k.id, 'data-mod': tenyleges, 'aria-hidden': 'true' },
      h('span', { class: 'bea-minta-kartya' }, h('i', { class: 'bea-minta-sor' }), h('i', { class: 'bea-minta-sor rovid' })),
      h('span', { class: 'bea-minta-madzag' }),
      h('span', { class: 'bea-minta-tu' }),
      h('span', { class: 'bea-minta-betu' }, 'Aa')),
    h('span', { class: 'bea-csempe-nev' }, k.nev),
    h('span', { class: 'bea-csempe-motto' }, k.motto));
  b.addEventListener('click', () => kinezetValaszt(k.id, mostani().mod));
  return b;
}

function kinezetResz() {
  const m = mostani();
  const papir = m.kinezet === 'papir';
  return h('section', { class: 'bea-resz' },
    h('h3', { class: 'bea-cim' }, 'Kinézet'),
    h('div', { class: 'bea-csempek', role: 'radiogroup', 'aria-label': 'Kinézet' }, KINEZETEK.map((k) => csempe(k, m.kinezet, m.mod))),
    h('div', { class: 'bea-mod', role: 'radiogroup', 'aria-label': 'Világos vagy sötét' }, MODOK.map((x) => {
      const b = h('button', { class: 'bea-mod-gomb', type: 'button', role: 'radio', 'aria-checked': !papir && x.id === m.mod ? 'true' : 'false',
        disabled: papir ? true : null, 'data-f': `m-${x.id}` }, x.nev);
      b.addEventListener('click', () => kinezetValaszt(m.kinezet, x.id));
      return b;
    })),
    papir ? h('p', { class: 'bea-sugo' }, 'A Papír csak világos. A többi kinézet világos és sötét is lehet.') : null);
}

// ── Claude (Kutasd ki) ─────────────────────────────────────────────────────

function kapcsolo(felirat, leiras, be, letiltva, fn, kulcs) {
  const b = h('button', { class: 'bea-kapcsolo', type: 'button', role: 'switch', 'aria-checked': be ? 'true' : 'false', 'data-f': kulcs, disabled: letiltva ? true : null },
    h('span', { class: 'bea-kapcsolo-sin' }, h('span', { class: 'bea-kapcsolo-gomb' })),
    h('span', { class: 'bea-kapcsolo-szoveg' }, h('b', {}, felirat), leiras ? h('small', {}, leiras) : null));
  b.addEventListener('click', fn);
  return b;
}

const jelzes = (szoveg, fajta) => h('span', { class: 'bea-jelzes', 'data-s': fajta }, szoveg);

function claudeResz() {
  const k = S.adat && S.adat.kutatas;
  if (!k) return h('section', { class: 'bea-resz' }, h('h3', { class: 'bea-cim' }, 'Claude (Kutasd ki)'), h('p', { class: 'bea-sugo' }, 'betöltés…'));
  let allapot;
  if (k.kornyezet_ki) allapot = jelzes('Kikapcsolva a környezetből', 'nincs');
  else if (k.allapot === 'van') allapot = jelzes('Elérhető', 'van');
  else if (k.allapot === 'ellenorzes') allapot = jelzes('Ellenőrzés…', 'var');
  else allapot = jelzes('Nincs', 'nincs');
  const claude = k.claude && k.claude.ut
    ? h('p', { class: 'bea-sor' }, h('span', {}, 'Claude Code'), h('code', { class: 'bea-ut' }, k.claude.ut), k.claude.verzio ? h('small', {}, k.claude.verzio) : null)
    : null;
  const ujra = h('button', { class: 'gomb', type: 'button', disabled: S.foglalt === 'kut' || k.kornyezet_ki ? true : null }, 'Újraellenőrzés');
  ujra.addEventListener('click', async () => {
    S.foglalt = 'kut'; S.figyelDb = 0; rajzol();
    const v = await hivas('beallitasok/kutatas-ellenorzes', {});
    S.foglalt = '';
    if (v.ok && v.adat && v.adat.beallitasok) { S.adat = v.adat; S.hiba = ''; } else S.hiba = hibaSzoveg(v, 'Az ellenőrzés nem indult el.');
    rajzol(); figyelIndit();
  });
  return h('section', { class: 'bea-resz' },
    h('h3', { class: 'bea-cim' }, 'Claude (Kutasd ki)'),
    h('div', { class: 'bea-fej-sor' }, h('span', {}, 'A Kutasd ki a Claude Code-ot használja.'), allapot),
    claude,
    k.kornyezet_ki ? h('p', { class: 'bea-sugo' }, 'A REDSTRING_KUTATAS=ki környezeti változó erősebb a kapcsolónál: amíg be van állítva, a kutatás ki van kapcsolva.') : null,
    k.beallitas_hiba ? h('p', { class: 'bea-sugo', 'data-s': 'hiba' }, k.beallitas_hiba.charAt(0).toUpperCase() + k.beallitas_hiba.slice(1) + '. Kapcsold be újra a kapcsolóval (az felülírja a sérült fájlt).') : null,
    k.allapot === 'nincs' && !k.kornyezet_ki
      ? h('p', { class: 'bea-sugo' }, 'Telepítsd a Claude Code-ot, és lépj be vele (futtasd a terminálban: claude). Utána nyomd meg az Újraellenőrzést.') : null,
    k.allapot === 'nincs' && !k.kornyezet_ki && k.ok && !/Beállításokban/.test(k.ok) ? h('p', { class: 'bea-sugo' }, k.ok.charAt(0).toUpperCase() + k.ok.slice(1) + '.') : null,
    kapcsolo('Kutasd ki használata', 'Kikapcsolva a Kutasd ki gomb nem kínálkozik.', k.kapcsolo, k.kornyezet_ki, () => ir({ kutatas: !k.kapcsolo }), 'kut-kapcsolo'),
    h('div', { class: 'bea-gombok' }, ujra));
}

// ── AI-hozzáférés ─────────────────────────────────────────────────────────

function aiResz() {
  const ai = S.adat && S.adat.ai;
  const sor = [h('h3', { class: 'bea-cim' }, 'AI-hozzáférés'),
    h('p', { class: 'bea-sugo' }, 'Claude Code, Codex és Cursor a redstring paranccsal olvassa és bővíti a táblát.')];
  if (!ai) return h('section', { class: 'bea-resz' }, ...sor, h('p', { class: 'bea-sugo' }, 'betöltés…'));
  const p = ai.parancs;
  const kot = h('button', { class: 'gomb', type: 'button', disabled: p.be || S.foglalt === 'parancs' ? true : null }, p.be ? 'Bekötve' : 'Bekötés');
  kot.addEventListener('click', async () => {
    S.foglalt = 'parancs'; rajzol();
    const v = await hivas('beallitasok/parancs', {}, 40000);
    S.foglalt = '';
    if (v.ok && v.adat) {
      S.parancsUzenet = v.adat.uzenet || '';
      if (v.adat.parancs) S.adat = { ...S.adat, ai: { parancs: v.adat.parancs, skill: v.adat.skill } };
      S.hiba = v.adat.ok === false ? 'A parancs bekötése nem sikerült.' : '';
    } else S.hiba = hibaSzoveg(v, 'A parancs bekötése nem sikerült.');
    rajzol();
  });
  return h('section', { class: 'bea-resz' }, ...sor,
    h('p', { class: 'bea-sor' }, h('span', {}, 'redstring parancs'), jelzes(p.be ? 'Bekötve' : (p.ismeretlen_van ? 'Más fájl áll a helyén' : 'Nincs bekötve'), p.be ? 'van' : 'nincs'), h('code', { class: 'bea-ut' }, p.ut)),
    h('p', { class: 'bea-sor' }, h('span', {}, 'Claude-skill'), jelzes(ai.skill.be ? 'Telepítve' : 'Nincs telepítve', ai.skill.be ? 'van' : 'nincs'), h('code', { class: 'bea-ut' }, ai.skill.ut)),
    S.parancsUzenet ? h('pre', { class: 'bea-kimenet' }, S.parancsUzenet) : null,
    h('div', { class: 'bea-gombok' }, kot));
}

// ── adatok: hova ment ─────────────────────────────────────────────────────

const szamForma = new Intl.NumberFormat('hu-HU', { maximumFractionDigits: 1 });
function meretSzoveg(b) {
  if (b < 1024) return `${b} B`;
  if (b < 1024 * 1024) return `${szamForma.format(b / 1024)} KB`;
  return `${szamForma.format(b / (1024 * 1024))} MB`;
}

async function mappaValaszt() {
  const mezo = hid();
  if (!mezo) { S.csere = { mezo: true, ut: '' }; rajzol(); return; }
  let valasz = null;
  try { valasz = await mezo.postMessage({ tett: 'mappaValaszt' }); } catch { valasz = null; }
  if (Array.isArray(valasz) && typeof valasz[0] === 'string' && valasz[0]) { S.csere = { ut: valasz[0] }; S.csereEredmeny = null; }
  rajzol();
}

async function csereVegrehajt() {
  const ut = S.csere && S.csere.ut;
  if (!ut) return;
  S.foglalt = 'csere'; rajzol();
  const v = await hivas('beallitasok/mappa-csere', { ut }, 600000);   // nagy táblakészlet másolása sokáig tarthat
  S.foglalt = '';
  if (v.ok && v.adat) { S.csereEredmeny = v.adat; S.csere = null; S.hiba = ''; await betolt(); return; }
  S.hiba = hibaSzoveg(v, 'A mappa cseréje nem sikerült.');
  rajzol();
}

async function alapraVissza() {
  S.foglalt = 'alap'; rajzol();
  const v = await hivas('beallitasok/mappa-alap', {});
  S.foglalt = '';
  if (v.ok) { S.hiba = ''; S.csereEredmeny = null; await betolt(); return; }
  S.hiba = hibaSzoveg(v, 'A visszaállítás nem sikerült.');
  rajzol();
}

async function ujrainditas() {
  const mezo = hid();
  if (!mezo) return;
  try { await mezo.postMessage({ tett: 'ujrainditas' }); } catch { /* az app kilép; ha nem sikerült, a kézi kilépés marad */ }
}

function adatResz() {
  const a = S.adat && S.adat.adat;
  const sor = [h('h3', { class: 'bea-cim' }, 'Adatok — hova ment')];
  if (!a) return h('section', { class: 'bea-resz' }, ...sor, h('p', { class: 'bea-sugo' }, 'betöltés…'));
  const fm = h('button', { class: 'gomb', type: 'button', 'data-f': 'finder' }, h('span', { 'data-ikon': 'mappa' }), h('span', {}, 'Megnyitás a Finderben'));
  fm.querySelector('[data-ikon]').append(ikon('mappa', 15));
  fm.addEventListener('click', async () => {
    const v = await hivas('beallitasok/mappa-megnyit', {});
    if (!v.ok) { S.hiba = hibaSzoveg(v, 'A mappa nem nyílt meg.'); rajzol(); }
  });
  const alap = a.valasztott && !a.kovetkezo_alap && !a.kornyezeti
    ? h('button', { class: 'gomb', type: 'button', disabled: S.foglalt ? true : null, 'data-f': 'alap', title: 'Csak a választást törli, adatot nem' }, 'Vissza az alapmappához') : null;
  if (alap) alap.addEventListener('click', alapraVissza);
  const ujra = a.kovetkezo && hid() ? h('button', { class: 'gomb elso', type: 'button', 'data-f': 'ujra' }, 'Újraindítás most') : null;
  if (ujra) ujra.addEventListener('click', ujrainditas);
  const csere = h('button', { class: 'gomb', type: 'button', disabled: a.kornyezeti || S.foglalt === 'csere' ? true : null, 'data-f': 'csere' }, 'Mappa cseréje…');
  csere.addEventListener('click', mappaValaszt);
  let megerosit = null;
  if (S.csere && S.csere.mezo) {
    const be = h('input', { type: 'text', placeholder: '~/Dokumentumok/Strings', 'aria-label': 'Az új mappa útja', value: S.csere.ut, maxlength: '1000' });
    const tovabb = h('button', { class: 'gomb', type: 'button' }, 'Tovább');
    be.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); tovabb.click(); } });
    tovabb.addEventListener('click', () => { const ut = be.value.trim(); if (ut) { S.csere = { ut }; rajzol(); } });
    megerosit = h('div', { class: 'bea-doboz' }, h('p', {}, 'Add meg az új mappa teljes útját (a Strings appban mappaválasztó nyílik).'), h('div', { class: 'bea-mezo-sor' }, be, tovabb));
  } else if (S.csere && S.csere.ut) {
    const igen = h('button', { class: 'gomb elso', type: 'button', disabled: S.foglalt === 'csere' ? true : null }, S.foglalt === 'csere' ? 'Másolás…' : 'Másolás és váltás');
    const nem = h('button', { class: 'gomb', type: 'button', disabled: S.foglalt === 'csere' ? true : null }, 'Mégse');
    igen.addEventListener('click', csereVegrehajt);
    nem.addEventListener('click', () => { S.csere = null; rajzol(); });
    megerosit = h('div', { class: 'bea-doboz' },
      h('p', {}, 'Új mappa: ', h('code', { class: 'bea-ut' }, S.csere.ut)),
      h('p', { class: 'bea-sugo' }, 'A táblák, a mentések és a csatolt képek átmásolódnak ide. A mostani mappa érintetlen marad, és ami az újban már megvan, azt nem írom felül. Az új mappa az app újraindítása után válik aktívvá. Ami a másolás és az újraindítás között változik a táblákon, az a RÉGI mappában marad — ezért indítsd újra rögtön a másolás után (a gomb ott lesz).'),
      h('div', { class: 'bea-gombok' }, igen, nem));
  }
  const e = S.csereEredmeny;
  return h('section', { class: 'bea-resz' }, ...sor,
    h('p', { class: 'bea-sugo' }, 'Itt vannak a tábláid, a mentéseik és a csatolt képeik.'),
    h('p', { class: 'bea-ut-sor' }, h('code', { class: 'bea-ut' }, a.mappa)),
    h('p', { class: 'bea-sugo' }, `${a.tablak} tábla · ${meretSzoveg(a.meret)}`),
    a.kornyezeti ? h('p', { class: 'bea-sugo' }, 'A REDSTRING_MAPPA környezeti változó rögzíti a mappát, ezért a csere itt nem érhető el.') : null,
    a.kovetkezo ? h('p', { class: 'bea-figyelem' }, `Az app újraindítása után vált${a.kovetkezo_alap ? ' vissza az alapmappára' : ''}: `, h('code', { class: 'bea-ut' }, a.kovetkezo), '. Addig a `redstring` parancs is a mostani mappát használja, és minden, amit a táblán most változtatsz, a mostani (régi) mappában marad — ezért érdemes most újraindítani. A mostani mappa érintetlen marad.', hid() ? ' ' : ' Lépj ki (⌘Q), és nyisd meg újra a Stringset.') : null,
    e && !a.kovetkezo ? h('p', { class: 'bea-figyelem' }, `Kész: ${e.masolt} fájl átmásolva${e.megvolt ? `, ${e.megvolt} már ott volt (azokat nem írtam felül)` : ''}. A régi mappa érintetlen.`) : null,
    megerosit,
    h('div', { class: 'bea-gombok' }, ujra, fm, csere, alap));
}

// ── névjegy ───────────────────────────────────────────────────────────────

function nevjegyResz() {
  const verzio = S.adat && S.adat.verzio ? S.adat.verzio : '';
  const link = h('a', { href: GITHUB, target: '_blank', rel: 'noopener noreferrer', class: 'bea-link' }, GITHUB);
  return h('section', { class: 'bea-resz' },
    h('h3', { class: 'bea-cim' }, 'Névjegy'),
    h('p', { class: 'bea-sor' }, h('b', {}, 'Strings'), verzio ? h('span', {}, verzio) : null, h('span', {}, `port ${window.location.port || '—'}`), h('span', {}, 'MIT licenc')),
    h('p', { class: 'bea-sor' }, link),
    h('p', { class: 'bea-sugo' }, 'A táblád a gépeden marad. Kivétel: ha használod a »Kutasd ki«-t (alapból be van kapcsolva, a Beállításokban kikapcsolható), a kártya címe és alpontjai (legfeljebb 600 karakter) a Claude Code-on át a Claude-hoz kerülnek.'));
}

// ── a panel ───────────────────────────────────────────────────────────────

function rajzol() {
  const p = panel();
  if (!p) return;
  const fok = document.activeElement && p.contains(document.activeElement) ? document.activeElement.getAttribute('data-f') : null;
  const zar = h('button', { class: 'ikon-gomb', type: 'button', title: 'Bezárás (Esc)', 'aria-label': 'Bezárás', 'data-f': 'zar' }, ikon('x', 14));
  zar.addEventListener('click', () => beallitasokValt(false));
  p.replaceChildren(
    h('div', { class: 'panel-fej' }, h('h2', { class: 'panel-cim' }, 'Beállítások'), zar),
    ...(S.hiba ? [h('p', { class: 'bea-hiba', role: 'alert' }, S.hiba)] : []),
    kinezetResz(), claudeResz(), aiResz(), adatResz(), nevjegyResz());
  if (fok) {
    const el = p.querySelector(`[data-f="${fok}"]`);
    if (el && !el.disabled) el.focus({ preventScroll: true });
  }
}

export function beallitasokValt(nyit = !nyitva()) {
  const p = panel();
  if (!p) return;
  if (!nyit) { p.hidden = true; clearTimeout(S.figyelOra); return; }
  for (const id of ['#mentesek-panel', '#sugo-panel']) { const m = $(id); if (m) m.hidden = true; }
  S.figyelDb = 0;
  p.hidden = false;
  rajzol();
  const zar = p.querySelector('[data-f="zar"]');
  if (zar) zar.focus({ preventScroll: true });
  betolt();
}

/** A fejléc fogaskerék-gombja, ⌘, és Esc; a Swift app menüje a `window.redstring.beallitasokNyit()`-et hívja. */
export function beallitasokInit() {
  const g = $('#g-beall');
  if (g) {
    g.append(ikon('fogaskerek', 15));
    g.addEventListener('click', () => beallitasokValt());
  }
  window.redstring = window.redstring || {};
  window.redstring.beallitasokNyit = () => beallitasokValt(true);
  document.addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === ',') { e.preventDefault(); beallitasokValt(true); return; }
    if (e.key === 'Escape' && nyitva()) { e.preventDefault(); beallitasokValt(false); }
  });
}

/** Induláskor (a main.js hívja): a tükörből felvett kinézet állapotba vétele, a rendszer-mód figyelése, majd a szerver
 *  beállításával egyeztetés (a tema-elo.js a localStorage-tükörből az első kirajzolás előtt már felvette a kinézetet). */
export async function temaInit() {
  const t = mentettBetolt();
  alkalmaz(t.kinezet, t.mod);
  rendszerFigyel();
  const v = await keres('beallitasok');
  const b = v.ok && v.adat && v.adat.beallitasok;
  if (!b) return;
  const m = mostani();
  if (b.kinezet !== m.kinezet || b.mod !== m.mod) alkalmaz(b.kinezet, b.mod);
  mentettIr(b.kinezet, b.mod);
}
