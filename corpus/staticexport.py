"""Write the whole site as plain files (no server needed):

  index.json      search index: keys -> line ids (no transcript text)
  samples.json    one small card per sample: titles, tags, place, speakers
  facets.json     filter-menu values with counts, and places with coordinates (for the city map)
  glossary.json   every glossary entry with its precomputed keys
  s/<id>.json     header + full transcript of ONE sample, fetched only when a sample is opened
  notes.json      tag descriptions for the Browse page (only if tags.json exists)
  moilia-core.js  the search engine (copied from corpus/js)
  manifest.json   what was built, and when
"""
import json
import re
import shutil
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from . import payloads
from .models import GlossaryEntry, Line, Place, Sample

JS_DIR = Path(__file__).resolve().parent / "js"
DMS = re.compile(r"""(\d+(?:\.\d+)?)\s*°\s*(?:(\d+(?:\.\d+)?)\s*[′'’]\s*)?(?:(\d+(?:\.\d+)?)\s*(?:[″"”]|''|′′)\s*)?([NSEWnsew])""")


def _dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return path.stat().st_size


def parse_coords(text):
    """'38°34′15″N 90°11′24″W' (as copied from Wikipedia) or '38.5708, -90.19' -> (lat, lng)."""
    t = text.strip()
    m = DMS.findall(t)
    if len(m) == 2:
        out = {}
        for d, mi, sec, h in m:
            v = float(d) + float(mi or 0) / 60 + float(sec or 0) / 3600
            out[h.upper()] = -v if h.upper() in "SW" else v
        if set(out) in ({"N", "E"}, {"N", "W"}, {"S", "E"}, {"S", "W"}):
            lat = out.get("N", out.get("S")); lng = out.get("E", out.get("W"))
            return round(lat, 5), round(lng, 5)
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*[,;\s]\s*(-?\d+(?:\.\d+)?)\s*", t)
    if m and abs(float(m[1])) <= 90 and abs(float(m[2])) <= 180:
        return float(m[1]), float(m[2])
    raise ValueError(f"can't read the coordinates {text!r} (use 38°34′15″N 90°11′24″W or 38.5708, -90.1903)")


def load_notes(path):
    """tags.json -> (notes, {place: (lat, lng)}, [warnings]).
    notes = {"categories": {category: {"fr": ..., "en": ...}},
             "tags": {category: {value: {"fr", "en", "text", "text_fr"}}}}   (only what is filled in)
    A tag's value in moilia.json is its permanent key; fr / en are the names the site shows. Keys starting with _ are comments,
    except _categories (display names of the categories). A tag entry may also be plain text (its description)."""
    path = Path(path)
    if not path.exists():
        return {}, {}, []
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        raise ValueError(f"{path} is not valid JSON: {e}  (a missing comma or quote near that spot is the usual cause)")
    if not isinstance(raw, dict):
        raise ValueError(f'{path} should look like {{"Type": {{"Conte": {{"en": "Folktale"}}}}}}')
    from . import search
    known = set()
    for smp in Sample.objects.select_related("place").prefetch_related("tags__category", "speakers"):
        for c, vals in search.tag_dict(smp).items():
            known.update((c, v) for v in vals)
    known_cats = {c for c, _ in known}
    notes, coords, warnings = {"categories": {}, "tags": {}}, {}, []

    def text_of(item, where, key):
        v = item.get(key, "")
        if not isinstance(v, str):
            raise ValueError(f'{path}: {where}: "{key}" should be text in quotes')
        return v.strip()

    for cat, item in (raw.get("_categories") or {}).items():
        item = {"en": item} if isinstance(item, str) else item
        if not isinstance(item, dict) or set(item) - {"fr", "en"}:
            raise ValueError(f'{path}: _categories: "{cat}" should look like {{"fr": "Année", "en": "Year"}}')
        names = {k: text_of(item, f'_categories "{cat}"', k) for k in ("fr", "en") if text_of(item, f'_categories "{cat}"', k)}
        if names:
            notes["categories"][cat] = names
            if cat not in known_cats:
                warnings.append(f'{path.name}: _categories "{cat}" matches no tag category in your samples (check the spelling)')
    for cat, vals in raw.items():
        if cat.startswith("_"):
            continue
        if not isinstance(vals, dict):
            raise ValueError(f'{path}: "{cat}" should hold {{"tag value": ...}} pairs')
        for val, item in vals.items():
            item = {"text": item} if isinstance(item, str) else item
            if not isinstance(item, dict):
                raise ValueError(f'{path}: "{cat}: {val}" should be text in quotes or an object like {{"en": "..."}}')
            extra = set(item) - {"fr", "en", "text", "text_fr", "coords"}
            if extra:
                raise ValueError(f'{path}: "{cat}: {val}" has {sorted(extra)}; allowed: "fr", "en", "text", "text_fr", "coords"')
            where = f'"{cat}: {val}"'
            entry = {k: text_of(item, where, k) for k in ("fr", "en", "text", "text_fr") if text_of(item, where, k)}
            place = text_of(item, where, "coords")
            if not entry and not place:
                continue
            if (cat, val) not in known:
                warnings.append(f'{path.name}: "{cat}: {val}" matches no sample\'s tags (fine if you plan to add one; otherwise check the spelling)')
            if entry:
                notes["tags"].setdefault(cat, {})[val] = entry
            if place:
                if cat != search.CITY_LABEL:
                    warnings.append(f'{path.name}: coordinates are only used for places ("{search.CITY_LABEL}"), not "{cat}: {val}"')
                else:
                    try:
                        coords[val] = parse_coords(place)
                    except ValueError as e:
                        raise ValueError(f'{path}: {where}: {e}')
    return (notes if notes["categories"] or notes["tags"] else {}), coords, warnings


