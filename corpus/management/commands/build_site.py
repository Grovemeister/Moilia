"""One command: moilia.json (+ glossary.csv)  ->  the finished site in docs/.

moilia.json, glossary.csv and tags.json (descriptions for the Browse page) stay the files you edit (by hand, or with the OCR / glossary tools).  The database is rebuilt
from them every time, so it is disposable: edits made in the admin are NOT kept by this command.
Sample N in the JSON always gets id N, so a fix to one sample changes only that sample's file in docs/site_data/s/.
"""
from pathlib import Path
import json

from django.apps import apps
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from corpus.importers import import_glossary, import_samples
from corpus.models import GlossaryEntry, GlossarySource, Place, Sample, Speaker, Tag, TagCategory


def reset_empty_sequences():
    """Make ids start at 1 again, so two builds of the same files are byte-identical (SQLite only)."""
    if connection.vendor != "sqlite":
        return
    with connection.cursor() as c:
        for m in apps.get_app_config("corpus").get_models():
            if not m.objects.exists():
                c.execute("DELETE FROM sqlite_sequence WHERE name = %s", [m._meta.db_table])


class Command(BaseCommand):
    help = "Rebuild the whole site (docs/) from moilia.json and glossary.csv"

    def add_arguments(self, p):
        p.add_argument("--json", default="moilia.json")
        p.add_argument("--glossary", default="glossary.csv")
        p.add_argument("--tags", default="tags.json")
        p.add_argument("--out", default="docs")

    def handle(self, **kw):
        jp, gp, out = Path(kw["json"]), Path(kw["glossary"]), kw["out"]
        if not jp.exists():
            raise CommandError(f"Can't find {jp}. Put moilia.json in this folder, or use --json path\\to\\moilia.json")
        try:
            data = json.loads(jp.read_text(encoding="utf-8-sig"))
        except ValueError as e:
            raise CommandError(f"{jp} is not valid JSON: {e}  (a missing comma or quote near that spot is the usual cause)")
        if not isinstance(data, list):
            raise CommandError(f"{jp} should be a list of samples ( [ {{...}}, {{...}} ] ).")

        call_command("migrate", verbosity=0)
        with transaction.atomic():
            Sample.objects.all().delete()                       # lines go with their samples
            for m in (Place, Speaker, Tag, TagCategory):
                m.objects.all().delete()
            GlossaryEntry.objects.filter(origin=GlossaryEntry.PUBLISHED).delete()
            GlossarySource.objects.filter(entries__isnull=True).delete()
            reset_empty_sequences()
            st = import_samples(data, replace=True, sequential_ids=True)
            self.stdout.write(f"{jp}: {st['samples']} samples, {st['lines']} lines")
            if gp.exists():
                for k, v in import_glossary(gp).items():
                    self.stdout.write(f"{gp}: {k}: {v}")
            else:
                self.stdout.write(f"({gp} not found: building without a glossary)")
        call_command("export_static", out=out, tags=kw["tags"], stdout=self.stdout)
        self.stdout.write(self.style.SUCCESS(f"Done. Preview:  cd {out}  then  python -m http.server 8001   (then open http://localhost:8001)"))
