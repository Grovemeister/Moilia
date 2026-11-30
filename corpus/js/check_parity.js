// node corpus/js/check_parity.js <site_data dir>
// Runs every recorded Python answer (parity.json) through the JS engine and reports differences.
const fs = require('fs'), path = require('path');
const dir = process.argv[2] || 'site_data';
const M = require(path.join(dir, 'moilia-core.js'));
const rd = f => JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8'));
const m = M.create({ index: rd('index.json'), samples: rd('samples.json'), glossary: rd('glossary.json') });
const P = rd('parity.json');
let bad = 0; const show = (kind, what, exp, got) => { bad++; if (bad <= 12) console.log(`MISMATCH ${kind} ${JSON.stringify(what)}\n  python: ${JSON.stringify(exp)}\n  js:     ${JSON.stringify(got)}`); };

for (const c of P.searches) {
  const r = m.search(c.params);
  const got = { total: r.total, pages: r.pages, via: r.via_glossary, results: r.results.map(x => ({ id: x.id, hit_count: x.hit_count, best: x.best_match, hits: x.hits.map(h => [h.position, h.match]) })) };
  if (JSON.stringify(got) !== JSON.stringify(c.expect)) show('search', c.params, c.expect, got);
}
const g = e => [e.id === undefined ? null : e.id, e.match, e.origin];
for (const c of P.glossary) {
  const r = m.glossarySearch(c.q, c.lang, 6);
  if (r.total !== c.total || JSON.stringify(r.entries.map(g)) !== JSON.stringify(c.entries)) show('glossary', [c.q, c.lang], c, { total: r.total, entries: r.entries.map(g) });
}
for (const c of P.lookups) {
  const r = m.lookup(c.word);
  const got = r.units.map(u => ({ text: u.text, match: u.match, entries: u.entries.map(g) }));
  if (JSON.stringify(got) !== JSON.stringify(c.units)) show('lookup', c.word, c.units, got);
}
const n = P.searches.length + P.glossary.length + P.lookups.length;
console.log(bad ? `${bad} of ${n} cases differ` : `all ${n} cases identical (${P.searches.length} searches, ${P.glossary.length} glossary searches, ${P.lookups.length} lookups)`);
process.exit(bad ? 1 : 0);
