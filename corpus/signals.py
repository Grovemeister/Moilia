from django.db.models.signals import m2m_changed, post_delete, post_save
from django.dispatch import receiver

from .models import GlossaryEntry, GlossaryVariant, Place, Sample


@receiver(post_save, sender=Sample)
def sample_saved(sender, instance, **kw):
    instance.refresh_meta()


@receiver(post_save, sender=Place)
def place_saved(sender, instance, **kw):
    for s in instance.samples.all():
        s.refresh_meta()


@receiver(m2m_changed, sender=Sample.tags.through)
@receiver(m2m_changed, sender=Sample.speakers.through)
def sample_m2m(sender, instance, action, reverse, pk_set, **kw):
    if action not in ("post_add", "post_remove", "post_clear"):
        return
    if isinstance(instance, Sample):
        instance.refresh_meta()
    elif pk_set:
        for s in Sample.objects.filter(pk__in=pk_set):
            s.refresh_meta()


@receiver(post_save, sender=GlossaryEntry)
def entry_saved(sender, instance, **kw):
    instance.rebuild_forms()


@receiver(post_save, sender=GlossaryVariant)
@receiver(post_delete, sender=GlossaryVariant)
def variant_changed(sender, instance, **kw):
    if GlossaryEntry.objects.filter(pk=instance.entry_id).exists():
        instance.entry.rebuild_forms()
