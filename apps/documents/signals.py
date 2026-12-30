"""Suppression du fichier avec son document.

Un signal plutôt que ``Model.delete()`` : la suppression en lot (``QuerySet.delete()``,
l'action de l'administration) ne passe pas par cette méthode.
"""

from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from apps.documents import files
from apps.documents.models import Document


@receiver(post_delete, sender=Document)
def delete_document_file(sender, instance, **kwargs):
    if instance.file:
        storage, name = instance.file.storage, instance.file.name
        transaction.on_commit(lambda: files.delete_file(storage, name))
