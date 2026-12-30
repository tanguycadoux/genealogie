"""Ce qui suit un document : sa vignette à l'enregistrement, ses fichiers à la suppression.

Des signaux plutôt que ``Model.delete()`` : la suppression en lot (``QuerySet.delete()``,
l'action de l'administration) ne passe pas par cette méthode.
"""

from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.documents import files, thumbnails
from apps.documents.models import Document


@receiver(post_save, sender=Document)
def generate_document_thumbnail(sender, instance, raw, **kwargs):
    if raw:  # loaddata : les fichiers ne sont pas forcément là
        return

    def generate_if_missing():
        # Un fichier nouveau ou remplacé a un nouveau nom : sa vignette manque.
        if instance.file and not thumbnails.exists(instance):
            thumbnails.generate(instance)

    transaction.on_commit(generate_if_missing)


@receiver(post_delete, sender=Document)
def delete_document_file(sender, instance, **kwargs):
    if instance.file:
        storage, name = instance.file.storage, instance.file.name
        transaction.on_commit(lambda: files.delete_file(storage, name))
