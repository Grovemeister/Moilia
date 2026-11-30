from django.db import models

from . import normalize as N


class Place(models.Model):
    name = models.CharField(max_length=200)
    state = models.CharField(max_length=100)
    lat = models.FloatField(null=True, blank=True)
    lng = models.FloatField(null=True, blank=True)

    class Meta:
        unique_together = ("name", "state")
        ordering = ["state", "name"]

    def __str__(self):
        return f"{self.name}, {self.state}"


class Speaker(models.Model):
    name = models.CharField(max_length=200, unique=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class TagCategory(models.Model):
    """Tag categories are rows, not code: add 'Folklore Motif', 'Dialect feature', ... in the admin."""
    name = models.CharField(max_length=100, unique=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "name"]
        verbose_name_plural = "tag categories"

    def __str__(self):
        return self.name


class Tag(models.Model):
    category = models.ForeignKey(TagCategory, on_delete=models.CASCADE, related_name="tags")
    value = models.CharField(max_length=200)

    class Meta:
        unique_together = ("category", "value")
        ordering = ["category__order", "category__name", "value"]

    def __str__(self):
        return f"{self.category.name}: {self.value}"


class Sample(models.Model):
    title_fr = models.CharField(max_length=300)
    title_en = models.CharField(max_length=300, blank=True)
    video_url = models.URLField(blank=True)
    notes = models.TextField(blank=True)
    place = models.ForeignKey(Place, null=True, blank=True, on_delete=models.SET_NULL, related_name="samples")
    speakers = models.ManyToManyField(Speaker, blank=True, related_name="samples")
    tags = models.ManyToManyField(Tag, blank=True, related_name="samples")
    # search keys for titles, tags, place and speakers (rebuilt automatically, see signals.py)
    meta_fold = models.TextField(blank=True, editable=False)
    meta_k0 = models.TextField(blank=True, editable=False)
    meta_en_k0 = models.TextField(blank=True, editable=False)
    meta_en_k = models.TextField(blank=True, editable=False)
    meta_k1 = models.TextField(blank=True, editable=False)
    meta_k2 = models.TextField(blank=True, editable=False)
    meta_k3 = models.TextField(blank=True, editable=False)

    class Meta:
        ordering = ["title_fr"]

    def __str__(self):
        return self.title_fr

    def title(self, lang="fr"):
        a, b = (self.title_en, self.title_fr) if lang == "en" else (self.title_fr, self.title_en)
        return a or b

    def refresh_meta(self):
        if not self.pk:
            return
        extra = []
        if self.place_id:
            extra += [self.place.name, self.place.state]
        extra += list(self.tags.values_list("value", flat=True))
        extra += list(self.speakers.values_list("name", flat=True))
        fr_text = " | ".join(p for p in [self.title_fr] + extra if p)
        all_text = " | ".join(p for p in [self.title_fr, self.title_en] + extra if p)
        _, k0, k1, k2, k3 = N.index_keys(fr_text)      # French keys never include the English title
        f, e0, ek = N.en_index(all_text)
        Sample.objects.filter(pk=self.pk).update(meta_fold=f, meta_k0=k0, meta_k1=k1, meta_k2=k2, meta_k3=k3,
                                                 meta_en_k0=e0, meta_en_k=ek)


class Line(models.Model):
    sample = models.ForeignKey(Sample, on_delete=models.CASCADE, related_name="lines")
    position = models.PositiveIntegerField(help_text="0, 1, 2 ... order within the sample")
    fr = models.TextField(blank=True)
    en = models.TextField(blank=True)
    speaker = models.ForeignKey(Speaker, null=True, blank=True, on_delete=models.SET_NULL, related_name="lines")
    t_seconds = models.FloatField(null=True, blank=True, help_text="start time in the recording")
    para_break = models.BooleanField(default=False, help_text="a new paragraph / segment starts here")
    fr_fold = models.TextField(blank=True, editable=False)
    fr_k0 = models.TextField(blank=True, editable=False)
    fr_k1 = models.TextField(blank=True, editable=False)
    fr_k2 = models.TextField(blank=True, editable=False)
    fr_k3 = models.TextField(blank=True, editable=False)
    en_fold = models.TextField(blank=True, editable=False)
    en_k0 = models.TextField(blank=True, editable=False)
    en_k = models.TextField(blank=True, editable=False)

    class Meta:
        ordering = ["sample", "position"]
        indexes = [models.Index(fields=["sample", "position"])]

    def compute_keys(self):
        self.fr_fold, self.fr_k0, self.fr_k1, self.fr_k2, self.fr_k3 = N.index_keys(self.fr)
        self.en_fold, self.en_k0, self.en_k = N.en_index(self.en)

    def save(self, *args, **kw):
        self.compute_keys()
        super().save(*args, **kw)

    def __str__(self):
        return f"{self.sample_id}:{self.position}"


class GlossarySource(models.Model):
    name = models.CharField(max_length=300, unique=True, help_text="short citation, e.g. 'Dorrance 1935'")
    author = models.CharField(max_length=200, blank=True)
    title = models.CharField(max_length=300, blank=True)
    year = models.PositiveIntegerField(null=True, blank=True)
    rank = models.PositiveIntegerField(default=50, help_text="lower = more reputable; decides which source is shown first")

    class Meta:
        ordering = ["rank", "name"]

    def __str__(self):
        return self.name


class GlossaryEntry(models.Model):
    OFFICIAL, PUBLISHED, CORPUS = "official", "published", "corpus"
    ORIGINS = [(OFFICIAL, "Community dictionary (verified)"), (PUBLISHED, "Published researcher"),
               (CORPUS, "Moilia editors' gloss (unverified)")]
    ORDER = {OFFICIAL: 0, PUBLISHED: 1, CORPUS: 2}

    headword = models.CharField(max_length=200)
    headword_norm = models.CharField(max_length=200, editable=False)
    standard = models.CharField(max_length=200, blank=True, help_text="the full form it stands for: p'tsit > petit")
    pos = models.CharField(max_length=40, blank=True)
    definition_en = models.TextField(blank=True)
    definition_fr = models.TextField(blank=True)
    example_fr = models.TextField(blank=True)
    example_en = models.TextField(blank=True)
    source = models.ForeignKey(GlossarySource, null=True, blank=True, on_delete=models.SET_NULL, related_name="entries")
    locator = models.CharField(max_length=100, blank=True, help_text="page or section in the source")
    origin = models.CharField(max_length=10, choices=ORIGINS, default=PUBLISHED)
    proofread = models.BooleanField(default=False, help_text="checked against the page / scan")
    notes = models.TextField(blank=True)
    def_k = models.TextField(blank=True, editable=False)

    class Meta:
        ordering = ["headword_norm"]
        verbose_name_plural = "glossary entries"

    def __str__(self):
        return self.headword

    def save(self, *args, **kw):
        self.headword_norm = N.fold(self.headword).strip()
        self.def_k = N.en_index(self.definition_en)[2]
        super().save(*args, **kw)

    def rebuild_forms(self):
        self.forms.all().delete()
        texts = [(self.headword, "headword")] + [(v.text, "variant") for v in self.variants.all()]
        if self.standard:
            texts.append((self.standard, "standard"))
        out = []
        for text, kind in texts:
            k1, k2 = N.phrase_keys(text)
            out.append(GlossaryForm(entry=self, text=text, kind=kind, exact=N.exact(text),
                                    fold=N.fold(text).strip(), k1=k1, k2=k2))
        GlossaryForm.objects.bulk_create(out)


class GlossaryVariant(models.Model):
    entry = models.ForeignKey(GlossaryEntry, on_delete=models.CASCADE, related_name="variants")
    text = models.CharField(max_length=200)

    def __str__(self):
        return self.text


class GlossaryForm(models.Model):
    """One searchable spelling of an entry (headword, variant or standard form) with its keys. Rebuilt automatically."""
    entry = models.ForeignKey(GlossaryEntry, on_delete=models.CASCADE, related_name="forms")
    text = models.CharField(max_length=200)
    kind = models.CharField(max_length=10)
    exact = models.CharField(max_length=200, db_index=True)
    fold = models.CharField(max_length=200, db_index=True)
    k1 = models.CharField(max_length=200, db_index=True)
    k2 = models.CharField(max_length=200, db_index=True)
