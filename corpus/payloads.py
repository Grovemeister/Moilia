"""JSON payloads shared by the live API and the static export."""
from collections import defaultdict

from django.db.models import Count

from . import search
from .models import GlossaryEntry, Place, Sample, Speaker, TagCategory


def facets():
    """Everything the filter menus and the city map need, as counts only (no samples)."""
    cats = []
    for c in TagCategory.objects.prefetch_related("tags"):
        vals = [{"value": t.value, "count": t.samples.count()} for t in c.tags.all()]
        cats.append({"name": c.name, "values": [v for v in vals if v["count"]]})
    places = [{"id": p.pk, "name": p.name, "state": p.state, "lat": p.lat, "lng": p.lng, "count": p.n}
              for p in Place.objects.annotate(n=Count("samples")).filter(n__gt=0)]
    speakers = [{"id": p.pk, "name": p.name, "count": p.n}
                for p in Speaker.objects.annotate(n=Count("samples")).filter(n__gt=0)]
    states = defaultdict(int)
    for p in places:
        states[p["state"]] += p["count"]
    return {"labels": {"state": search.STATE_LABEL, "city": search.CITY_LABEL, "speaker": search.SPEAKER_LABEL},
            "categories": [c for c in cats if c["values"]],
            "states": [{"value": k, "count": v} for k, v in sorted(states.items())],
            "places": places, "speakers": speakers, "sample_count": Sample.objects.count()}


def _place(s):
    return ({"id": s.place.pk, "name": s.place.name, "state": s.place.state, "lat": s.place.lat, "lng": s.place.lng}
            if s.place else None)


def sample_header(s, title_lang="fr"):
    starts = search.group_starts([s.pk]).get(s.pk, [])
    return {"id": s.pk, "title": s.title(title_lang), "title_fr": s.title_fr, "title_en": s.title_en,
            "video_url": s.video_url, "notes": s.notes, "tags": search.tag_dict(s), "place": _place(s),
            "line_count": s.lines.count(), "group_count": len(starts), "group_starts": starts}


def sample_card(s):
    """One row of samples.json: enough to list, filter and sort, no transcript."""
    return {"id": s.pk, "title_fr": s.title_fr, "title_en": s.title_en, "tags": search.tag_dict(s),
            "place": _place(s), "speakers": [{"id": p.pk, "name": p.name} for p in s.speakers.all()],
            "line_count": s.lines.count(), "has_video": bool(s.video_url)}


def sample_file(s):
    """s/<id>.json: header plus the whole transcript of ONE sample."""
    h = sample_header(s)
    h["lines"] = [{"p": l.position, "fr": l.fr, "en": l.en, "t": l.t_seconds,
                   "sp": l.speaker.name if l.speaker_id else None, "br": l.para_break}
                  for l in s.lines.select_related("speaker")]
    return h


def glossary_entries():
    out = []
    for e in GlossaryEntry.objects.select_related("source").prefetch_related("variants", "forms"):
        out.append({
            "id": e.pk, "headword": e.headword, "hn": e.headword_norm, "pos": e.pos, "standard": e.standard,
            "definition_en": e.definition_en, "definition_fr": e.definition_fr,
            "example_fr": e.example_fr, "example_en": e.example_en,
            "variants": [v.text for v in e.variants.all()], "origin": e.origin, "proofread": e.proofread,
            "locator": e.locator, "defk": e.def_k,
            "source": ({"name": e.source.name, "author": e.source.author, "year": e.source.year, "rank": e.source.rank}
                       if e.source else None),
            "forms": [[f.text, f.kind, f.exact, f.fold, f.k1, f.k2] for f in e.forms.all()]})
    return out
