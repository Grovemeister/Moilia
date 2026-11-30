"""
Spelling keys for Missouri French, so that p'tsit = petsit, ch'val = cheval, djob = job.

Every word gets up to three keys, from strict to loose.  The same functions index the text
(when a Line is saved) and normalise the search box, so the two always agree.

  fold    accents removed, lowercase           (the substring match the old site used)
  k1      "spelling"   apostrophes dropped, dialect digraphs mapped (dz>d, dj>j, ts>t, ouè>oi),
                       a few word-level equivalents (eune>une, ein>un, pis>puis), plural s/x dropped
  k2      "elision"    k1 with every 'e' removed, so a dropped vowel (p'tsit) equals the full word (petit)
  k3      "consonants" k1 with vowels removed (last resort, only for >= 3 consonants)

Leading clitics (l' d' c' qu' ...) are also indexed as a separate form, so l'p'tsit is found by p'tsit.
"""
import re
import unicodedata

APOS = "’‘ʼ`"
TOKEN = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)*")
CLITIC = re.compile(r"^(?:qu|jusqu|lorsqu|puisqu|[jcldnsmti])'")
VOWELS = set("aeiouy")
DIGRAPHS = (("dz", "d"), ("dj", "j"), ("ts", "t"), ("oiy", "oy"))
WORD_EQUIV = {"eune": "une", "ein": "un", "pis": "puis"}
SHORT_ACCENT_MIN = 5   # glossary rule from the old site: words shorter than this must match accents exactly


def norm_apos(s):
    for a in APOS:
        s = s.replace(a, "'")
    return s


def fold(s):
    s = unicodedata.normalize("NFD", norm_apos(str(s)))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return s.replace("œ", "oe").replace("æ", "ae")


def exact(s):
    """Accent-sensitive comparison form (used by the glossary for short words)."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", norm_apos(str(s))).lower()).strip()


def letters(s):
    return sum(c.isalpha() for c in s)


def tokens(text):
    return TOKEN.findall(norm_apos(unicodedata.normalize("NFC", str(text))).lower())


def word_forms(tok):
    """The token itself, then the token with leading clitics peeled off (up to two)."""
    forms, t = [tok], tok
    for _ in range(2):
        m = CLITIC.match(t)
        if m and len(t) > m.end():
            t = t[m.end():]
            forms.append(t)
        else:
            break
    return forms


def rule_key(tok):
    t = unicodedata.normalize("NFC", norm_apos(tok).lower())
    t = re.sub("ou[èéê]", "oi", t)          # fouès > fois, vouèsin > voisin (must run before accents go)
    t = fold(t).replace("'", "")
    for a, b in DIGRAPHS:
        t = t.replace(a, b)
    t = WORD_EQUIV.get(t, t)
    if len(t) >= 5 and t[-1] in "sx":
        t = t[:-1]
    return t


def elision_key(tok):
    r = rule_key(tok)
    return r.replace("e", "") if len(r) >= 4 else r


def consonant_key(tok):
    s = "".join(c for c in rule_key(tok) if c not in VOWELS)
    return s if len(s) >= 3 else None


def _pack(keys):
    return " " + " ".join(dict.fromkeys(k for k in keys if k)) + " "


def index_keys(text):
    """(fold, k0, k1, k2, k3) for a stored French text. k0 = accent-folded words, k1-k3 as above;
    each is a space-padded word list so a whole-word test is just `" word " in keys`."""
    k0, k1, k2, k3 = [], [], [], []
    for tok in tokens(text):
        for f in word_forms(tok):
            k0.append(fold(f)); k1.append(rule_key(f)); k2.append(elision_key(f)); k3.append(consonant_key(f))
    return fold(text), _pack(k0), _pack(k1), _pack(k2), _pack(k3)


def phrase_keys(text):
    """Space-joined whole-phrase keys, for matching glossary headwords that have several words."""
    ts = tokens(text)
    return (" ".join(rule_key(t) for t in ts), " ".join(elision_key(t) for t in ts))


# ---- English (light stemmer: enough for plurals, -ed, -ing, final -e)
EN_TOKEN = re.compile(r"[^\W\d_]+")


def en_stem(w):
    w = fold(w)
    for suf, rep in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)] + rep
            break
    return w[:-1] if len(w) > 3 and w.endswith("e") else w


def en_tokens(text):
    return [t for t in EN_TOKEN.findall(str(text)) if len(t) >= 2]


def en_index(text):
    """(fold, whole words, stems) for English text."""
    toks = en_tokens(text)
    return fold(text), _pack(fold(t) for t in toks), _pack(en_stem(t) for t in toks)
