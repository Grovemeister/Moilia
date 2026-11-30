"""Sample search.  The static site runs the same rules in JavaScript (corpus/js/moilia-core.js);
corpus/parity.py checks that the two give identical answers.

Matching is by word.  A query is split into words and EVERY word must be found in the line (no adjacency).
A word is looked up at five levels, best first (French) -- each line is reported at the first level that matches:
  exact       the accent-folded word is in the line (also with a leading l' d' c' ... peeled off)
  spelling    same after dialect spelling rules (p'tsit / petsit, dz > d, ouè > oi ...)
  elision     same after also dropping every 'e' (p'tsit / petit, ch'val / cheval)
  contains    the folded word is part of a longer word (cheval / chevaliers)
  consonants  same consonants only (last resort)
English: exact word > stem > via a glossary headword > part of a word.
"""
from bisect import bisect_right
from collections import defaultdict

from django.db.models import Count, Min, Q

from . import normalize as N
from .models import GlossaryEntry, Line, Sample

STATE_LABEL, CITY_LABEL, SPEAKER_LABEL = "Stéte", "Ville", "Speaker"   # category names shown by the site
FR_TIERS = ["exact", "spelling", "elision", "contains", "consonants"]
EN_TIERS = ["exact", "words", "glossary", "contains"]
TIER_NOTE = {"exact": "exact word (accents ignored)", "spelling": "similar spelling", "elision": "dropped vowel",
             "contains": "part of a longer word", "consonants": "similar consonants",
             "words": "English word match", "glossary": "via glossary"}
MAX_PER_PAGE = 50


def _ints(vals):
    return [int(v) for v in vals if str(v).isdigit()]


def filtered_samples(params):
    """Tag / place / speaker filters: values inside one category are OR, different categories are AND.
    tag=Category:Value works for the real tag categories and for Stéte, Ville and Speaker."""
    qs = Sample.objects.all()
    by_cat = defaultdict(list)
    for t in params.getlist("tag"):
        c, _, v = t.partition(":")
        if v:
            by_cat[c.strip()].append(v.strip())
    for c, vals in by_cat.items():
        if c == STATE_LABEL:
            qs = qs.filter(place__state__in=vals)
        elif c == CITY_LABEL:
            qs = qs.filter(place__name__in=vals)
        elif c == SPEAKER_LABEL:
            qs = qs.filter(speakers__name__in=vals)
        else:
            qs = qs.filter(tags__category__name=c, tags__value__in=vals)
    if params.getlist("place"):
        qs = qs.filter(place_id__in=_ints(params.getlist("place")))
    if params.getlist("state"):
        qs = qs.filter(place__state__in=params.getlist("state"))
    if params.getlist("speaker"):
        qs = qs.filter(speakers__id__in=_ints(params.getlist("speaker")))
    return Sample.objects.filter(pk__in=qs.values("pk"))


# ------------------------------------------------------------------ tiers as database queries
_FN = {"exact": ("k0", N.fold), "spelling": ("k1", N.rule_key), "elision": ("k2", N.elision_key),
       "consonants": ("k3", N.consonant_key)}


def fr_info(q):
    toks = N.tokens(q)
    return {"toks": toks, "forms": [N.word_forms(t) for t in toks]}


def fr_tier_q(prefix, info, tier):
    if not info["forms"]:
        return None
    q = Q()
    if tier == "contains":
        for t in info["toks"]:
            q &= Q(**{f"{prefix}fold__contains": N.fold(t)})
        return q
    col, fn = _FN[tier]
    for forms in info["forms"]:
        keys = {fn(f) for f in forms} - {None, ""}
        if not keys:
            return None          # this word has no key at this tier (e.g. too few consonants): skip the tier
        tq = Q()
        for k in keys:
            tq |= Q(**{f"{prefix}{col}__contains": f" {k} "})
        q &= tq
    return q


def en_info(q):
    toks = N.en_tokens(q)
    return {"folds": [N.fold(t) for t in toks], "stems": [N.en_stem(t) for t in toks]}


def _all(prefix_col, values, pad=True):
    q = Q()
    for v in values:
        q &= Q(**{prefix_col + "__contains": f" {v} " if pad else v})
    return q if values else None


def bridge(stems):
    """English word -> glossary headwords (non-corpus entries only) -> their French dropped-vowel keys."""
    q = Q()
    for s in stems:
        q &= Q(def_k__contains=f" {s} ")
    heads, keys = [], set()
    entries = GlossaryEntry.objects.filter(q).exclude(origin=GlossaryEntry.CORPUS) \
        .order_by("headword_norm", "pk").prefetch_related("forms")[:15]
    for e in entries:
        for f in e.forms.all():
            if f.kind == "standard":
                continue
            toks = N.tokens(f.text)
            if len(toks) == 1 and len(N.elision_key(toks[0])) >= 3:
                keys.add(N.elision_key(toks[0]))
                heads.append(e.headword)
    return sorted(set(heads)), keys


def line_tier_queries(q, lang):
    if lang == "en":
        info = en_info(q)
        heads, keys = bridge(info["stems"]) if info["stems"] else ([], set())
        gq = Q()
        for k in keys:
            gq |= Q(fr_k2__contains=f" {k} ")
        return [_all("en_k0", info["folds"]), _all("en_k", info["stems"]), gq if keys else None,
                _all("en_fold", info["folds"], pad=False)], heads
    info = fr_info(q)
    return [fr_tier_q("fr_", info, t) for t in FR_TIERS], []


