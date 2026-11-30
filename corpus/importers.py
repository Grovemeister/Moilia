"""Load moilia.json and glossary.csv (the files the OCR tool and glossary tool already produce)."""
import csv
import re
from collections import Counter

from django.db import transaction

from . import normalize as N
from .models import (GlossaryEntry, GlossarySource, GlossaryVariant, Line, Place, Sample, Speaker, Tag,
                     TagCategory)
from .search import CITY_LABEL, SPEAKER_LABEL, STATE_LABEL


@transaction.atomic
def import_samples(data, replace=False, sequential_ids=False):
    """moilia.json -> normalized tables. Ville/Stéte become a Place, Speaker becomes Speaker rows,
    every other tag category becomes a TagCategory with Tag values. Re-running skips samples already present (same title, place and video).
    sequential_ids: sample N in the file gets id N, so file names in the published site stay the same from build to build."""
    stats = Counter()
    if replace:
        Sample.objects.all().delete()
    for n, item in enumerate(data, 1):
        title = (item.get("title") or "").strip() or "Untitled"
        tags = item.get("tags") or {}
        state = (tags.get(STATE_LABEL) or [""])[0].strip()
        city = (tags.get(CITY_LABEL) or [""])[0].strip()
        place = Place.objects.get_or_create(name=city, state=state)[0] if city else None
        if not replace and Sample.objects.filter(title_fr=title, place=place, video_url=item.get("video_url", "")).exists():
            stats["skipped (already present)"] += 1
            continue
        s = Sample.objects.create(**({"id": n} if sequential_ids else {}), title_fr=title, title_en=item.get("title_en", ""), place=place,
                                  video_url=item.get("video_url", ""), notes=item.get("notes", ""))
        for cat, vals in tags.items():
            if cat in (STATE_LABEL, CITY_LABEL):
                continue
            if cat == SPEAKER_LABEL:
                s.speakers.add(*[Speaker.objects.get_or_create(name=v.strip())[0] for v in vals if v.strip()])
                continue
            c, _ = TagCategory.objects.get_or_create(name=cat)
            s.tags.add(*[Tag.objects.get_or_create(category=c, value=v.strip())[0] for v in vals if v.strip()])
        rows = []
        for i, l in enumerate(item.get("lines") or []):
            if isinstance(l, str):
                l = {"fr": l}
            sp = (l.get("sp") or "").strip()
            line = Line(sample=s, position=i, fr=l.get("fr", ""), en=l.get("en", ""),
                        speaker=Speaker.objects.get_or_create(name=sp)[0] if sp else None,
                        t_seconds=l.get("t"), para_break=bool(l.get("br")))
            line.compute_keys()          # bulk_create skips save(), so build the search keys here
            rows.append(line)
        Line.objects.bulk_create(rows)
        stats["samples"] += 1
        stats["lines"] += len(rows)
    return stats


SOURCE_HINTS = [
    ("DORRANCE", dict(name="Dorrance 1935", author="Ward Allison Dorrance", year=1935,
                      title="The Survival of French in the Old District of Sainte Genevieve")),
    ("PAW-PAW", dict(name="Miller 1930", author="William Marion Miller", year=1930,
                     title="Missouri's 'Paw-Paw' French")),
    ("CREOLE DIALECT", dict(name="Carrière 1939", author="Joseph Médard Carrière", year=1939,
                            title="Creole Dialect of Missouri")),
]


def _source(raw):
    raw = (raw or "").strip()
    for hint, fields in SOURCE_HINTS:
        if hint in raw.upper():
            return GlossarySource.objects.get_or_create(name=fields["name"], defaults=fields)[0]
    return GlossarySource.objects.get_or_create(name=raw[:300])[0] if raw else None


@transaction.atomic
def import_glossary(path, origin=GlossaryEntry.PUBLISHED, replace=False):
    """glossary.csv (columns as written by the glossary tool; 'standard' is optional). Duplicates are skipped."""
    if replace:
        GlossaryEntry.objects.filter(origin=origin).delete()
    stats = Counter()
    seen = set(GlossaryEntry.objects.values_list("headword", "source__name", "definition_en"))
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
            if not r.get("headword"):
                stats["skipped (no headword)"] += 1
                continue
            src = _source(r.get("source"))
            key = (r["headword"], src.name if src else None, r.get("definition_en", ""))
            if key in seen:
                stats["skipped (duplicate)"] += 1
                continue
            seen.add(key)
            e = GlossaryEntry.objects.create(
                headword=r["headword"], standard=r.get("standard", ""), pos=r.get("pos", ""),
                definition_en=r.get("definition_en", ""), definition_fr=r.get("definition_fr", ""),
                example_fr=r.get("example_fr", ""), example_en=r.get("example_en", ""),
                source=src, origin=origin, notes=r.get("notes", ""))
            vs = [v.strip() for v in re.split(r"[;|]", r.get("variants", "")) if v.strip()]
            GlossaryVariant.objects.bulk_create([GlossaryVariant(entry=e, text=v) for v in vs])
            e.rebuild_forms()            # bulk_create skips signals
            stats["entries"] += 1
            if not (e.definition_en or e.definition_fr):
                stats["entries with no definition"] += 1
    return stats
