// A Markdown-elemző tesztjei. Futtatás: node --test tesztek/js/
import test from 'node:test';
import assert from 'node:assert/strict';
import { mdElemez, biztonsagosUrl } from '../../web/js/markdown.js';

const blokkok = (s, o) => mdElemez(s, o).blokkok;
const egy = (s) => blokkok(s)[0];
const sz = (s) => ({ t: 'sz', s });

// A fa összes inline- és blokk-csomópontján végigmegy.
function bejar(csomo, f) {
  if (Array.isArray(csomo)) { csomo.forEach((c) => bejar(c, f)); return; }
  if (!csomo || typeof csomo !== 'object') return;
  f(csomo);
  for (const k of ['sor', 'blokkok', 'elemek', 'gyerekek', 'fej', 'sorok']) if (csomo[k]) bejar(csomo[k], f);
}
function osszes(s, tipus) {
  const ki = [];
  bejar(mdElemez(s).blokkok, (c) => { if (c.t === tipus) ki.push(c); });
  return ki;
}
// Az inline-ok sima szöveges alakja (hogy "szövegként megmaradt"-at lehessen ellenőrizni).
function laposSzoveg(csomok) {
  let s = '';
  bejar(csomok, (c) => { if (c.t === 'sz') s += c.s; });
  return s;
}
function ido(f) { const t = process.hrtime.bigint(); f(); return Number(process.hrtime.bigint() - t) / 1e6; }

// ---------- blokkok ----------
test('címsorok 1-6, záró # levágva, # szóköz nélkül nem cím', () => {
  for (let i = 1; i <= 6; i++) assert.deepEqual(egy('#'.repeat(i) + ' Cím'), { t: 'cim', szint: i, sor: [sz('Cím')] });
  assert.deepEqual(egy('## Cím ##'), { t: 'cim', szint: 2, sor: [sz('Cím')] });
  assert.deepEqual(egy('####### hét'), { t: 'bek', sor: [sz('####### hét')] });
  assert.deepEqual(egy('#címke'), { t: 'bek', sor: [sz('#címke')] });
});

test('bekezdés: sorok szóközzel összefűzve, két szóköz és backslash sortörés', () => {
  assert.deepEqual(egy('egy\nkettő'), { t: 'bek', sor: [sz('egy kettő')] });
  assert.deepEqual(egy('egy  \nkettő'), { t: 'bek', sor: [sz('egy'), { t: 'tores' }, sz('kettő')] });
  assert.deepEqual(egy('egy\\\nkettő'), { t: 'bek', sor: [sz('egy'), { t: 'tores' }, sz('kettő')] });
  assert.equal(blokkok('a\n\nb').length, 2);
  assert.deepEqual(egy('vége  '), { t: 'bek', sor: [sz('vége')] });
});

test('listák: sima, rendezett, pipa, beágyazás 3 szint', () => {
  const l = egy('- a\n- b\n* c\n+ d');
  assert.equal(l.t, 'lista');
  assert.equal(l.rendezett, false);
  assert.deepEqual(l.elemek.map((e) => laposSzoveg(e.sor)), ['a', 'b', 'c', 'd']);
  const r = egy('1. egy\n2. kettő\n3) három');
  assert.equal(r.rendezett, true);
  assert.equal(r.elemek.length, 3);
  const p = egy('- [ ] nyitott\n- [x] kész\n- [X] másik\n- sima\n- [x]nemPipa');
  assert.deepEqual(p.elemek.map((e) => e.pipa), [false, true, true, null, null]);
  assert.equal(laposSzoveg(p.elemek[1].sor), 'kész');
  const b = egy('- a\n  - b\n    - c\n      - d\n- e');
  assert.equal(b.elemek.length, 2);
  const b1 = b.elemek[0].gyerekek[0];
  assert.equal(b1.t, 'lista');
  assert.equal(laposSzoveg(b1.elemek[0].sor), 'b');
  assert.equal(laposSzoveg(b1.elemek[0].gyerekek[0].elemek[0].sor), 'c');
  assert.equal(b1.elemek[0].gyerekek[0].elemek[0].gyerekek[0].t, 'lista');
  // tabulátoros behúzás, 4 szóközös behúzás
  const tab = egy('- a\n\t- b\n\t\t- c');
  assert.equal(tab.elemek[0].gyerekek[0].elemek[0].gyerekek[0].elemek[0].sor[0].s, 'c');
  const negy = egy('1. a\n    - b');
  assert.equal(negy.elemek[0].gyerekek[0].t, 'lista');
  // rendezett alatt 2 szóközös gyerek, lusta folytatás, kód az elemben
  assert.equal(egy('1. a\n  - b').elemek[0].gyerekek[0].t, 'lista');
  assert.equal(laposSzoveg(egy('- a\nfolyt').elemek[0].sor), 'a folyt');
  assert.equal(egy('- a\n  ```\n  x\n  ```').elemek[0].gyerekek[0].t, 'kod');
  // üres sor két lista között, rendezett/rendezetlen váltás
  assert.equal(blokkok('- a\n\n- b').length, 1);
  assert.equal(blokkok('- a\n1. b').length, 2);
});

