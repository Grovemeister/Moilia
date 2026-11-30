from django.test import SimpleTestCase

from corpus import normalize as N

# pairs the site must treat as the same word, with the loosest level that has to join them
SAME = [
    ("p'tsit", "petsit", "k2"),       # from the project owner's list
    ("p'tsit", "petit", "k2"),
    ("p'tsite", "petite", "k2"),
    ("p'tsites", "petites", "k2"),
    ("ch'val", "cheval", "k2"),
    ("somp'son", "sompson", "k1"),
    ("djob", "job", "k1"),
    ("dzire", "dire", "k1"),
    ("dzifférence", "différence", "k1"),
    ("eune", "une", "k1"),
    ("ein", "un", "k1"),
    ("fouès", "fois", "k1"),
    ("vouèsins", "voisins", "k1"),
    ("histouère", "histoire", "k2"),
    ("avouère", "avoir", "k2"),
    ("ch'val", "chaval", "k3"),
]
DIFFERENT = [("cheval", "chevre"), ("petit", "pitie"), ("mais", "mon"), ("dire", "dore")]
KEY = {"k1": N.rule_key, "k2": N.elision_key, "k3": N.consonant_key}


class KeyTests(SimpleTestCase):
    def test_same(self):
        for a, b, level in SAME:
            with self.subTest(a=a, b=b, level=level):
                self.assertEqual(KEY[level](a), KEY[level](b))

    def test_different(self):
        for a, b in DIFFERENT:
            with self.subTest(a=a, b=b):
                self.assertNotEqual(N.elision_key(a), N.elision_key(b))

    def test_curly_apostrophe(self):
        self.assertEqual(N.rule_key("p’tsit"), N.rule_key("p'tsit"))

    def test_leading_clitics_are_peeled(self):
        self.assertIn("p'tsit", N.word_forms("l'p'tsit"))
        self.assertIn("m'aouère", N.word_forms("d'm'aouère"))

    def test_short_words_keep_their_own_key(self):
        self.assertEqual(N.elision_key("de"), "de")        # too short to drop the e
        self.assertIsNone(N.consonant_key("job"))           # < 3 consonants: no consonant tier

    def test_english_stems(self):
        self.assertEqual(N.en_stem("horses"), N.en_stem("horse"))
        self.assertEqual(N.en_stem("little"), N.en_stem("littles"))
