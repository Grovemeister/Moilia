"""Glossary lookup and search.

Precedence (decided with the project owner):  official > published > corpus guess.
 * a corpus (editors') gloss is NEVER listed in glossary search results;
 * it can only appear as an inline note on a word, and only when no published/official entry covers that word.
"""
import re

from . import normalize as N
from .models import GlossaryEntry, GlossaryForm

CL = {"j'": ("je", "I"), "c'": ("ce", "it, this"), "l'": ("le / la", "the"), "d'": ("de", "of, from"),
      "n'": ("ne", "not"), "s'": ("se", "oneself"), "m'": ("me", "me"), "t'": ("te", "you"),
      "qu'": ("que", "that, which"), "i'": ("il", "he, it"), "jusqu'": ("jusque", "until"),
      "lorsqu'": ("lorsque", "when"), "puisqu'": ("puisque", "since")}


def serialize(e, match=None):
    return {"id": e.pk, "headword": e.headword, "pos": e.pos, "standard": e.standard,
            "definition_en": e.definition_en, "definition_fr": e.definition_fr,
            "example_fr": e.example_fr, "example_en": e.example_en,
            "variants": [v.text for v in e.variants.all()],
            "origin": e.origin, "proofread": e.proofread, "locator": e.locator,
            "source": ({"name": e.source.name, "author": e.source.author, "year": e.source.year}
                       if e.source else None),
            "match": match}


def sort_key(e):
    return (GlossaryEntry.ORDER[e.origin], e.source.rank if e.source else 99, e.headword_norm, e.pk)


def pick(entries):
    """Apply precedence: sorted best-first, and corpus guesses dropped when anything better exists."""
    entries = sorted({e.pk: e for e in entries}.values(), key=sort_key)
    if any(e.origin != GlossaryEntry.CORPUS for e in entries):
        entries = [e for e in entries if e.origin != GlossaryEntry.CORPUS]
    return entries


def _entries(**filters):
    forms = GlossaryForm.objects.filter(**filters).select_related("entry__source").prefetch_related("entry__variants")
    return [f.entry for f in forms]


def _match_one(w):
    """The old site's rules: exact first; words of 5+ letters may also match ignoring accents and a final plural s/x."""
    ex = N.exact(w)
    ents = _entries(exact=ex)
    if ents:
        return "exact", ents
    if N.letters(w) >= N.SHORT_ACCENT_MIN:
        fw = N.fold(w).strip()
        ents = _entries(fold=fw)
        if ents:
            return "accents ignored", ents
        if re.search("[sxSX]$", w):
            ents = _entries(exact=ex[:-1])
            if ents:
                return "plural ignored", ents
            ents = _entries(fold=fw[:-1])
            if ents:
                return "accents and plural ignored", ents
    return None, []


def lookup(word):
    """Inline gloss for one word of a transcript. Whole token first; else split after each apostrophe (d'avais > d' + avais)."""
    word = N.norm_apos(word.strip())

    def unit(text):
        label, ents = _match_one(text)
        ents = pick(ents)
        if ents:
            return {"text": text, "match": label, "entries": [serialize(e, label) for e in ents]}
        key = N.exact(text)
        if key in CL:
            std, gl = CL[key]
            return {"text": text, "match": "built-in", "entries": [{
                "headword": text, "pos": "elision", "standard": std, "definition_en": gl, "origin": "builtin",
                "source": {"name": "standard French elision (built in)"}}]}
        return {"text": text, "match": None, "entries": []}

    whole = unit(word)
    if whole["entries"] or "'" not in word:
        return {"word": word, "units": [whole]}
    return {"word": word, "units": [unit(p) for p in re.findall(r"[^']+'?", word)]}


def search(q, lang="fr", limit=6):
    q = (q or "").strip()
    if len(N.fold(q)) < 2:
        return {"total": 0, "entries": []}
    base = GlossaryEntry.objects.exclude(origin=GlossaryEntry.CORPUS)   # corpus guesses are never listed
    scored = {}

    def add(ids, score, label):
        for i in ids:
            if i not in scored or score < scored[i][0]:
                scored[i] = (score, label)

    stems = [N.en_stem(t) for t in N.en_tokens(q)]
    if stems:
        dq = base
        for s in stems:
            dq = dq.filter(def_k__contains=f" {s} ")
        add(dq.values_list("pk", flat=True), 0 if lang == "en" else 5, "in definition")
    if lang == "fr":
        F = GlossaryForm.objects.filter(entry__in=base)
        k1, k2 = N.phrase_keys(q)
        fq = N.fold(q).strip()
        add(F.filter(exact=N.exact(q)).values_list("entry_id", flat=True), 0, "exact")
        add(F.filter(fold=fq).values_list("entry_id", flat=True), 1, "accents ignored")
        add(F.filter(k1=k1).values_list("entry_id", flat=True), 2, "spelling")
        add(F.filter(k2=k2).values_list("entry_id", flat=True), 3, "elision")
        add(F.filter(fold__startswith=fq).values_list("entry_id", flat=True), 4, "starts with")
    entries = {e.pk: e for e in base.filter(pk__in=scored).select_related("source").prefetch_related("variants")}
    ordered = sorted(entries.values(), key=lambda e: (scored[e.pk][0],) + sort_key(e))
    return {"total": len(ordered), "entries": [serialize(e, scored[e.pk][1]) for e in ordered[:limit]]}