test('idézet, beágyazott idézet és lista benne', () => {
  const q = egy('> egy\n> kettő\n>\n> - x');
  assert.equal(q.t, 'idezet');
  assert.equal(q.blokkok[0].t, 'bek');
  assert.equal(laposSzoveg(q.blokkok[0].sor), 'egy kettő');
  assert.equal(q.blokkok[1].t, 'lista');
  const n = egy('> a\n> > b');
  assert.equal(n.blokkok[1].t, 'idezet');
});

test('kódkerítés: tartalom érintetlen, nyelv, lezáratlan a végéig tart', () => {
  assert.deepEqual(egy('```js\nconst a = **1**;\n  # nem cím\n```'), { t: 'kod', nyelv: 'js', szoveg: 'const a = **1**;\n  # nem cím' });
  assert.deepEqual(egy('~~~\nx\n~~~'), { t: 'kod', nyelv: '', szoveg: 'x' });
  const l = blokkok('előtte\n\n```py\nsor1\n\nsor2');
  assert.deepEqual(l[1], { t: 'kod', nyelv: 'py', szoveg: 'sor1\n\nsor2' });
  assert.equal(blokkok('```\na\n```\nután').length, 2);
  // hosszabb kerítés belül rövidebbet nem zár le
  assert.equal(egy('````\n```\nx\n````').szoveg, '```\nx');
  // a nyelv-címke nem hordozhat jelölést
  assert.equal(egy('```js"onload=x\nq\n```').nyelv, 'jsonloadx');
});

test('vízszintes vonal', () => {
  for (const v of ['---', '***', '___', '- - -', '*****']) assert.deepEqual(egy(v), { t: 'vonal' }, v);
  assert.equal(egy('--').t, 'bek');
  assert.deepEqual(blokkok('a\n\n---\n\nb').map((b) => b.t), ['bek', 'vonal', 'bek']);
});

test('tábla: fej, sorok, igazítás-jelölő, escape-elt |, hiányzó cella', () => {
  const t = egy('| a | b |\n|---|:-:|\n| 1 | **2** |\n| 3 |');
  assert.equal(t.t, 'tabla');
  assert.deepEqual(t.fej, [[sz('a')], [sz('b')]]);
  assert.equal(t.sorok.length, 2);
  assert.deepEqual(t.sorok[0][1], [{ t: 'eros', sor: [sz('2')] }]);
  assert.deepEqual(t.sorok[1][1], []);
  assert.equal(egy('a | b\n--|--\n1 | 2').t, 'tabla');
  assert.deepEqual(egy('| x |\n|---|\n| a\\|b |').sorok[0][0], [sz('a|b')]);
  // elválasztó nélkül nem tábla
  assert.equal(egy('| a | b |\n| 1 | 2 |').t, 'bek');
  // oszlopszám eltér -> nem tábla
  assert.equal(egy('| a | b |\n|---|').t, 'bek');
  // a tábla után bekezdés indulhat
  assert.deepEqual(blokkok('| a |\n|---|\n| 1 |\n\nvége').map((b) => b.t), ['tabla', 'bek']);
});

