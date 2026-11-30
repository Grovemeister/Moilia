// Smoke test of the real page in jsdom (no browser needed).   npm i jsdom   then:   node corpus/js/smoke_page.js <site_data dir> [index.html]
const fs = require('fs'), path = require('path');
const { JSDOM } = require('jsdom');
const DATA = path.resolve(process.argv[2] || 'site_data');
const PAGE = path.resolve(process.argv[3] || path.join(__dirname, '..', 'site', 'index.html'));
const lf = path.join(DATA, 'vendor/leaflet/leaflet.js');   // the real Leaflet, so the map code is exercised (the page itself loads it on demand)
let html = fs.readFileSync(PAGE, 'utf8').replace('<script src="site_data/moilia-core.js"></script>',
  () => '<script>' + fs.readFileSync(path.join(DATA, 'moilia-core.js'), 'utf8') + '</script>' + (fs.existsSync(lf) ? '<script>' + fs.readFileSync(lf, 'utf8') + '</script>' : ''));
const errors = [];
const dom = new JSDOM(html, { runScripts: 'dangerously', pretendToBeVisual: true, url: 'http://localhost/',
  beforeParse(w) {
    w.fetch = async u => { const m = /^site_data\/(.+)$/.exec(u), f = m && path.join(DATA, m[1]);
      if (!f || !fs.existsSync(f)) return { ok: false, status: 404, json: async () => { throw 0 }, text: async () => { throw 0 } };
      const t = fs.readFileSync(f, 'utf8'); return { ok: true, status: 200, json: async () => JSON.parse(t), text: async () => t }; };
    w.addEventListener('error', e => errors.push(e.message));
  } });
const w = dom.window, $ = id => w.document.getElementById(id), sleep = ms => new Promise(r => setTimeout(r, ms));
const until = async (fn, what) => { for (let i = 0; i < 100; i++) { if (fn()) return; await sleep(30); } throw new Error('timed out waiting for ' + what); };
let fails = 0; const ok = (c, msg) => { if (!c) fails++; console.log((c ? 'ok   ' : 'FAIL ') + msg); };
const ev = s => w.eval(s);
const search = async (q, setup) => { $('q').value = q; if (setup) setup(); const id = ev('runId'); ev('run()'); await until(() => ev('runId') > id && !$('results').innerHTML.includes('undefined'), 'run'); await sleep(150); };

