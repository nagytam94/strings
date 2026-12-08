// racs_ido_meres.js — a pöttyrács KÉPKOCKA-IDEJÉNEK mérője. Az oldalba töltve (WKWebView: racs_ido_wk.swift; Playwright: racs_ido_proba.py)
// a `window.__racsMeres({ mod, mozgas, z, ms })` egy kört mér a valódi nézet-úton (rajz.js `nezetAlkalmaz`), és a számokat adja vissza.
//
//   mod     'nincs'   — a rács SVG-je `display: none` (a pötty-festés kiesik; a JS-oldali sztringépítés marad)
//           'mostani' — az éles rács
//           'lassu'   — pozitív kontroll: a rács `d` attribútumának beírása mesterségesen +30 ms (a mérőnek ezt meg kell látnia)
//   kartya  false → a #vilag (a kártyák, madzagok) rejtve: a rács költsége a kártyák zaja nélkül
//   mozgas  'zoom'    — z = 0,5 ↔ 3 szinuszosan (egy ciklus `ms` alatt), a képernyő közepe körül
//           'pasztaz' — állandó `z`, a nézet körben mozog
//
// Mérőszámok: rAF-időközök (medián, p95, max, ms), a nezetAlkalmaz hívás ideje (medián, p95), a `racsRajzol` SAJÁT ideje külön,
// mozgás nélkül, 800 hívás (20-as tömbök átlaga) (medián, p95), és a pöttyszám az utolsó állásban.
window.__racsMeres = async ({ mod, mozgas, z = 1, ms = 2500, kartya = true }) => {
  const A = (await import('/js/allapot.js')).A;
  const R = await import('/js/rajz.js');
  const tabla = document.querySelector('#tabla');
  const svg = tabla.querySelector('.racs');
  const ut = svg.querySelector('path, rect');
  svg.style.display = mod === 'nincs' ? 'none' : '';
  const vilag = document.querySelector('#vilag');
  vilag.style.display = kartya ? '' : 'none';   // kartya = false: a kártyák nélküli tábla — a rács költsége tisztán
  delete ut.setAttribute;
  if (mod === 'lassu') {
    ut.setAttribute = function (n, v) {
      if (n === 'd') { const t = performance.now(); while (performance.now() - t < 30) { /* mesterséges teher */ } }
      return Element.prototype.setAttribute.call(this, n, v);
    };
  }
  const cx = tabla.clientWidth / 2;
  const cy = tabla.clientHeight / 2;
  const allas = (f) => {   // f: 0..1 a cikluson belül
    if (mozgas === 'zoom') {
      const zz = Math.exp(Math.log(0.5) + (Math.log(3) - Math.log(0.5)) * (1 - Math.cos(2 * Math.PI * f)) / 2);
      return { z: zz, tx: cx - 600 * zz, ty: cy - 400 * zz };
    }
    return { z, tx: 40 + 300 * Math.sin(2 * Math.PI * f), ty: 30 + 200 * Math.sin(4 * Math.PI * f) };
  };
  const szaz = (a, p) => { const s = [...a].sort((x, y) => x - y); return s[Math.min(s.length - 1, Math.floor(p * s.length))]; };
  const frame = () => new Promise((r) => requestAnimationFrame(r));
  await frame(); await frame();
  const dt = []; const hiv = [];
  let elozo = null; let t0 = null;
  await new Promise((kesz) => {
    const lep = (most) => {
      if (t0 === null) t0 = most;
      const f = (most - t0) / ms;
      if (f >= 1) { kesz(); return; }
      if (elozo !== null) dt.push(most - elozo);
      elozo = most;
      A.nezet = allas(f);
      const a = performance.now();
      R.nezetAlkalmaz(true);
      hiv.push(performance.now() - a);
      requestAnimationFrame(lep);
    };
    requestAnimationFrame(lep);
  });
  // a rács SAJÁT ideje, külön, mozgás nélkül (JS-oldal: sztringépítés + attribútum-írás); a pöttyszám a legsűrűbb látható állásból (z = 0,5)
  // (a performance.now() WebKitben ~1 ms-ra kerekített: 20 hívásos tömbök átlagát vesszük, így a tört ms is látszik)
  const sajat = [];
  for (let b = 0; b < (mod === 'lassu' ? 4 : 40); b++) {
    const a = performance.now();
    for (let i = 0; i < 20; i++) R.racsRajzol(allas(((b * 20 + i) % 100) / 100));
    sajat.push((performance.now() - a) / 20);
  }
  R.racsRajzol(mozgas === 'zoom' ? { z: 0.5, tx: 0, ty: 0 } : { z, tx: 0, ty: 0 });
  const d = ut.getAttribute('d') || '';
  const dash = ut.getAttribute('stroke-dasharray') || '';
  const pontok = R.racsPontSzam ? R.racsPontSzam() : null;
  delete ut.setAttribute;
  svg.style.display = '';
  vilag.style.display = '';
  const k = (x) => Math.round(x * 100) / 100;
  return {
    mod, kartya, mozgas, z: mozgas === 'zoom' ? '0.5-3' : z, kocka: dt.length,
    raf_med: k(szaz(dt, 0.5)), raf_p95: k(szaz(dt, 0.95)), raf_max: k(Math.max(...dt)),
    hivas_med: k(szaz(hiv, 0.5)), hivas_p95: k(szaz(hiv, 0.95)),
    racs_med: k(szaz(sajat, 0.5)), racs_p95: k(szaz(sajat, 0.95)),
    d_hossz: d.length, dash, pont: pontok, dpr: window.devicePixelRatio, tabla: [tabla.clientWidth, tabla.clientHeight],
  };
};