test('frontmatter: csak a fájl elején, nyersen', () => {
  const b = blokkok('---\ncim: Teszt\ncimkek: [a, b]\n---\n# Cím');
  assert.deepEqual(b[0], { t: 'fejlec', szoveg: 'cim: Teszt\ncimkek: [a, b]' });
  assert.equal(b[1].t, 'cim');
  // lezáratlan: nem frontmatter, vonal
  assert.equal(blokkok('---\nszöveg')[0].t, 'vonal');
  // nem az elején: vonal, nem fejléc
  assert.deepEqual(blokkok('# x\n\n---\na: b\n---').map((x) => x.t).includes('fejlec'), false);
  // BOM után is felismeri
  assert.equal(blokkok(String.fromCodePoint(0xfeff) + '---\na: 1\n---\n')[0].t, 'fejlec');
});

// ---------- inline ----------
test('inline: kiemelések, áthúzás, kódszakasz', () => {
  const s = egy('a **vas** b __vas2__ c *dőlt* d _dőlt2_ e ~~át~~ f `kód`').sor;
  assert.deepEqual(s.map((x) => x.t), ['sz', 'eros', 'sz', 'eros', 'sz', 'dolt', 'sz', 'dolt', 'sz', 'athuzott', 'sz', 'kodsz']);
  assert.deepEqual(s[11], { t: 'kodsz', s: 'kód' });
  // egymásba ágyazás
  assert.deepEqual(egy('***ez***').sor, [{ t: 'eros', sor: [{ t: 'dolt', sor: [sz('ez')] }] }]);
  assert.deepEqual(egy('**vas *dőlt* itt**').sor[0].sor.map((x) => x.t), ['sz', 'dolt', 'sz']);
  // kódban nincs elemzés, dupla backtick
  assert.deepEqual(egy('`**nem**`').sor, [{ t: 'kodsz', s: '**nem**' }]);
  assert.deepEqual(egy('`` a`b ``').sor, [{ t: 'kodsz', s: 'a`b' }]);
  // szóközzel nyitott / záratlan / snake_case nem kiemelés
  assert.deepEqual(egy('2 * 3 * 4').sor, [sz('2 * 3 * 4')]);
  assert.deepEqual(egy('snake_case_név').sor, [sz('snake_case_név')]);
  assert.deepEqual(egy('**nyitva').sor, [sz('**nyitva')]);
  assert.deepEqual(egy('`nyitva').sor, [sz('`nyitva')]);
  // escape
  assert.deepEqual(egy('\\*nem dőlt\\*').sor, [sz('*nem dőlt*')]);
});

test('inline: linkek, csupasz URL, wiki, kép', () => {
  assert.deepEqual(egy('[szöveg](https://pelda.hu/a?b=1)').sor, [{ t: 'link', sor: [sz('szöveg')], url: 'https://pelda.hu/a?b=1' }]);
  assert.deepEqual(egy('[**vas**](http://x.hu "cím")').sor[0].sor, [{ t: 'eros', sor: [sz('vas')] }]);
  assert.equal(egy('[a](http://x.hu "cím")').sor[0].url, 'http://x.hu');
  assert.deepEqual(egy('lásd https://pelda.hu/x, és http://b.hu/y_(z).').sor, [
    sz('lásd '), { t: 'link', sor: [sz('https://pelda.hu/x')], url: 'https://pelda.hu/x' },
    sz(', és '), { t: 'link', sor: [sz('http://b.hu/y_(z)')], url: 'http://b.hu/y_(z)' }, sz('.'),
  ]);
  assert.deepEqual(egy('(https://a.hu)').sor.map((x) => x.t), ['sz', 'link', 'sz']);
  assert.deepEqual(egy('[[Másik jegyzet]]').sor, [{ t: 'wiki', s: 'Másik jegyzet', cel: 'Másik jegyzet' }]);
  assert.deepEqual(egy('[[Cél|Név]]').sor, [{ t: 'wiki', s: 'Név', cel: 'Cél' }]);
  assert.deepEqual(egy('![ábra](https://i.hu/k.png)').sor, [{ t: 'kep', alt: 'ábra', url: 'https://i.hu/k.png' }]);
  assert.equal(egy('[![k](http://i/p.png)](http://l.hu)').sor[0].sor[0].t, 'kep');
  // linkben nincs újabb link
  assert.equal(osszes('[a [b](http://b.hu) c](http://a.hu)', 'link').length, 1);
});

