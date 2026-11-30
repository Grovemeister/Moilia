from django.contrib import admin

from .models import (GlossaryEntry, GlossarySource, GlossaryVariant, Line, Place, Sample, Speaker, Tag,
                     TagCategory)


class LineInline(admin.TabularInline):
    model = Line
    extra = 0
    fields = ("position", "fr", "en", "speaker", "t_seconds", "para_break")
    autocomplete_fields = ("speaker",)


@admin.register(Sample)
class SampleAdmin(admin.ModelAdmin):
    list_display = ("title_fr", "title_en", "place")
    list_filter = ("place__state", "place", "tags")
    search_fields = ("title_fr", "title_en")
    filter_horizontal = ("tags", "speakers")
    inlines = [LineInline]


@admin.register(Place)
class PlaceAdmin(admin.ModelAdmin):
    list_display = ("name", "state", "lat", "lng")
    list_editable = ("lat", "lng")


@admin.register(Speaker)
class SpeakerAdmin(admin.ModelAdmin):
    search_fields = ("name",)


class TagInline(admin.TabularInline):
    model = Tag
    extra = 1


@admin.register(TagCategory)
class TagCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "order")
    inlines = [TagInline]


class VariantInline(admin.TabularInline):
    model = GlossaryVariant
    extra = 1


@admin.register(GlossaryEntry)
class GlossaryEntryAdmin(admin.ModelAdmin):
    list_display = ("headword", "pos", "standard", "origin", "source", "proofread")
    list_filter = ("origin", "source", "proofread")
    search_fields = ("headword", "headword_norm", "definition_en", "definition_fr")
    inlines = [VariantInline]


@admin.register(GlossarySource)
class GlossarySourceAdmin(admin.ModelAdmin):
    list_display = ("name", "author", "year", "rank")
    list_editable = ("rank",)
