"""Ask the Python engine hundreds of questions and record its answers, so corpus/js/check_parity.js can confirm
the JavaScript engine gives exactly the same ones."""
import json
import random
import re

from django.http import QueryDict

from . import glossary, normalize as N, search
from .models import GlossaryEntry, Line, Sample

PAIRS = ["p'tsit", "petsit", "petit", "ptit", "ch'val", "cheval", "chval", "somp'son", "sompson", "djob", "job",
         "dzire", "dire", "dzifférence", "différence", "eune", "une", "ein", "un", "fouès", "fois", "vouèsins",
         "voisins", "histouère", "histoire", "avouère", "avoir", "pis", "puis", "l'p'tsit", "d'm'aouère"]


def _qd(params):
    qd = QueryDict(mutable=True)
    for k, v in params.items():
        for x in (v if isinstance(v, list) else [v]):
            qd.update({k: x})
    return qd


def _expect(params):
    r = search.run(_qd(params))
    return {"total": r["total"], "pages": r["pages"], "via": r["via_glossary"],
            "results": [{"id": c["id"], "hit_count": c["hit_count"], "best": c["best_match"],
                         "hits": [[h["position"], h["match"]] for h in c["hits"]]} for c in r["results"]]}


def _g(entries):
    return [[e.get("id"), e.get("match"), e["origin"]] for e in entries]


def write(path, seed=7, n_words=140):
    rnd = random.Random(seed)
    fr_words = sorted({t for (fr,) in Line.objects.values_list("fr") for t in N.tokens(fr)})
    en_words = sorted({t.lower() for (en,) in Line.objects.values_list("en") for t in N.en_tokens(en)})
    fr_lines = [fr for (fr,) in Line.objects.values_list("fr") if len(N.tokens(fr)) >= 2]
    en_lines = [en for (en,) in Line.objects.values_list("en") if len(N.en_tokens(en)) >= 2]

    def bigram(line, toks):
        ts = toks(line)
        i = rnd.randrange(len(ts) - 1)
        return " ".join(ts[i:i + 2])

    fr_q = PAIRS + rnd.sample(fr_words, min(n_words, len(fr_words))) \
        + [bigram(l, N.tokens) for l in rnd.sample(fr_lines, min(40, len(fr_lines)))] \
        + ["Chevaliers", "chévaliers", "a", "à", "l'", "p'ts", "!!", "tsit", "Cahokia", "conte", "Carrière"]
    en_q = rnd.sample(en_words, min(100, len(en_words))) \
        + [bigram(l, N.en_tokens) for l in rnd.sample(en_lines, min(20, len(en_lines)))] \
        + ["horse", "horses", "little", "kings", "a", "the", "!!", "tree", "Cahokia", "tale"]

    cases = [{"params": {"q": q, "lang": "fr"}} for q in fr_q]
    cases += [{"params": {"q": q, "lang": "en"}} for q in en_q]
    cases += [{"params": {"q": q, "lang": "en", "title_lang": "fr"}} for q in en_q[:15]]
    cases += [{"params": {"q": q, "lang": "fr", "title_lang": "en", "per_page": 3, "page": 2, "hits": 5}} for q in PAIRS[:12]]
    cases += [{"params": {}}, {"params": {"title_lang": "en"}}, {"params": {"per_page": 7, "page": 3}}]
    # filters: every state, every tag value, a place, a speaker, combined with queries
    s0 = Sample.objects.select_related("place").prefetch_related("tags__category", "speakers").first()
    filt = []
    for st in sorted({p for p in Sample.objects.exclude(place=None).values_list("place__state", flat=True)}):
        filt.append({"state": st})
        filt.append({"tag": [f"{search.STATE_LABEL}:{st}"]})
    for t in sorted({(t.category.name, t.value) for s in Sample.objects.prefetch_related("tags__category") for t in s.tags.all()}):
        filt.append({"tag": [f"{t[0]}:{t[1]}"]})
    for pid in Sample.objects.exclude(place=None).values_list("place_id", flat=True).distinct()[:6]:
        filt.append({"place": [str(pid)]})
    for sid in s0.speakers.values_list("pk", flat=True) if s0 else []:
        filt.append({"speaker": [str(sid)]})
    filt.append({"tag": ["Type:Conte", "Type:Chanson"]})
    filt.append({"tag": ["Type:Conte"], "state": "Illinois"})
    for f in filt:
        cases.append({"params": dict(f)})
        cases.append({"params": dict(f, q="petsit")})
        cases.append({"params": dict(f, q="the", lang="en")})
    for c in cases:
        c["expect"] = _expect(c["params"])

    head = [h for (h,) in GlossaryEntry.objects.values_list("headword")]
    gq = [(w, "fr") for w in rnd.sample(head, min(80, len(head)))] + [(w, "fr") for w in PAIRS] \
        + [(w, "en") for w in rnd.sample(en_words, min(60, len(en_words)))] + [("horse", "en"), ("x", "fr"), ("é", "fr")]
    gcases = []
    for q, lang in gq:
        r = glossary.search(q, lang, 6)
        gcases.append({"q": q, "lang": lang, "total": r["total"], "entries": _g(r["entries"])})
    lookups = rnd.sample(fr_words, min(150, len(fr_words))) + head[:60] + ["d'avais", "l'bois", "qu'i'", "j'sais", "Mais", "maïs", "robeurs", "i'a"]
    lcases = []
    for w in lookups:
        r = glossary.lookup(w)
        lcases.append({"word": w, "units": [{"text": u["text"], "match": u["match"], "entries": _g(u["entries"])} for u in r["units"]]})
    json.dump({"searches": cases, "glossary": gcases, "lookups": lcases}, open(path, "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    return len(cases) + len(gcases) + len(lcases)