// ---------- biztonság ----------
const ROSSZ_URL = [
  'javascript:alert(1)', ' JaVaScRiPt:alert(1)', 'JAVASCRIPT:alert(1)', 'java\tscript:alert(1)', 'java\nscript:alert(1)',
  'jav&#x61;script:alert(1)', 'data:text/html,<script>alert(1)</script>', 'file:///etc/passwd', 'vbscript:msgbox(1)',
  '/relativ/ut', '../fel.png', '//pelda.hu/x', 'ftp://pelda.hu/x', 'ttp://pelda.hu', 'http:/pelda.hu', 'http://',
  'http://a.hu/\u0001x', 'about:blank', 'blob:http://a.hu/x', '\u0000javascript:alert(1)',
];

test('biztonság: csak http(s) URL lehet link és kép, minden más sima szöveg marad', () => {
  // (a belsejükben http://a.hu-t tartalmazó esetek csupasz URL-ként legitim linket adhatnak: azokat nem számoljuk)
  for (const u of ROSSZ_URL.filter((x) => !x.includes('http://a.hu'))) {
    const link = '[kattints](' + u + ')';
    const kep = '![alt](' + u + ')';
    for (const forras of [link, kep, 'előtte ' + link + ' utána', '# ' + link, '- ' + link, '> ' + link, '| a |\n|---|\n| ' + link + ' |']) {
      const fa = mdElemez(forras).blokkok;
      bejar(fa, (c) => {
        if (c.t === 'link' || c.t === 'kep') assert.match(c.url, /^https?:\/\/[^\s]+$/i, JSON.stringify(u) + ' -> ' + JSON.stringify(c));
      });
    }
    // és a szöveg tényleg sima szövegként megmarad
    const sor = egy(link).sor;
    assert.ok(laposSzoveg(sor).includes('kattints'), 'szöveg megmaradt: ' + JSON.stringify(u));
    assert.equal(osszes(link, 'link').length, 0, JSON.stringify(u));
    assert.equal(osszes(kep, 'kep').length, 0, JSON.stringify(u));
  }
  assert.deepEqual(egy('[x](javascript:alert(1))').sor, [sz('[x](javascript:alert(1))')]);
  assert.deepEqual(egy('![x](data:image/png;base64,AAAA)').sor, [sz('![x](data:image/png;base64,AAAA)')]);
});

test('biztonság: biztonsagosUrl és a megengedett URL-ek', () => {
  assert.equal(biztonsagosUrl('http://a.hu'), true);
  assert.equal(biztonsagosUrl('HTTPS://A.HU/x?y=1#z'), true);
  for (const u of ROSSZ_URL) assert.equal(biztonsagosUrl(u), false, JSON.stringify(u));
  assert.equal(biztonsagosUrl(null), false);
  assert.equal(biztonsagosUrl(5), false);
  assert.equal(osszes('[a](HTTP://A.HU/x)', 'link').length, 1);
  assert.equal(osszes('[a](<http://a.hu/b>)', 'link')[0].url, 'http://a.hu/b');
});

test('biztonság: nyers HTML betű szerinti szöveg marad', () => {
  const be = '<script>alert(1)</script>';
  assert.deepEqual(egy(be).sor, [sz(be)]);
  assert.deepEqual(egy('<img src=x onerror=alert(1)>').sor, [sz('<img src=x onerror=alert(1)>')]);
  assert.deepEqual(egy('szia <b>vastag</b> és <i>dőlt</i>').sor, [sz('szia <b>vastag</b> és <i>dőlt</i>')]);
  assert.deepEqual(egy('# <u>cím</u>').sor, [sz('<u>cím</u>')]);
  assert.deepEqual(egy('<a href="javascript:alert(1)">x</a>').sor, [sz('<a href="javascript:alert(1)">x</a>')]);
  assert.deepEqual(egy('<javascript:alert(1)>').sor, [sz('<javascript:alert(1)>')]);
  // a szerkezet-típusokon kívül nem keletkezik semmi más
  const ok = new Set(['sz', 'eros', 'dolt', 'athuzott', 'kodsz', 'link', 'wiki', 'kep', 'tores']);
  bejar(mdElemez('<script>x</script> <b>y</b> **<i>z</i>**').blokkok[0].sor, (c) => assert.ok(ok.has(c.t)));
});

