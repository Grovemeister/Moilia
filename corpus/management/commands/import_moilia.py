import json

from django.core.management.base import BaseCommand

from corpus.importers import import_samples


class Command(BaseCommand):
    help = "Import moilia.json (samples, lines, tags)"

    def add_arguments(self, p):
        p.add_argument("path")
        p.add_argument("--replace", action="store_true", help="delete all samples first")

    def handle(self, path, replace, **kw):
        with open(path, encoding="utf-8") as f:
            stats = import_samples(json.load(f), replace=replace)
        for k, v in stats.items():
            self.stdout.write(f"{k}: {v}")
