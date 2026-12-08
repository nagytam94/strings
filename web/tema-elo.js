// tema-elo.js — a mentett kinézet azonnali felvétele (klasszikus, blokkoló szkript a <head>-ben): a lap az első kirajzolás
// ELŐTT megkapja a data-kinezet / data-mod attribútumot, így nincs villanás. A forrás a localStorage tükör; a szerver
// beállítása (js/temak.js `temaInit`) ezt utána egyezteti. A kulcsnevek és az érvényes értékek a js/temak.js-ben is megvannak.
(function () {
  var K = ['papir', 'lime', 'tegla', 'zsalya', 'riport'];
  var M = ['vilagos', 'sotet', 'rendszer'];
  var kinezet = 'papir';
  var mod = 'rendszer';
  try {
    var o = JSON.parse(window.localStorage.getItem('strings.kinezet') || 'null');
    if (o && K.indexOf(o.kinezet) >= 0) kinezet = o.kinezet;
    if (o && M.indexOf(o.mod) >= 0) mod = o.mod;
  } catch (e) { /* nincs tároló: az alap marad */ }
  var sotet = mod === 'sotet' || (mod === 'rendszer' && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
  var gyoker = document.documentElement;
  gyoker.setAttribute('data-kinezet', kinezet);
  gyoker.setAttribute('data-mod', kinezet === 'papir' || !sotet ? 'vilagos' : 'sotet');
})();