test('robusztusság: nem-szöveg bemenet üres eredmény, kivétel nélkül', () => {
  for (const x of [null, undefined, 5, {}, [], true, () => 1, Symbol('x')]) {
    assert.deepEqual(mdElemez(x), { blokkok: [], csonkolt: false });
  }
  assert.deepEqual(mdElemez(''), { blokkok: [], csonkolt: false });
  assert.deepEqual(mdElemez('   \n\n  '), { blokkok: [], csonkolt: false });
  assert.doesNotThrow(() => mdElemez('x', null));
  assert.doesNotThrow(() => mdElemez('x', { maxBlokk: NaN }));
});

test('sorvégek: CRLF és magányos CR, tabulátor behúzás', () => {
  assert.deepEqual(blokkok('# a\r\n\r\nb\r\nc'), blokkok('# a\n\nb\nc'));
  assert.deepEqual(blokkok('# a\r\rb\rc'), blokkok('# a\n\nb\nc'));
  assert.deepEqual(blokkok('- a\r\n\t- b'), blokkok('- a\n    - b'));
  assert.equal(blokkok('a\rb').length, 1);
});

test('maxBlokk: fölötte levágva és csonkolt', () => {
  const sok = Array.from({ length: 50 }, (_, i) => 'bekezdés ' + i).join('\n\n');
  const r = mdElemez(sok, { maxBlokk: 10 });
  assert.equal(r.blokkok.length, 10);
  assert.equal(r.csonkolt, true);
  const j = mdElemez(sok, { maxBlokk: 50 });
  assert.equal(j.blokkok.length, 50);
  assert.equal(j.csonkolt, false);
  assert.equal(mdElemez(sok).csonkolt, false);
  assert.equal(mdElemez('---\na: 1\n---\nx\n\ny', { maxBlokk: 2 }).blokkok.length, 2);
  assert.equal(mdElemez('x\n\ny', { maxBlokk: 0 }).csonkolt, true);
  // 20 000 rövid bekezdés az alapértelmezett határnál csonkol
  const r2 = mdElemez(Array.from({ length: 20000 }, () => 'x').join('\n\n'));
  assert.equal(r2.blokkok.length, 5000);
  assert.equal(r2.csonkolt, true);
});

test('mélység: mély lista/idézet korlátos, fölötte sima szöveg', () => {
  const melyseg = (b) => {
    let m = 0;
    const be = (x, d) => {
      if (Array.isArray(x)) return x.forEach((y) => be(y, d));
      if (x.t === 'lista') { m = Math.max(m, d + 1); x.elemek.forEach((e) => be(e.gyerekek, d + 1)); }
      if (x.t === 'idezet') { m = Math.max(m, d + 1); be(x.blokkok, d + 1); }
    };
    be(b, 0);
    return m;
  };
  const lista = Array.from({ length: 200 }, (_, i) => '  '.repeat(i) + '- szint' + i).join('\n');
  const rl = mdElemez(lista);
  assert.ok(melyseg(rl.blokkok) <= 8, 'lista ' + melyseg(rl.blokkok));
  assert.ok(melyseg(rl.blokkok) >= 3);
  const idezet = '>'.repeat(200) + ' mély';
  const ri = mdElemez(idezet);
  assert.ok(melyseg(ri.blokkok) <= 8, 'idézet ' + melyseg(ri.blokkok));
  assert.ok(laposSzoveg(ri.blokkok).includes('mély'));
  const vegyes = mdElemez('- > '.repeat(5000) + 'x');
  assert.ok(melyseg(vegyes.blokkok) <= 8);
  assert.ok(melyseg(mdElemez('**a '.repeat(500) + 'b' + ' c**'.repeat(500)).blokkok) === 0);
  // mély inline-egymásba ágyazás sem dob, és nem nő végtelenre
  const be = mdElemez('*a '.repeat(3000) + 'b' + ' c*'.repeat(3000));
  let m = 0;
  const jar = (x, d) => { if (Array.isArray(x)) return x.forEach((y) => jar(y, d)); if (x && x.sor) { m = Math.max(m, d + 1); jar(x.sor, d + 1); } };
  jar(be.blokkok, 0);
  assert.ok(m <= 10, 'inline mélység ' + m);
});

