from django.test import TestCase

from corpus.importers import import_samples
from corpus.models import GlossaryEntry, GlossarySource, GlossaryVariant, Sample

DATA = [
    {"title": "P'tsit Jean", "title_en": "Little John",
     "tags": {"Stéte": ["Missouri"], "Ville": ["La Vieille Mine"], "Type": ["Conte"], "Year": ["1981"], "Speaker": ["A. Teller"]},
     "lines": [
         {"fr": "C'étaient ein p'tsit garçon qui s'app'lait Jean.", "en": "There was a little boy named John.", "br": True},
         {"fr": "I' montait sur ein ch'val blanc.", "en": "He rode a white horse."},
         {"fr": "Pis i' dzisait: dzire, c'est djob.", "en": "And he said: say, it's a job.", "br": True},
         {"fr": "Som'pson restait dans l'bois.", "en": "Samson lived in the woods.", "t": 12.5},
         {"fr": "Il avait eune fille.", "en": "He had a daughter."},
     ]},
    {"title": "La Guiannée", "tags": {"Stéte": ["Illinois"], "Ville": ["Cahokia"], "Type": ["Chanson"]},
     "lines": [{"fr": "Bonsoir le maître et la maîtresse.", "en": "Good evening master and mistress."}]},
]


class ApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        import_samples(DATA)
        src = GlossarySource.objects.create(name="Dorrance 1935")
        e = GlossaryEntry.objects.create(headword="ch'val", pos="n.", definition_en="horse", source=src)
        GlossaryVariant.objects.create(entry=e, text="chvâ")
        GlossaryEntry.objects.create(headword="ch'val", definition_en="a horse (guess)", origin="corpus")
        GlossaryEntry.objects.create(headword="som'pson", definition_en="Samson, a strong man (guess)", origin="corpus")

    def search(self, **p):
        r = self.client.get("/api/search", p)
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_loose_french_search(self):
        for q, want in [("petsit", "p'tsit"), ("cheval", "ch'val"), ("sompson", "Som'pson"), ("job", "djob"),
                        ("dire", "dzire"), ("une", "eune")]:
            with self.subTest(q=q):
                res = self.search(q=q)
                self.assertEqual(res["total"], 1)
                self.assertIn(want, " ".join(h["fr"] for h in res["results"][0]["hits"]))

    def test_exact_outranks_loose(self):
        h = self.search(q="p'tsit")["results"][0]["hits"][0]
        self.assertEqual(h["match"], "exact word (accents ignored)")
        self.assertEqual(self.search(q="petit")["results"][0]["hits"][0]["match"], "dropped vowel")

    def test_part_of_a_longer_word_ranks_below_spelling_matches(self):
        # "cheval" is inside "chevaliers", but the real hit (ch'val) must come first
        import_samples([{"title": "Chevaliers", "lines": [{"fr": "Chevaliers de la table ronde"}]}])
        res = self.search(q="cheval")
        self.assertEqual([r["title_fr"] for r in res["results"]], ["P'tsit Jean", "Chevaliers"])
        self.assertEqual(res["results"][1]["hits"][0]["match"], "part of a longer word")

    def test_titles_are_searchable_loosely(self):
        res = self.search(q="petit jean")
        self.assertEqual(res["results"][0]["title_fr"], "P'tsit Jean")

    def test_english_search_and_titles(self):
        res = self.search(q="horses", lang="en")
        self.assertEqual(res["total"], 1)
        self.assertEqual(res["results"][0]["title"], "Little John")          # English titles follow lang
        self.assertIn("ch'val", res["results"][0]["hits"][0]["fr"])           # French line shown beside it
        self.assertEqual(self.search(q="horses", lang="en", title_lang="fr")["results"][0]["title"], "P'tsit Jean")
        self.assertEqual(self.search(q="master", lang="en")["results"][0]["title"], "La Guiannée")   # no title_en: falls back

    def test_english_search_bridges_through_glossary(self):
        res = self.search(q="horse", lang="en")
        self.assertIn("ch'val", res["via_glossary"])

    def test_filters(self):
        self.assertEqual(self.search(tag="Type:Conte")["total"], 1)
        self.assertEqual(self.search(tag="Type:Conte", state="Illinois")["total"], 0)
        self.assertEqual(self.search(q="bonsoir", state="Illinois")["total"], 1)
        self.assertEqual(self.search()["total"], 2)

    def test_only_requested_data_is_returned(self):
        res = self.search(per_page=1)
        self.assertEqual(len(res["results"]), 1)
        self.assertEqual(res["pages"], 2)
        s = self.client.get(f"/api/samples/{res['results'][0]['id']}").json()
        self.assertNotIn("lines", s)                       # header carries no transcript
        sid = Sample.objects.get(title_fr="P'tsit Jean").pk
        g1 = self.client.get(f"/api/samples/{sid}/lines", {"group": 1}).json()
        self.assertEqual([l["position"] for l in g1["lines"]], [2, 3, 4])
        self.assertEqual((g1["prev"], g1["next"]), (0, None))
        around = self.client.get(f"/api/samples/{sid}/lines", {"position": 1}).json()
        self.assertEqual(around["group"], 0)

    def test_facets(self):
        f = self.client.get("/api/facets").json()
        self.assertEqual(f["sample_count"], 2)
        self.assertIn("Type", [c["name"] for c in f["categories"]])
        self.assertEqual({p["name"] for p in f["places"]}, {"La Vieille Mine", "Cahokia"})


class GlossaryTests(ApiTests):
    def test_search_never_lists_corpus_guesses(self):
        r = self.client.get("/api/glossary", {"q": "som'pson"}).json()
        self.assertEqual(r["total"], 0)

    def test_published_replaces_corpus_guess_everywhere(self):
        r = self.client.get("/api/glossary", {"q": "cheval"}).json()
        self.assertEqual([e["origin"] for e in r["entries"]], ["published"])
        u = self.client.get("/api/glossary/lookup", {"word": "ch'val"}).json()["units"][0]
        self.assertEqual([e["origin"] for e in u["entries"]], ["published"])

    def test_corpus_guess_shown_inline_only_when_nothing_better(self):
        u = self.client.get("/api/glossary/lookup", {"word": "som'pson"}).json()["units"][0]
        self.assertEqual([e["origin"] for e in u["entries"]], ["corpus"])

    def test_old_site_lookup_rules(self):
        GlossaryEntry.objects.create(headword="mais", definition_en="but")
        GlossaryEntry.objects.create(headword="maïs", definition_en="corn")
        self.assertEqual(self.client.get("/api/glossary/lookup", {"word": "mais"}).json()["units"][0]["entries"][0]["definition_en"], "but")
        GlossaryEntry.objects.create(headword="rôbeur", definition_en="robber")
        u = self.client.get("/api/glossary/lookup", {"word": "robeurs"}).json()["units"][0]
        self.assertEqual(u["match"], "accents and plural ignored")
        parts = self.client.get("/api/glossary/lookup", {"word": "d'avais"}).json()["units"]
        self.assertEqual([p["text"] for p in parts], ["d'", "avais"])
        self.assertEqual(parts[0]["entries"][0]["standard"], "de")

    def test_english_glossary_search(self):
        r = self.client.get("/api/glossary", {"q": "horse", "lang": "en"}).json()
        self.assertEqual(r["entries"][0]["headword"], "ch'val")
