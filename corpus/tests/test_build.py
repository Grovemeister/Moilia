import json
import shutil
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TransactionTestCase

from corpus.models import Sample

SAMPLES = [
    {"title": "P'tsit Jean", "tags": {"Stéte": ["Missouri"], "Ville": ["Racola"], "Type": ["Conte"]},
     "lines": [{"fr": "C'étaient ein p'tsit garçon.", "en": "There was a little boy."}]},
    {"title": "La Guiannée", "tags": {"Stéte": ["Illinois"], "Ville": ["Cahokia"]}, "lines": [{"fr": "Bonsoir le maître."}]},
]


class BuildSiteTests(TransactionTestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        (self.d / "glossary.csv").write_text("headword,definition_en,source\nch'val,horse,Dorrance 1935\n", encoding="utf-8")
        self.write(SAMPLES)

    def write(self, data):
        (self.d / "moilia.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def build(self):
        call_command("build_site", json=str(self.d / "moilia.json"), glossary=str(self.d / "glossary.csv"),
                     out=str(self.d / "docs"), stdout=StringIO())

    def test_builds_and_rebuilds_the_same_site(self):
        self.build()
        first = {p.name: p.read_bytes() for p in (self.d / "docs/site_data/s").glob("*.json")}
        self.assertEqual(sorted(first), ["1.json", "2.json"])                 # sample N in the file is id N
        self.assertTrue((self.d / "docs/index.html").exists())
        self.build()                                                          # again: no duplicates, same bytes
        self.assertEqual(Sample.objects.count(), 2)
        self.assertEqual(first, {p.name: p.read_bytes() for p in (self.d / "docs/site_data/s").glob("*.json")})

    def test_a_fix_changes_only_that_samples_file(self):
        self.build()
        before = {p.name: p.read_bytes() for p in (self.d / "docs/site_data/s").glob("*.json")}
        fixed = json.loads(json.dumps(SAMPLES)); fixed[1]["lines"][0]["fr"] = "Bonsoir le maitre."
        self.write(fixed); self.build()
        after = {p.name: p.read_bytes() for p in (self.d / "docs/site_data/s").glob("*.json")}
        self.assertEqual(before["1.json"], after["1.json"])
        self.assertNotEqual(before["2.json"], after["2.json"])

    def test_adding_a_sample_at_the_end_keeps_the_others(self):
        self.build()
        before = (self.d / "docs/site_data/s/1.json").read_bytes()
        self.write(SAMPLES + [{"title": "Nouveau", "lines": [{"fr": "Un nouveau."}]}]); self.build()
        self.assertEqual(before, (self.d / "docs/site_data/s/1.json").read_bytes())
        self.assertTrue((self.d / "docs/site_data/s/3.json").exists())

    def test_friendly_errors(self):
        (self.d / "moilia.json").write_text('[{"title": "x" "lines": []}]')
        with self.assertRaisesMessage(CommandError, "not valid JSON"):
            self.build()
        with self.assertRaisesMessage(CommandError, "Can't find"):
            call_command("build_site", json=str(self.d / "nope.json"), out=str(self.d / "o"), stdout=StringIO())


class TagNotesTests(BuildSiteTests):
    def build_with_tags(self, text=None):
        if text is not None:
            (self.d / "tags.json").write_text(text, encoding="utf-8")
        out = StringIO()
        call_command("build_site", json=str(self.d / "moilia.json"), glossary=str(self.d / "glossary.csv"),
                     tags=str(self.d / "tags.json"), out=str(self.d / "docs"), stdout=out)
        return out.getvalue()

    def test_descriptions_reach_the_site_and_typos_are_reported(self):
        log = self.build_with_tags(json.dumps({
            "_readme": "ignored", "Type": {"Conte": "A folktale.\nTold aloud.", "Chanson": ""},
            "Ville": {"Racola": "A village.", "Racolaa": "typo"}}, ensure_ascii=False))
        notes = json.loads((self.d / "docs/site_data/notes.json").read_text(encoding="utf-8"))
        self.assertEqual(notes["tags"]["Type"], {"Conte": {"text": "A folktale.\nTold aloud."}})   # empty ones dropped
        self.assertEqual(notes["tags"]["Ville"]["Racola"], {"text": "A village."})
        self.assertNotIn("_readme", notes)
        self.assertIn('"Ville: Racolaa" matches no sample', log)
        self.assertNotIn("Conte\" matches no sample", log)

    def test_no_tags_file_means_no_notes_and_stale_notes_are_removed(self):
        self.build_with_tags(json.dumps({"Type": {"Conte": "x"}}))
        self.assertTrue((self.d / "docs/site_data/notes.json").exists())
        (self.d / "tags.json").unlink()
        self.build_with_tags()
        self.assertFalse((self.d / "docs/site_data/notes.json").exists())

    def test_bad_tags_file_gives_a_plain_message(self):
        with self.assertRaisesMessage(CommandError, "not valid JSON"):
            self.build_with_tags('{"Type": {"Conte": "x" "Chanson": "y"}}')
        with self.assertRaisesMessage(CommandError, "should be text in quotes"):
            self.build_with_tags('{"Type": {"Conte": 5}}')


class CoordinateTests(TagNotesTests):
    def test_coordinates_in_tags_json_reach_the_map_data(self):
        self.build_with_tags(json.dumps({"Ville": {
            "Racola": {"text": "A village.", "coords": "38°01′57″N 90°45′24″W"},
            "Cahokia": {"coords": "38.5708, -90.1903"}}}, ensure_ascii=False))
        facets = json.loads((self.d / "docs/site_data/facets.json").read_text(encoding="utf-8"))
        places = {p["name"]: p for p in facets["places"]}
        self.assertAlmostEqual(places["Racola"]["lat"], 38.03250, places=4)
        self.assertAlmostEqual(places["Racola"]["lng"], -90.75667, places=4)
        self.assertEqual((places["Cahokia"]["lat"], places["Cahokia"]["lng"]), (38.5708, -90.1903))
        notes = json.loads((self.d / "docs/site_data/notes.json").read_text(encoding="utf-8"))
        self.assertEqual(notes["tags"]["Ville"], {"Racola": {"text": "A village."}})     # coordinates are not shown as text

    def test_places_without_coordinates_are_reported(self):
        log = self.build_with_tags(json.dumps({"Ville": {"Racola": {"coords": "38.0, -90.7"}}}))
        self.assertIn("Cahokia (1 sample)", log)
        self.assertNotIn("Racola (1", log)

    def test_unreadable_coordinates_name_the_place(self):
        with self.assertRaisesMessage(CommandError, '"Ville: Racola"'):
            self.build_with_tags(json.dumps({"Ville": {"Racola": {"coords": "near Old Mines"}}}))

    def test_site_ships_leaflet_for_the_map(self):
        self.build_with_tags(json.dumps({}))
        self.assertTrue((self.d / "docs/site_data/vendor/leaflet/leaflet.js").exists())


class BilingualNameTests(TagNotesTests):
    def test_names_in_both_languages_and_category_names_reach_the_site(self):
        self.build_with_tags(json.dumps({
            "_categories": {"Type": {"fr": "Genre", "en": "Kind"}, "Ville": "Place"},
            "Type": {"Conte": {"en": "Folktale", "text": "Told aloud.", "text_fr": "Raconté à voix haute."}},
            "Ville": {"Racola": {"en": "Racola (Old Mines)", "coords": "38.0, -90.7"}}}, ensure_ascii=False))
        n = json.loads((self.d / "docs/site_data/notes.json").read_text(encoding="utf-8"))
        self.assertEqual(n["categories"], {"Type": {"fr": "Genre", "en": "Kind"}, "Ville": {"en": "Place"}})
        self.assertEqual(n["tags"]["Type"]["Conte"], {"en": "Folktale", "text": "Told aloud.", "text_fr": "Raconté à voix haute."})
        self.assertEqual(n["tags"]["Ville"]["Racola"], {"en": "Racola (Old Mines)"})

    def test_a_category_name_nobody_uses_is_reported(self):
        log = self.build_with_tags(json.dumps({"_categories": {"Typo": {"en": "x"}}}))
        self.assertIn('_categories "Typo" matches no tag category', log)

    def test_unknown_keys_are_refused_with_the_allowed_list(self):
        with self.assertRaisesMessage(CommandError, 'allowed: "fr", "en", "text", "text_fr", "coords"'):
            self.build_with_tags(json.dumps({"Type": {"Conte": {"nom": "Conte"}}}))