test('terhelés: kóros bemenetek nem akadnak meg és nem dobnak (< 1 mp)', () => {
  const esetek = {
    '1 MB szöveg': 'Egy átlagos mondat *dőlt* **vas** [l](http://a.hu) `k`.\n'.repeat(Math.ceil(1048576 / 56)),
    '1 MB sima': 'a'.repeat(1048576),
    '100000 karakteres sor': 'szó '.repeat(25000),
    '200000 csillag': '*'.repeat(200000),
    '200000 alulvonás': '_'.repeat(200000),
    '200000 nyitó szögletes': '['.repeat(200000),
    '200000 nyitó zárójel': '('.repeat(200000),
    '[a]( ismétlés': '[a]('.repeat(50000),
    '[a]([a]( lezárva': '[a]('.repeat(50000) + ')'.repeat(50000),
    '![ ismétlés': '![a'.repeat(60000),
    '[[ ismétlés': '[['.repeat(100000),
    '*a ismétlés': '*a '.repeat(66000),
    '**a *b ismétlés': '**a *b '.repeat(30000),
    '~~ ismétlés': '~~a '.repeat(50000),
    'váltakozó * és _': '*_'.repeat(100000),
    'backtick-hosszak': Array.from({ length: 600 }, (_, i) => '`'.repeat(i + 1) + 'x').join(' '),
    'backtick váltakozó': '` '.repeat(100000),
    'http ismétlés': 'http://'.repeat(30000),
    'http( ismétlés': 'http://a.hu/('.repeat(15000),
    'zárójel-farok': 'http://a.hu' + ')'.repeat(100000),
    'szóköz-sor': ' '.repeat(200000) + 'x',
    'szóköz # sor': '# a' + ' '.repeat(200000) + 'b',
    'tabulátor-sor': 'a' + '\t'.repeat(100000) + 'b',
    'sok > sor': '>\n'.repeat(100000),
    'sok > egy sorban': '>'.repeat(200000),
    'sok - egy sorban': '- '.repeat(100000),
    'sok lista-elem': '- x\n'.repeat(100000),
    'sok mély lista': Array.from({ length: 2000 }, (_, i) => ' '.repeat(i % 40) + '- x').join('\n'),
    'sok üres sor': '- a' + '\n'.repeat(200000) + '- b',
    'tábla-sorok': '| a | b |\n|---|---|\n' + '| 1 | 2 |\n'.repeat(30000),
    'sok | egy sorban': '|'.repeat(200000) + '\n' + '|-'.repeat(1000),
    'kerítés nélküli kód': '```\n' + 'x\n'.repeat(100000),
    'sok kerítés': '```\n'.repeat(50000),
    'sok vonal': '---\n'.repeat(50000),
    'sok # sor': '#\n'.repeat(100000),
    'backslash': '\\'.repeat(200000),
    'sortörések': 'a  \n'.repeat(80000),
    'vezérlő karakterek': Array.from({ length: 50000 }, (_, i) => String.fromCharCode(i % 32)).join(''),
    'nagy kódpontok': '\u{1F600}'.repeat(100000) + '*' + '\u{10FFFF}'.repeat(50000),
    'lone surrogate': '\uD800*a*\uDC00'.repeat(30000),
  };
  for (const [nev, szoveg] of Object.entries(esetek)) {
    let r;
    const ms = ido(() => { r = mdElemez(szoveg); });
    assert.ok(r && Array.isArray(r.blokkok), nev);
    assert.ok(ms < 1000, nev + ': ' + ms.toFixed(0) + ' ms');
  }
});

test('terhelés: a futásidő nagyjából lineáris (négyzetes mintázat kizárva)', () => {
  const mintak = ['[', '*a ', '[a](', '`', '![', '_x', '- ', '>', 'http://', '~~a '];
  for (const m of mintak) {
    const kicsi = m.repeat(Math.ceil(25000 / m.length));
    const nagy = m.repeat(Math.ceil(200000 / m.length));
    mdElemez(kicsi); // bemelegítés
    const a = Math.max(ido(() => mdElemez(kicsi)), 1);
    const b = ido(() => mdElemez(nagy));
    assert.ok(b < 1000, JSON.stringify(m) + ' 200k: ' + b.toFixed(0) + ' ms');
    assert.ok(b / a < 40, JSON.stringify(m) + ': 8x bemenetre ' + (b / a).toFixed(1) + 'x idő');
  }
});