def build_index():
    lines = []
    fr = {c: defaultdict(list) for c in ("k0", "k1", "k2", "k3")}
    en = {"k0": defaultdict(list), "k": defaultdict(list)}
    rows = Line.objects.order_by("sample_id", "position").values_list(
        "sample_id", "position", "fr_k0", "fr_k1", "fr_k2", "fr_k3", "en_k0", "en_k")
    for gid, (sid, pos, a, b, c, d, e0, ek) in enumerate(rows):
        lines.append([sid, pos])
        for col, text in zip(("k0", "k1", "k2", "k3"), (a, b, c, d)):
            for key in text.split():
                fr[col][key].append(gid)
        for col, text in (("k0", e0), ("k", ek)):
            for key in text.split():
                en[col][key].append(gid)
    meta = [{"id": s.pk, "fold": s.meta_fold, "k0": s.meta_k0.split(), "k1": s.meta_k1.split(),
             "k2": s.meta_k2.split(), "k3": s.meta_k3.split(), "e0": s.meta_en_k0.split(), "ek": s.meta_en_k.split()}
            for s in Sample.objects.order_by("pk")]
    return {"v": 1, "lines": lines, "fr": fr, "en": en, "meta": meta}


def export(out, notes=None, coords=None):
    out = Path(out)
    if (out / "s").exists():
        shutil.rmtree(out / "s")           # drop files of samples that were deleted
    sizes = {}
    for name, (lat, lng) in (coords or {}).items():
        Place.objects.filter(name=name).update(lat=lat, lng=lng)
    samples = list(Sample.objects.select_related("place").prefetch_related("tags__category", "speakers"))
    sizes["index.json"] = _dump(out / "index.json", build_index())
    sizes["samples.json"] = _dump(out / "samples.json", [payloads.sample_card(s) for s in samples])
    sizes["facets.json"] = _dump(out / "facets.json", payloads.facets())
    sizes["glossary.json"] = _dump(out / "glossary.json", payloads.glossary_entries())
    biggest = 0
    for s in samples:
        n = _dump(out / "s" / f"{s.pk}.json", payloads.sample_file(s))
        biggest = max(biggest, n)
    sizes[f"s/<id>.json ({len(samples)} files, largest {biggest})"] = sum(p.stat().st_size for p in (out / "s").glob("*.json"))
    if notes:
        sizes["notes.json"] = _dump(out / "notes.json", notes)
    elif (out / "notes.json").exists():
        (out / "notes.json").unlink()
    shutil.copy(JS_DIR / "moilia-core.js", out / "moilia-core.js")
    if (JS_DIR / "vendor").exists():                  # Leaflet, loaded only when the Browse map is opened
        shutil.copytree(JS_DIR / "vendor", out / "vendor", dirs_exist_ok=True)
    missing = [f"{p.name} ({p.samples.count()} sample{'s' if p.samples.count() != 1 else ''})"
               for p in Place.objects.filter(lat__isnull=True) if p.samples.exists()]
    manifest = {"missing_coords": missing, "built": datetime.now(timezone.utc).isoformat(timespec="seconds"), "samples": len(samples),
                "lines": Line.objects.count(), "glossary_entries": GlossaryEntry.objects.count(),
                "bytes": sizes}
    _dump(out / "manifest.json", manifest)
    return manifest