def meta_tier_queries(q, lang):
    if lang == "en":
        info = en_info(q)
        return [_all("meta_en_k0", info["folds"]), _all("meta_en_k", info["stems"]), None,
                _all("meta_fold", info["folds"], pad=False)]
    info = fr_info(q)
    return [fr_tier_q("meta_", info, t) for t in FR_TIERS]


def find_hits(sample_qs, q, lang):
    """-> ({sample_id: [(tier, position, line_id)]}, {sample_id: tier}, bridged headwords)"""
    base = Line.objects.filter(sample__in=sample_qs)
    seen, hits = set(), defaultdict(list)
    queries, heads = line_tier_queries(q, lang)
    for tier, tq in enumerate(queries):
        if tq is None:
            continue
        for pk, sid, pos in base.filter(tq).values_list("pk", "sample_id", "position"):
            if pk not in seen:
                seen.add(pk)
                hits[sid].append((tier, pos, pk))
    meta = {}
    for tier, tq in enumerate(meta_tier_queries(q, lang)):
        if tq is None:
            continue
        for sid in sample_qs.filter(tq).values_list("pk", flat=True):
            meta.setdefault(sid, tier)
    return hits, meta, heads


# ------------------------------------------------------------------ paragraphs (display groups)
def group_starts(sample_ids):
    mins = dict(Line.objects.filter(sample_id__in=sample_ids).values_list("sample_id").annotate(m=Min("position")))
    starts = defaultdict(set)
    for sid, m in mins.items():
        starts[sid].add(m)
    for sid, pos in Line.objects.filter(sample_id__in=sample_ids, para_break=True).values_list("sample_id", "position"):
        starts[sid].add(pos)
    return {sid: sorted(v) for sid, v in starts.items()}


def group_of(starts, pos):
    return max(bisect_right(starts, pos) - 1, 0)


def tag_dict(s):
    d = defaultdict(list)
    if s.place_id:
        d[STATE_LABEL].append(s.place.state)
        d[CITY_LABEL].append(s.place.name)
    for t in s.tags.all():
        d[t.category.name].append(t.value)
    if s.speakers.all():
        d[SPEAKER_LABEL] = [sp.name for sp in s.speakers.all()]
    return dict(d)


def card(s, title_lang, n_lines, tier, hit_list, line_rows, starts):
    return {
        "id": s.pk, "title": s.title(title_lang), "title_fr": s.title_fr, "title_en": s.title_en,
        "tags": tag_dict(s), "line_count": n_lines, "has_video": bool(s.video_url),
        "hit_count": len(hit_list), "best_match": TIER_NOTE.get(tier) if tier is not None else None,
        "hits": [{"position": pos, "group": group_of(starts, pos), "match": TIER_NOTE[tname],
                  "fr": line_rows[pk].fr, "en": line_rows[pk].en, "t": line_rows[pk].t_seconds,
                  "speaker": line_rows[pk].speaker.name if line_rows[pk].speaker_id else None}
                 for tname, pos, pk in hit_list],
    }


def _num(params, key, default, lo, hi):
    v = str(params.get(key, default))
    return max(lo, min(int(v), hi)) if v.isdigit() else default


def run(params):
    lang = "en" if params.get("lang") == "en" else "fr"
    title_lang = "en" if params.get("title_lang", lang) == "en" else "fr"
    q = params.get("q", "").strip()
    page, per, n_hits = _num(params, "page", 1, 1, 10 ** 6), _num(params, "per_page", 20, 1, MAX_PER_PAGE), _num(params, "hits", 3, 0, 10)
    tiers = EN_TIERS if lang == "en" else FR_TIERS

    sample_qs = filtered_samples(params)
    titles = {pk: (fr, en) for pk, fr, en in sample_qs.values_list("pk", "title_fr", "title_en")}

    def tkey(sid):
        fr, en = titles[sid]
        return ((en or fr) if title_lang == "en" else (fr or en)).lower()

    best, hits, heads = {}, {}, []
    if q:
        hits, meta, heads = find_hits(sample_qs, q, lang)
        for sid in set(hits) | set(meta):
            best[sid] = min([h[0] for h in hits.get(sid, [])] + ([meta[sid]] if sid in meta else []))
        order = sorted(best, key=lambda sid: (best[sid], -len(hits.get(sid, [])), tkey(sid), sid))
    else:
        order = sorted(titles, key=lambda sid: (tkey(sid), sid))
    total = len(order)
    ids = order[(page - 1) * per: page * per]

    samples = {s.pk: s for s in Sample.objects.filter(pk__in=ids).select_related("place")
               .prefetch_related("tags__category", "speakers")}
    counts = dict(Line.objects.filter(sample_id__in=ids).values_list("sample_id").annotate(n=Count("pk")))
    starts = group_starts(ids)
    shown = {sid: sorted(hits.get(sid, []))[:n_hits] for sid in ids}
    line_ids = [pk for v in shown.values() for _, _, pk in v]
    line_rows = {l.pk: l for l in Line.objects.filter(pk__in=line_ids).select_related("speaker")}
    results = []
    for sid in ids:
        h = [(tiers[t], pos, pk) for t, pos, pk in shown[sid]]
        c = card(samples[sid], title_lang, counts.get(sid, 0), tiers[best[sid]] if sid in best else None,
                 h, line_rows, starts.get(sid, [0]))
        c["hit_count"] = len(hits.get(sid, []))
        results.append(c)
    return {"query": q, "lang": lang, "title_lang": title_lang, "total": total, "page": page, "per_page": per,
            "pages": max((total + per - 1) // per, 1), "via_glossary": heads, "results": results}