(async () => {
  await until(() => ev('samples.length') > 0, 'boot');
  const NS = ev('samples.length'), NCONTE = ev("samples.filter(s=>(s.tags.Type||[]).includes('Conte')).length"), NMO = ev("samples.filter(s=>(s.tags['Stéte']||[]).includes('Missouri')).length");
  ok(ev('!!engine'), 'booted in site_data mode (engine on)');
  ok($('homeCount').textContent === ev('samples.length') + ' samples', 'home count: ' + $('homeCount').textContent);
  ok($('chips').textContent.includes('Missouri') && $('chips').textContent.includes('Indiana'), 'state chips built from the data');
  ok($('optsHome').textContent.includes('Search in') && $('optsHome').textContent.includes('Show titles & tags in'), 'language options under the home search bar');
  ok(w.document.querySelector('.blurb').textContent.trim().length > 10, 'landing blurb present: "' + w.document.querySelector('.blurb').textContent.trim() + '"');
  ok(ev('GL.length') > 500, 'inline glossary loaded: ' + ev('GL.length') + ' entries');

  await search('petsit');
  ok(/matching “petsit”/.test($('count').textContent), 'French search: ' + $('count').textContent);
  ok($('results').querySelectorAll('article.row').length > 0 && $('results').querySelector('mark'), 'results rendered with highlighted matches');
  await search("cheval");
  ok(/ch'val/.test($('results').innerHTML) && /similar spelling|dropped vowel/.test($('results').textContent), "'cheval' finds ch'val and says how it matched");
  const row1 = $('results').querySelector('.snip'); ok(!!row1 && !!row1.querySelector('mark'), 'snippet has a highlighted word');
  await search('sompson');
  ok(/Som'pson/.test($('results').innerHTML), "'sompson' finds Som'pson");
  await search('xyzzy');
  ok(/No samples match/.test($('results').textContent), 'no-match message');

  // English search + English titles
  w.eval("setOpt('lang','en')"); ok(ev("S.lang")==='en' && /English|word/.test($('q').placeholder) && $('q').placeholder !== 'un mot', 'switched search to English');
  await search('king');
  ok(/matching “king”/.test($('count').textContent) && /<mark>king<\/mark>/i.test($('results').innerHTML), 'English search marks the English word: ' + $('count').textContent);
  ok(/class="cx"/.test($('results').innerHTML), 'French line shown beside the English hit');
  const t0 = $('results').querySelector('a.title').textContent;
  w.eval("setOpt('tl','en')"); await sleep(300);
  ok(ev("S.tl")==='en', 'titles option switched (no English titles yet, so fr fallback shows: "' + t0.slice(0,28) + '")');
  ev("samples[0].title_en='Seven-headed Beast (test)'"); ev("setOpt('tl','fr');setOpt('tl','en')"); await sleep(250);
  ok(ev("samples[0].title")==='Seven-headed Beast (test)', 'title getter follows the option once a title_en exists');

  // open the reader from a search hit
  const link = [...$('results').querySelectorAll('.snip a')].find(a => /read/.test(a.textContent)); ok(!!link, 'result has a "read →" link');
  link.dispatchEvent(new w.MouseEvent('click', { bubbles: true })); await until(() => w.document.body.classList.contains('open'), 'panel open');
  ok($('panel').querySelector('h2').textContent.length > 0 && $('plines').classList.contains('pshow'), 'reader opened; English shown by default in English mode');
  ok($('plines').querySelector('mark'), 'reader highlights the match');
  ev('closePanel()');

  // back to French, glossary, filters
  w.eval("setOpt('lang','fr');setOpt('tl','fr')");
  await search('p\'tsit');
  ok(/mark/.test($('results').innerHTML), "p'tsit searched");
  await search('');
  ok(/\d+ samples?$/.test($('count').textContent) && $('results').querySelectorAll('article.row').length === 20, 'browse-all shows first 20: ' + $('count').textContent);
  ok(/Show \d+ more/.test($('results').textContent), '"Show more" button present');
  ev("S.shown+=20;run()"); await sleep(300);
  ok($('results').querySelectorAll('article.row').length === ev('samples.length'), 'show more reveals the rest (' + $('results').querySelectorAll('article.row').length + ')');
  ev("setFilter('Type','Conte')"); await sleep(300);
  ok(new RegExp('^' + NCONTE + ' samples').test($('count').textContent), 'filter Type=Conte: ' + $('count').textContent);
  ev("clearFilters()"); await sleep(200);

  // Browse: tick tags, read descriptions, submit
  ev("go('browse')"); await until(() => w.document.body.classList.contains('v-browse'), 'browse view');
  const bt = $('browseView').textContent;
  ok(/Browse\s*Select a tag to view its information/.test(bt) && !/to see what is in the collection/.test(bt), 'Browse heading carries the short gray hint, no long paragraph');
  ok(/Stéte/.test(bt) && new RegExp('Missouri \\(' + NMO + '\\)').test(bt) && /Ville/.test(bt) && /Type/.test(bt), 'Browse lists tag groups with counts');
  const pill = (c, v) => [...$('browseView').querySelectorAll('#bpick a.tg')].find(a => a.dataset.c === c && a.dataset.v === v);
  const fire = (el, type) => el.dispatchEvent(new w.MouseEvent(type, { bubbles: true }));
  ok($('binfo').innerHTML === '', 'info panel starts empty');
  await sleep(200);
  const nPl = ev("((engine.facets&&engine.facets.places)||[]).filter(p=>p.lat!=null&&p.lng!=null).length");
  ok(nPl > 0 && ev('bmk.size') === nPl && ev('!!bmap'), 'map: one dot per place that has coordinates (' + ev('bmk.size') + ' of ' + nPl + ')');
  ok(ev('bmk.size') === ev("((engine.facets&&engine.facets.places)||[]).filter(p=>p.lat!=null).length"), 'map: only places that have coordinates get a dot');
  ev("bmk.get('Cahokia').fire('mouseover')"); ok(/Cahokia/.test($('binfo').textContent) && /Founded in 1689/.test($('binfo').textContent), 'map: hovering a dot shows that place\'s description');
  ev("bmk.get('Cahokia').fire('mouseout')"); ok($('binfo').innerHTML === '', 'map: leaving the dot clears it');
  ev("bmk.get('Cahokia').fire('click')");
  ok(ev("bsel['Ville'].includes('Cahokia')") && pill('Ville', 'Cahokia').classList.contains('on') && ev("bmk.get('Cahokia').options.fillColor") === '#b2c46a', 'map: clicking a dot ticks the place (tag pill and dot both show it)');
  ev("bmk.get('Cahokia').fire('click')"); ok(!pill('Ville', 'Cahokia').classList.contains('on') && ev("bmk.get('Cahokia').options.fillColor") === '#559fcf', 'map: clicking again unticks it');

  ev('browseClear()');                                  // the map clicks above pinned Cahokia; start the tag checks clean
  fire(pill('Type', 'Conte'), 'mouseover');
  ok(/Conte/.test($('binfo').textContent) && new RegExp(NCONTE + ' samples').test($('binfo').textContent), 'hover shows name and count'); fire(pill('Type', 'Conte'), 'mouseout'); fire(pill('Ville', 'Cahokia'), 'mouseover'); ok(/Founded in 1689/.test($('binfo').textContent), 'hover shows the description from tags.json'); fire(pill('Ville', 'Cahokia'), 'mouseout');
  ok($('binfo').innerHTML === '', 'moving away clears it when nothing is pinned');
  fire(pill('Type', 'Conte'), 'click'); fire(pill('Type', 'Chanson'), 'click'); fire(pill('Stéte', 'Missouri'), 'click');
  ok(pill('Type', 'Conte').classList.contains('on') && pill('Type', 'Chanson').classList.contains('on'), 'clicked tags show as selected');
  fire(pill('Year', '1937'), 'mouseover'); ok(/1937/.test($('binfo').textContent) && !/<p>/.test($('binfo').innerHTML), 'a tag without a description shows just name and count');
  fire(pill('Year', '1937'), 'mouseout'); ok(/Missouri/.test($('binfo').textContent), 'after leaving a pill the clicked tag stays pinned');
  // narrowing: ticking Conte greys out tags nobody with Conte has, and updates the other counts (same rule as the results filters)
  ev('browseClear()'); fire(pill('Type', 'Conte'), 'click');
  const none = ev("(()=>{const have=new Set(samples.filter(s=>(s.tags.Type||[]).includes('Conte')).flatMap(s=>s.tags.Ville||[]));return [...new Set(samples.flatMap(s=>s.tags.Ville||[]))].filter(v=>!have.has(v))})()");
  const some = ev("(()=>{const have=samples.filter(s=>(s.tags.Type||[]).includes('Conte')).flatMap(s=>s.tags.Ville||[]);return have[0]})()");
  ok(none.length > 0 && none.every(v => pill('Ville', v).classList.contains('off')), 'narrowing: places with no Conte are greyed out (' + none.length + ': ' + none.slice(0, 3).join(', ') + ')');
  ok(!pill('Ville', some).classList.contains('off') && new RegExp('\\((\\d+)\\)$').test(pill('Ville', some).textContent), 'narrowing: places that do have Conte stay available');
  const nOf = (c, v) => +/\((\d+)\)$/.exec(pill(c, v).textContent)[1];
  ok(nOf('Ville', some) === ev(`samples.filter(s=>(s.tags.Type||[]).includes('Conte')&&(s.tags.Ville||[]).includes(${JSON.stringify(some)})).length`), 'narrowing: the count beside a tag is "samples with this tag and your other ticks"');
  ok(nOf('Type', 'Chanson') === ev("samples.filter(s=>(s.tags.Type||[]).includes('Chanson')).length"), 'narrowing: tags in the SAME category keep their full counts, so you can still add Chanson (OR)');
  const before = $('bgo').textContent; fire(pill('Ville', none[0]), 'click'); ok(!ev(`(bsel.Ville||[]).includes(${JSON.stringify(none[0])})`) && $('bgo').textContent === before, 'narrowing: a greyed-out tag cannot be ticked');
  if (ev('bmk.size')) { const gone = [...ev("[...bmk.keys()]")].filter(n => none.includes(n)); if (gone.length) ok(ev(`bmk.get(${JSON.stringify(gone[0])}).options.fillColor`) === '#e3e3e3', 'narrowing: map dots with no match are greyed out too'); }
  fire(pill('Ville', some), 'mouseover'); ok(/with your other choices|sample/.test($('binfo').textContent), 'narrowing: the info panel notes how many match your other choices when it differs');
  ev('browseClear()'); ok(!w.document.querySelector('#bpick a.tg.off'), 'Clear brings every tag back');
  fire(pill('Type', 'Conte'), 'click'); fire(pill('Type', 'Chanson'), 'click'); fire(pill('Stéte', 'Missouri'), 'click');   // back to the selection the next checks use
  const want = ev("samples.filter(s=>((s.tags.Type||[]).includes('Conte')||(s.tags.Type||[]).includes('Chanson'))&&(s.tags['Stéte']||[]).includes('Missouri')).length");
  ok($('bgo').textContent === `Show ${want} samples`, 'button counts the match live: ' + $('bgo').textContent);
  $('bgo').click(); await sleep(500);
  ok(!w.document.body.classList.contains('v-browse') && new RegExp('^' + want + ' samples').test($('count').textContent), 'submit shows exactly those samples (OR inside Type, AND with State): ' + $('count').textContent);
  const typeSel = w.document.querySelector('#filters select[data-cat="Type"]');
  ok(typeSel.value === '__multi' && /2 chosen/.test(typeSel.textContent), 'results dropdown says "2 chosen" for the two Types');
  ev("go('browse')"); await until(() => w.document.body.classList.contains('v-browse'), 'browse again');
  ok(pill('Type', 'Conte').classList.contains('on') && $('bgo').textContent === `Show ${want} samples`, 'Browse reopens with the active filters ticked');
  fire($('bclr'), 'click'); ok(!pill('Type', 'Conte').classList.contains('on') && /^Show all/.test($('bgo').textContent), 'Clear unticks everything');
  fire(pill('Type', 'Conte'), 'click'); $('bgo').click(); await sleep(400);
  ok(new RegExp('^' + NCONTE + ' samples').test($('count').textContent), 'one tag works too: ' + $('count').textContent);
  ev("clearFilters()"); await sleep(200);
  ev("go('about')"); await until(() => w.document.body.classList.contains('v-about'), 'about view');
  ok(/About Moilia/.test($('aboutView').textContent) && /Dorrance/.test($('aboutView').textContent) && /paw-paw/.test($('aboutView').textContent) && !/compliled/.test($('aboutView').textContent), 'About page shows the new text');
  ok($('aboutView').querySelector('details') && !$('aboutView').querySelector('details').open && $('aboutView').querySelectorAll('details li').length === 9, 'sources are folded away, 9 listed');
  $('aboutView').querySelector('a[href="#browse"]').dispatchEvent(new w.MouseEvent('click', { bubbles: true })); await until(() => w.document.body.classList.contains('v-browse'), 'about > browse link'); ok(true, 'the Browse link inside About works'); ev("go('about')"); await until(() => w.document.body.classList.contains('v-about'), 'about again');
  ok($('aboutView').textContent.length < 3200, 'About is short (' + $('aboutView').textContent.length + ' characters, sources folded away)');
  ok(w.location.hash === '#about', 'About has its own address (#about)');

  // bilingual tag + category names: keys stay put, the display follows "Show titles & tags in"
  ev("setOpt('lang','fr');setOpt('tl','fr')"); ev("go('browse')"); await until(() => w.document.body.classList.contains('v-browse'), 'browse for names'); ev('browseClear()');
  const heads = () => [...$('browseView').querySelectorAll('#bpick h2.sh')].map(h => h.textContent);
  ok(heads().includes('Année') && heads().includes('Locuteur') && heads().includes('Ville'), 'French mode: category names are French (' + heads().join(', ') + ')');
  ok(/^La Vieille Mine \(\d+\)/.test(pill('Ville', 'La Vieille Mine').textContent) && /^Conte \(\d+\)/.test(pill('Type', 'Conte').textContent), 'French mode: tags show their French-first keys');
  ev("setOpt('tl','en')");
  ok(heads().includes('Year') && heads().includes('Speaker') && heads().includes('Place') && heads().includes('State'), 'English mode: category names switch on the spot, without redrawing Browse (' + heads().join(', ') + ')');
  ok(/^Old Mines \(\d+\)/.test(pill('Ville', 'La Vieille Mine').textContent) && /^Folktale \(\d+\)/.test(pill('Type', 'Conte').textContent) && /^Waterloo/.test(pill('Ville', 'La Belle Fountaine').textContent), 'English mode: tag names switch (La Vieille Mine > Old Mines, Conte > Folktale, La Belle Fountaine > Waterloo)');
  ok(pill('Ville', 'La Vieille Mine').dataset.v === 'La Vieille Mine', 'the real tag (key) underneath is unchanged');
  fire(pill('Ville', 'La Vieille Mine'), 'mouseover'); ok(/Old Mines/.test($('binfo').querySelector('h3').textContent), 'info panel uses the English name'); fire(pill('Ville', 'La Vieille Mine'), 'mouseout');
  fire(pill('Ville', 'La Vieille Mine'), 'click'); $('bgo').click(); await sleep(400);
  const nVM = ev("samples.filter(s=>(s.tags.Ville||[]).includes('La Vieille Mine')).length");
  ok(new RegExp('^' + nVM + ' samples').test($('count').textContent), 'ticking "Old Mines" filters by the real tag: ' + $('count').textContent);
  ok(/All Place/.test($('filters').textContent) && /Old Mines \(\d+\)/.test($('filters').textContent), 'results filter dropdowns use the English names ("All Place", "Old Mines")');
  ok(/Old Mines/.test($('results').textContent), 'result pills use the English name');
  ev("setOpt('tl','fr')"); ok(/La Vieille Mine \(\d+\)/.test($('filters').textContent) && /Ville · tous/.test($('filters').textContent), 'switching back: dropdowns return to French without losing the filter (' + $('count').textContent + ')');
  const vm = ev("samples.findIndex(s=>(s.tags.Ville||[]).includes('La Vieille Mine'))");
  ev(`openPanel(${vm})`); await until(() => w.document.body.classList.contains('open') && $('ptags'), 'panel');
  ok(/La Vieille Mine/.test($('ptags').textContent), 'reader panel tags in French'); ev("setOpt('tl','en')"); ok(/Old Mines/.test($('ptags').textContent), 'reader panel tags switch while it is open'); ev('closePanel()');
  ev("engine.notes.tags.Type.Conte.text_fr='Un conte.';engine.notes.tags.Type.Conte.text='A folktale.'");
  ok(ev("tnote('Type','Conte')") === 'A folktale.' && (ev("setOpt('tl','fr')"), ev("tnote('Type','Conte')")) === 'Un conte.', 'descriptions follow the language too (text_fr in French, text in English)');
  ev("clearFilters(true);setOpt('tl','fr')");

  // old in-memory mode (OCR tool preview / dev "Load JSON")
  ev("load([{title:'Preview test',tags:{Speaker:['X']},lines:[{fr:\"I' dzit p'tsit\",en:'He said little'}]}])");
  ok(ev('!engine') && ev('samples.length') === 1, 'old in-memory mode still loads (preview path)');
  await search('tsit'); ok(/Preview test/.test($('results').textContent), 'old-mode search works');

  ok(errors.length === 0, 'no uncaught page errors' + (errors.length ? ': ' + errors.join(' | ') : ''));
  console.log(fails ? `\n${fails} FAILED` : '\nall page checks passed'); process.exit(fails ? 1 : 0);
})().catch(e => { console.log('CRASH', e.message, errors); process.exit(2); });
