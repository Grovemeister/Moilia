import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from django.test import TestCase

from corpus import parity, staticexport
from corpus.importers import import_samples
from corpus.models import GlossaryEntry, GlossarySource, GlossaryVariant

from .test_api import DATA

JS = Path(staticexport.__file__).resolve().parent / "js"


class StaticExportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        import_samples(DATA)
        src = GlossarySource.objects.create(name="Dorrance 1935")
        e = GlossaryEntry.objects.create(headword="ch'val", pos="n.", definition_en="horse", source=src)
        GlossaryVariant.objects.create(entry=e, text="chvâ")
        GlossaryEntry.objects.create(headword="som'pson", definition_en="Samson (guess)", origin="corpus")
        GlossaryEntry.objects.create(headword="mais", definition_en="but")
        GlossaryEntry.objects.create(headword="maïs", definition_en="corn")

    def setUp(self):
        self.out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.out, ignore_errors=True)

    def test_files_written_and_transcripts_are_per_sample(self):
        m = staticexport.export(self.out)
        self.assertEqual(m["samples"], 2)
        for name in ("index.json", "samples.json", "facets.json", "glossary.json", "moilia-core.js", "manifest.json"):
            self.assertTrue((self.out / name).exists(), name)
        samples = json.loads((self.out / "samples.json").read_text())
        self.assertNotIn("lines", samples[0])                         # the list carries no transcript
        s = json.loads((self.out / "s" / f"{samples[0]['id']}.json").read_text())
        self.assertTrue(s["lines"])
        index = json.loads((self.out / "index.json").read_text())
        self.assertNotIn("Bonsoir le maître", json.dumps(index, ensure_ascii=False))   # index holds keys, not text

    def test_deleted_samples_leave_no_stale_files(self):
        staticexport.export(self.out)
        from corpus.models import Sample
        Sample.objects.filter(title_fr="La Guiannée").delete()
        staticexport.export(self.out)
        self.assertEqual(len(list((self.out / "s").glob("*.json"))), 1)

    def test_javascript_engine_matches_python(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        staticexport.export(self.out)
        parity.write(self.out / "parity.json")
        r = subprocess.run([node, str(JS / "check_parity.js"), str(self.out)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
