import shutil
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from corpus import parity, staticexport

SITE = Path(staticexport.__file__).resolve().parent / "site"


class Command(BaseCommand):
    help = "Build the static site: <out>/index.html + <out>/site_data/ (index, samples, glossary, per-sample transcripts)"

    def add_arguments(self, p):
        p.add_argument("--out", default="docs", help="folder to publish (GitHub Pages can serve /docs)")
        p.add_argument("--tags", default="tags.json", help="tag descriptions for the Browse page (optional)")
        p.add_argument("--parity", action="store_true",
                       help="also write site_data/parity.json: what Python answers for hundreds of queries, so Node can check the JS engine")

    def handle(self, out, **kw):
        out = Path(out)
        data = out / "site_data"
        try:
            notes, coords, warnings = staticexport.load_notes(kw["tags"])
        except ValueError as e:
            raise CommandError(str(e))
        m = staticexport.export(data, notes=notes, coords=coords)
        shutil.copy(SITE / "index.html", out / "index.html")
        for k, v in m["bytes"].items():
            self.stdout.write(f"  {k:48}{v:>9,} bytes")
        self.stdout.write(f"{m['samples']} samples, {m['lines']} lines, {m['glossary_entries']} glossary entries -> {out}/ (index.html + site_data/)")
        if m["missing_coords"]:
            warnings.append("no coordinates, so not on the map: " + ", ".join(m["missing_coords"]))
        for w in warnings:
            self.stdout.write(self.style.WARNING("  " + w))
        if kw.get("parity"):
            n = parity.write(data / "parity.json")
            self.stdout.write(f"parity.json: {n} cases.  Check with:  node corpus/js/check_parity.js {data}")
