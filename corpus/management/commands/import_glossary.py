from django.core.management.base import BaseCommand

from corpus.importers import import_glossary
from corpus.models import GlossaryEntry


class Command(BaseCommand):
    help = "Import glossary.csv from the glossary tool"

    def add_arguments(self, p):
        p.add_argument("path")
        p.add_argument("--origin", default="published", choices=[o for o, _ in GlossaryEntry.ORIGINS])
        p.add_argument("--replace", action="store_true", help="delete existing entries of this origin first")

    def handle(self, path, origin, replace, **kw):
        for k, v in import_glossary(path, origin=origin, replace=replace).items():
            self.stdout.write(f"{k}: {v}")
