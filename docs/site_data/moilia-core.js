/*
 * Moilia search engine for the static site.  No dependencies, no DOM: runs in the browser and in Node.
 * It is a port of corpus/normalize.py + corpus/search.py + corpus/glossary.py and is checked against them
 * (corpus/parity.py, corpus/js/check_parity.js).  Change a rule in one place and the parity test fails until
 * the other is changed too.
 *
 *   const m = await Moilia.load('site_data/');           // index.json + samples.json + glossary.json
 *   const r = m.search({q: "petsit", lang: "fr"});        // ids and match types only
 *   const file = await m.sample(r.results[0].id);         // s/<id>.json: that one transcript
 *   Moilia.hydrate(r.results[0], file);                   // adds the line text to its hits
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.Moilia = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  /* ------------------------------------------------------------------ normalize.py */
  const normApos = s => String(s).replace(/[’‘ʼ`]/g, "'");
  const fold = s => normApos(s).normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()
    .replace(/œ/g, 'oe').replace(/æ/g, 'ae');
  const exact = s => normApos(s).normalize('NFC').toLowerCase().replace(/\s+/g, ' ').trim();
  const letters = s => (String(s).match(/\p{L}/gu) || []).length;
  const SHORT_ACCENT_MIN = 5;
  const tokens = t => normApos(String(t).normalize('NFC')).toLowerCase().match(/\p{L}+(?:'\p{L}+)*/gu) || [];
  const CLITIC = /^(?:qu|jusqu|lorsqu|puisqu|[jcldnsmti])'/;
  const VOWELS = new Set('aeiouy');
  const DIGRAPHS = [['dz', 'd'], ['dj', 'j'], ['ts', 't'], ['oiy', 'oy']];
  const WORD_EQUIV = { eune: 'une', ein: 'un', pis: 'puis' };

  function wordForms(tok) {
    const forms = [tok]; let t = tok;
    for (let i = 0; i < 2; i++) {
      const m = CLITIC.exec(t);
      if (m && t.length > m[0].length) { t = t.slice(m[0].length); forms.push(t); } else break;
    }
    return forms;
  }
  function ruleKey(tok) {
    let t = normApos(tok).toLowerCase().normalize('NFC');
    t = t.replace(/ou[èéê]/g, 'oi');
    t = fold(t).replace(/'/g, '');
    for (const [a, b] of DIGRAPHS) t = t.split(a).join(b);
    if (Object.prototype.hasOwnProperty.call(WORD_EQUIV, t)) t = WORD_EQUIV[t];
    if (t.length >= 5 && (t.endsWith('s') || t.endsWith('x'))) t = t.slice(0, -1);
    return t;
  }
  function elisionKey(tok) { const r = ruleKey(tok); return r.length >= 4 ? r.replace(/e/g, '') : r; }
  function consonantKey(tok) {
    const s = [...ruleKey(tok)].filter(c => !VOWELS.has(c)).join('');
    return s.length >= 3 ? s : null;
  }
  function phraseKeys(text) { const ts = tokens(text); return [ts.map(ruleKey).join(' '), ts.map(elisionKey).join(' ')]; }
  function enStem(w) {
    w = fold(w);
    for (const [suf, rep] of [['ies', 'y'], ['ing', ''], ['ed', ''], ['es', ''], ['s', '']]) {
      if (w.endsWith(suf) && w.length - suf.length >= 3) { w = w.slice(0, -suf.length) + rep; break; }
    }
    return (w.length > 3 && w.endsWith('e')) ? w.slice(0, -1) : w;
  }
  const enTokens = t => (String(t).match(/\p{L}+/gu) || []).filter(x => [...x].length >= 2);

  /* Which words of a displayed text matched a query? -> [[start,end], ...] (display only, not part of the Python parity).
     lang 'fr': words whose exact / spelling / dropped-vowel key equals a query word's key (maxTier = highest tier to
     include; default 'elision'; pass 'consonants' for lines that matched only that way).
     lang 'en': words equal to, or with the same stem as, a query word. */
  const TIER_ORDER = ['exact', 'spelling', 'elision', 'contains', 'consonants'];
  function wordRanges(text, term, lang, maxTier) {
    text = String(text).normalize('NFC'); const out = [];
    if (lang === 'en') {
      const qs = enTokens(term); if (!qs.length) return out;
      const qf = new Set(qs.map(fold)), qk = new Set(qs.map(enStem)), re = /\p{L}+/gu; let m;
      while ((m = re.exec(text))) if (qf.has(fold(m[0])) || qk.has(enStem(m[0]))) out.push([m.index, m.index + m[0].length]);
      return out;
    }
    const qt = tokens(term); if (!qt.length) return out;
    const lim = maxTier === undefined ? 2 : (typeof maxTier === 'string' ? TIER_ORDER.indexOf(maxTier) : maxTier);
    const fns = [[fold, 0], [ruleKey, 1], [elisionKey, 2], [consonantKey, 4]].filter(x => x[1] <= lim).map(x => x[0]);
    const qforms = qt.flatMap(wordForms);
    const qkeys = fns.map(fn => new Set(qforms.map(fn).filter(k => k)));
    const re = /\p{L}+(?:['’‘ʼ`]\p{L}+)*/gu; let m;
    while ((m = re.exec(text))) {
      const tok = normApos(m[0]).toLowerCase();
      for (const f of wordForms(tok)) {
        if (fns.some((fn, i) => { const k = fn(f); return k && qkeys[i].has(k); })) { out.push([m.index + tok.length - f.length, m.index + m[0].length]); break; }
      }
    }
    return out;
  }

  /* ------------------------------------------------------------------ constants (search.py / glossary.py) */
  const FR_TIERS = ['exact', 'spelling', 'elision', 'contains', 'consonants'];
  const EN_TIERS = ['exact', 'words', 'glossary', 'contains'];
  const TIER_NOTE = { exact: 'exact word (accents ignored)', spelling: 'similar spelling', elision: 'dropped vowel',
    contains: 'part of a longer word', consonants: 'similar consonants', words: 'English word match', glossary: 'via glossary' };
  const ORDER = { official: 0, published: 1, corpus: 2 };
  const CL = { "j'": ['je', 'I'], "c'": ['ce', 'it, this'], "l'": ['le / la', 'the'], "d'": ['de', 'of, from'],
    "n'": ['ne', 'not'], "s'": ['se', 'oneself'], "m'": ['me', 'me'], "t'": ['te', 'you'], "qu'": ['que', 'that, which'],
    "i'": ['il', 'he, it'], "jusqu'": ['jusque', 'until'], "lorsqu'": ['lorsque', 'when'], "puisqu'": ['puisque', 'since'] };

  const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
  const num = (v, d, lo, hi) => { v = String(v === undefined || v === null ? d : v); return /^\d+$/.test(v) ? Math.max(lo, Math.min(+v, hi)) : d; };
  const list = v => (v === undefined || v === null) ? [] : Array.isArray(v) ? v : [v];

  function groupOf(starts, pos) {   // bisect_right(starts, pos) - 1, never below 0
    let lo = 0, hi = starts.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (pos < starts[mid]) hi = mid; else lo = mid + 1; }
    return Math.max(lo - 1, 0);
  }

  function create(data) {
    const index = data.index, samples = data.samples, glossary = data.glossary || [];
    const L = index.lines;
    const byId = new Map(samples.map(s => [s.id, s]));
    const vocab = { frK0: Object.keys(index.fr.k0), enK0: Object.keys(index.en.k0) };
    const meta = index.meta.map(m => ({ id: m.id, fold: m.fold, k0: new Set(m.k0), k1: new Set(m.k1), k2: new Set(m.k2),
      k3: new Set(m.k3), e0: new Set(m.e0), ek: new Set(m.ek) }));

    /* ---------- filters (search.filtered_samples) */
    function allowed(params) {
      const byCat = {};
      for (const t of list(params.tag)) {
        const i = String(t).indexOf(':'); if (i < 0) continue;
        const v = String(t).slice(i + 1).trim(); if (!v) continue;
        (byCat[String(t).slice(0, i).trim()] = byCat[String(t).slice(0, i).trim()] || []).push(v);
      }
      const places = list(params.place).filter(v => /^\d+$/.test(String(v))).map(Number);
      const states = list(params.state), speakers = list(params.speaker).filter(v => /^\d+$/.test(String(v))).map(Number);
      const hasPlace = list(params.place).length > 0, hasSpeaker = list(params.speaker).length > 0;
      const ok = new Set();
      for (const s of samples) {
        let pass = true;
        for (const [c, vals] of Object.entries(byCat)) { const have = s.tags[c] || []; if (!vals.some(v => have.includes(v))) { pass = false; break; } }
        if (pass && hasPlace && !(s.place && places.includes(s.place.id))) pass = false;
        if (pass && states.length && !(s.place && states.includes(s.place.state))) pass = false;
        if (pass && hasSpeaker && !s.speakers.some(p => speakers.includes(p.id))) pass = false;
        if (pass) ok.add(s.id);
      }
      return ok;
    }

    /* ---------- postings helpers */
    const unionOf = (map, keys) => { const s = new Set(); for (const k of keys) for (const x of (map[k] || [])) s.add(x); return s; };
    function intersect(sets) {
      if (!sets.length) return [];
      sets.sort((a, b) => a.size - b.size);
      let cur = sets[0];
      for (let i = 1; i < sets.length; i++) { const nxt = new Set(); for (const x of cur) if (sets[i].has(x)) nxt.add(x); cur = nxt; }
      return [...cur];
    }
    function keyTier(map, forms, fn) {          // null = tier does not apply to this query
      if (!forms.length) return null;
      const per = [];
      for (const fs of forms) {
        const keys = new Set(); for (const f of fs) { const k = fn(f); if (k !== null && k !== '') keys.add(k); }
        if (!keys.size) return null;
        per.push(unionOf(map, keys));
      }
      return intersect(per);
    }
    function containsTier(map, vocabKeys, folds) {
      if (!folds.length) return null;
      return intersect(folds.map(f => unionOf(map, vocabKeys.filter(k => k.includes(f)))));
    }
    function andKeys(map, keys) { return keys.length ? intersect(keys.map(k => unionOf(map, [k]))) : null; }

    /* ---------- glossary */
    const G = glossary.map(e => Object.assign({}, e, { _forms: e.forms.map(f => ({ text: f[0], kind: f[1], exact: f[2], fold: f[3], k1: f[4], k2: f[5] })) }));
    const gKey = e => [ORDER[e.origin], e.source ? e.source.rank : 99, e.hn, e.id];
    const gCmp = (a, b) => { const x = gKey(a), y = gKey(b); for (let i = 0; i < 4; i++) { const c = cmp(x[i], y[i]); if (c) return c; } return 0; };
    const gExact = new Map(), gFold = new Map();
    const push = (m, k, e) => { if (!m.has(k)) m.set(k, []); m.get(k).push(e); };
    for (const e of G) for (const f of e._forms) { push(gExact, f.exact, e); push(gFold, f.fold, e); }
    const gOut = (e, match) => ({ id: e.id, headword: e.headword, pos: e.pos, standard: e.standard,
      definition_en: e.definition_en, definition_fr: e.definition_fr, example_fr: e.example_fr, example_en: e.example_en,
      variants: e.variants, origin: e.origin, proofread: e.proofread, locator: e.locator,
      source: e.source ? { name: e.source.name, author: e.source.author, year: e.source.year } : null, match: match });
    function pick(entries) {
      const u = [...new Map(entries.map(e => [e.id, e])).values()].sort(gCmp);
      return u.some(e => e.origin !== 'corpus') ? u.filter(e => e.origin !== 'corpus') : u;
    }
    function matchOne(w) {
      const ex = exact(w); let ents = gExact.get(ex) || [];
      if (ents.length) return ['exact', ents];
      if (letters(w) >= SHORT_ACCENT_MIN) {
        const fw = fold(w).trim(); ents = gFold.get(fw) || [];
        if (ents.length) return ['accents ignored', ents];
        if (/[sxSX]$/.test(w)) {
          ents = gExact.get(ex.slice(0, -1)) || []; if (ents.length) return ['plural ignored', ents];
          ents = gFold.get(fw.slice(0, -1)) || []; if (ents.length) return ['accents and plural ignored', ents];
        }
      }
      return [null, []];
    }
    function lookup(word) {
      word = normApos(String(word).trim());
      const unit = text => {
        const [label, ents0] = matchOne(text); const ents = pick(ents0);
        if (ents.length) return { text, match: label, entries: ents.map(e => gOut(e, label)) };
        const key = exact(text);
        if (Object.prototype.hasOwnProperty.call(CL, key)) {
          return { text, match: 'built-in', entries: [{ headword: text, pos: 'elision', standard: CL[key][0],
            definition_en: CL[key][1], origin: 'builtin', source: { name: 'standard French elision (built in)' } }] };
        }
        return { text, match: null, entries: [] };
      };
      const whole = unit(word);
      if (whole.entries.length || !word.includes("'")) return { word, units: [whole] };
      return { word, units: (word.match(/[^']+'?/g) || []).map(unit) };
    }
    function glossarySearch(q, lang, limit) {
      lang = lang === 'en' ? 'en' : 'fr'; q = String(q || '').trim(); limit = limit === undefined ? 6 : limit;
      if ([...fold(q)].length < 2) return { total: 0, entries: [] };
      const base = G.filter(e => e.origin !== 'corpus'), scored = new Map();
      const add = (e, score, label) => { const c = scored.get(e.id); if (!c || score < c[0]) scored.set(e.id, [score, label]); };
      const stems = enTokens(q).map(enStem);
      if (stems.length) for (const e of base) if (stems.every(s => e.defk.includes(' ' + s + ' '))) add(e, lang === 'en' ? 0 : 5, 'in definition');
      if (lang === 'fr') {
        const [k1, k2] = phraseKeys(q), fq = fold(q).trim(), ex = exact(q);
        for (const e of base) for (const f of e._forms) {
          if (f.exact === ex) add(e, 0, 'exact');
          if (f.fold === fq) add(e, 1, 'accents ignored');
          if (f.k1 === k1) add(e, 2, 'spelling');
          if (f.k2 === k2) add(e, 3, 'elision');
          if (f.fold.startsWith(fq)) add(e, 4, 'starts with');
        }
      }
      const ordered = base.filter(e => scored.has(e.id)).sort((a, b) => scored.get(a.id)[0] - scored.get(b.id)[0] || gCmp(a, b));
      return { total: ordered.length, entries: ordered.slice(0, limit).map(e => gOut(e, scored.get(e.id)[1])) };
    }
    function bridge(stems) {
      const heads = [], keys = new Set();
      const ents = G.filter(e => e.origin !== 'corpus' && stems.every(s => e.defk.includes(' ' + s + ' ')))
        .sort((a, b) => cmp(a.hn, b.hn) || a.id - b.id).slice(0, 15);
      for (const e of ents) for (const f of e._forms) {
        if (f.kind === 'standard') continue;
        const ts = tokens(f.text);
        if (ts.length === 1 && elisionKey(ts[0]).length >= 3) { keys.add(elisionKey(ts[0])); heads.push(e.headword); }
      }
      return { heads: [...new Set(heads)].sort(), keys };
    }

    /* ---------- sample search */
    function lineTiers(q, lang) {   // -> [array of global line ids | null] in tier order
      if (lang === 'en') {
        const toks = enTokens(q), folds = toks.map(fold), stems = toks.map(enStem);
        const br = stems.length ? bridge(stems) : { heads: [], keys: new Set() };
        return { heads: br.heads, tiers: [
          andKeys(index.en.k0, folds), andKeys(index.en.k, stems),
          br.keys.size ? [...unionOf(index.fr.k2, br.keys)] : null,
          containsTier(index.en.k0, vocab.enK0, folds)] };
      }
      const toks = tokens(q), forms = toks.map(wordForms);
      return { heads: [], tiers: [
        keyTier(index.fr.k0, forms, fold), keyTier(index.fr.k1, forms, ruleKey), keyTier(index.fr.k2, forms, elisionKey),
        containsTier(index.fr.k0, vocab.frK0, toks.map(fold)), keyTier(index.fr.k3, forms, consonantKey)] };
    }
    function metaMatch(m, lang, info, tier) {
      if (lang === 'en') {
        if (tier === 0) return info.folds.length > 0 && info.folds.every(f => m.e0.has(f));
        if (tier === 1) return info.stems.length > 0 && info.stems.every(s => m.ek.has(s));
        if (tier === 3) return info.folds.length > 0 && info.folds.every(f => m.fold.includes(f));
        return false;
      }
      if (!info.forms.length) return false;
      if (tier === 3) return info.toks.every(t => m.fold.includes(fold(t)));
      const [set, fn] = [[m.k0, fold], [m.k1, ruleKey], [m.k2, elisionKey], null, [m.k3, consonantKey]][tier];
      for (const fs of info.forms) {
        const keys = new Set(); for (const f of fs) { const k = fn(f); if (k !== null && k !== '') keys.add(k); }
        if (!keys.size) return false;
        if (![...keys].some(k => set.has(k))) return false;
      }
      return true;
    }

    function search(params) {
      params = params || {};
      const lang = params.lang === 'en' ? 'en' : 'fr';
      const titleLang = (params.title_lang || lang) === 'en' ? 'en' : 'fr';
      const q = String(params.q || '').trim();
      const page = num(params.page, 1, 1, 1e6), per = num(params.per_page, 20, 1, 50), nHits = num(params.hits, 3, 0, 10);
      const tiers = lang === 'en' ? EN_TIERS : FR_TIERS;
      const ok = allowed(params);
      const tkey = s => ((titleLang === 'en' ? (s.title_en || s.title_fr) : (s.title_fr || s.title_en)) || '').toLowerCase();
      const best = new Map(), hits = new Map(); let heads = [];
      let order;
      if (q) {
        const lt = lineTiers(q, lang); heads = lt.heads; const seen = new Set();
        lt.tiers.forEach((ids, tier) => {
          if (ids === null) return;
          for (const gid of ids) {
            if (seen.has(gid)) continue; const [sid, pos] = L[gid];
            if (!ok.has(sid)) continue;
            seen.add(gid); if (!hits.has(sid)) hits.set(sid, []); hits.get(sid).push([tier, pos, gid]);
          }
        });
        const info = lang === 'en' ? (t => ({ folds: t.map(fold), stems: t.map(enStem) }))(enTokens(q))
          : (t => ({ toks: t, forms: t.map(wordForms) }))(tokens(q));
        const metaTier = new Map();
        for (const m of meta) {
          if (!ok.has(m.id)) continue;
          for (let t = 0; t < tiers.length; t++) if (metaMatch(m, lang, info, t)) { metaTier.set(m.id, t); break; }
        }
        for (const sid of new Set([...hits.keys(), ...metaTier.keys()])) {
          const ts = (hits.get(sid) || []).map(h => h[0]); if (metaTier.has(sid)) ts.push(metaTier.get(sid));
          best.set(sid, Math.min(...ts));
        }
        order = [...best.keys()].sort((a, b) => best.get(a) - best.get(b)
          || (hits.has(b) ? hits.get(b).length : 0) - (hits.has(a) ? hits.get(a).length : 0)
          || cmp(tkey(byId.get(a)), tkey(byId.get(b))) || a - b);
      } else {
        order = [...ok].sort((a, b) => cmp(tkey(byId.get(a)), tkey(byId.get(b))) || a - b);
      }
      const total = order.length, ids = order.slice((page - 1) * per, page * per);
      const results = ids.map(sid => {
        const s = byId.get(sid), hs = (hits.get(sid) || []).slice().sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2]);
        const card = { id: sid, title: titleLang === 'en' ? (s.title_en || s.title_fr) : (s.title_fr || s.title_en),
          title_fr: s.title_fr, title_en: s.title_en, tags: s.tags, line_count: s.line_count, has_video: s.has_video,
          hit_count: hs.length, best_match: best.has(sid) ? TIER_NOTE[tiers[best.get(sid)]] : null,
          hits: hs.slice(0, nHits).map(h => ({ position: h[1], match: TIER_NOTE[tiers[h[0]]], tier: tiers[h[0]] })) };
        if (params.all_hits) card.all = hs.map(h => ({ position: h[1], match: TIER_NOTE[tiers[h[0]]], tier: tiers[h[0]] }));
        return card;
      });
      return { query: q, lang, title_lang: titleLang, total, page, per_page: per, pages: Math.max(Math.ceil(total / per), 1),
        via_glossary: heads, results };
    }

    /* every matching line of ONE sample, in reading order (used by the reader panel); no filters, no meta matches */
    function hitsIn(sid, params) {
      params = params || {}; const lang = params.lang === 'en' ? 'en' : 'fr', q = String(params.q || '').trim();
      if (!q) return [];
      const tiers = lang === 'en' ? EN_TIERS : FR_TIERS, seen = new Set(), out = [];
      lineTiers(q, lang).tiers.forEach((ids, tier) => {
        if (ids === null) return;
        for (const gid of ids) { if (seen.has(gid) || L[gid][0] !== sid) continue; seen.add(gid);
          out.push({ position: L[gid][1], tier: tiers[tier], match: TIER_NOTE[tiers[tier]] }); }
      });
      return out.sort((a, b) => a.position - b.position);
    }

    /* glossary as flat rows (the shape of glossary.csv) for the page's inline word lookups; editors' (corpus) glosses are left out */
    const glossaryRows = () => G.filter(e => e.origin !== 'corpus').map(e => ({ headword: e.headword, variants: e.variants.join('; '),
      pos: e.pos, standard: e.standard, definition_en: e.definition_en, definition_fr: e.definition_fr, example_fr: e.example_fr,
      example_en: e.example_en, source: e.source ? e.source.name : '', notes: '' }));

    const cache = new Map();
    return { search, hitsIn, glossarySearch, glossaryRows, lookup, samples, byId, notes: data.notes || {},
      facets: data.facets || null,
      sample(id) {                      // fetch (once) the transcript file of one sample
        if (!data.base && !data.readSample) throw new Error('no base url / reader configured');
        if (!cache.has(id)) cache.set(id, data.readSample ? Promise.resolve(data.readSample(id)) : fetch(data.base + 's/' + id + '.json').then(r => r.json()));
        return cache.get(id);
      } };
  }

  /* add the line text to a search card's hits, using that sample's file */
  function hydrate(card, file) {
    const byPos = new Map(file.lines.map(l => [l.p, l]));
    card.hits = card.hits.map(h => { const l = byPos.get(h.position) || {};
      return Object.assign({}, h, { fr: l.fr || '', en: l.en || '', t: l.t === undefined ? null : l.t, speaker: l.sp || null,
        group: groupOf(file.group_starts, h.position) }); });
    return card;
  }

  async function load(base) {
    if (base && !base.endsWith('/')) base += '/';
    base = base || '';
    const get = p => fetch(base + p).then(r => { if (!r.ok) throw new Error(p + ': ' + r.status); return r.json(); });
    const optional = p => fetch(base + p).then(r => r.ok ? r.json() : null).catch(() => null);   // tag descriptions: fine if absent
    const [index, samples, glossary, facets, notes] = await Promise.all([get('index.json'), get('samples.json'), get('glossary.json'), get('facets.json'), optional('notes.json')]);
    return create({ index, samples, glossary, facets, notes: notes || {}, base });
  }

  return { create, load, hydrate, groupOf, wordRanges, normalize: { fold, exact, letters, tokens, wordForms, ruleKey, elisionKey,
    consonantKey, phraseKeys, enStem, enTokens }, FR_TIERS, EN_TIERS, TIER_NOTE };
});
