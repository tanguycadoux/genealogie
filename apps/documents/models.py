"""Les documents : scans d'actes, photos, courriers… (M9).

Un document est **un seul fichier**, un PDF (complet) ou une image. Ses liens avec les
personnes et ce qu'il prouve viennent avec #21.
"""

from django.db import models, transaction
from django.db.models import F

from apps.documents import files
from apps.genealogy.fields import GenealogicalDateField
from apps.genealogy.models import Source


class Document(models.Model):
    class Kind(models.TextChoices):
        CIVIL_RECORD = "civil_record", "Acte d'état civil"
        PARISH_RECORD = "parish_record", "Acte paroissial"
        CENSUS = "census", "Recensement"
        PHOTO = "photo", "Photo"
        LETTER = "letter", "Courrier"
        OTHER = "other", "Autre"

    file = models.FileField(
        "fichier",
        upload_to=files.upload_to,
        max_length=255,
        validators=[files.validate_file],
        help_text="PDF, JPEG, PNG ou WebP.",
    )
    title = models.CharField("titre", max_length=255)
    kind = models.CharField("type", max_length=20, choices=Kind, default=Kind.OTHER)
    date = GenealogicalDateField(
        "date",
        blank=True,
        min_field="date_min",
        max_field="date_max",
        sort_field="date_sort",
        help_text="Par exemple « 12/03/1901 », « v. 1850 » ou « 1900-1909 ».",
    )
    date_min = models.DateField(null=True, editable=False)
    date_max = models.DateField(null=True, editable=False)
    date_sort = models.IntegerField(null=True, editable=False, db_index=True)
    description = models.TextField("description", blank=True)
    transcription = models.TextField("transcription", blank=True)
    source = models.ForeignKey(
        Source,
        verbose_name="source",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documents",
        help_text="La source dont ce fichier est le support (un registre, par exemple).",
    )

    class Meta:
        verbose_name = "document"
        verbose_name_plural = "documents"
        ordering = [F("date_sort").asc(nulls_last=True), "title", "pk"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        previous = None
        update_fields = kwargs.get("update_fields")
        if self.pk and (update_fields is None or "file" in update_fields):
            previous = Document.objects.filter(pk=self.pk).values_list("file", flat=True).first()
        super().save(*args, **kwargs)
        # Fichier remplacé : l'ancien est supprimé, une fois la transaction validée.
        if previous and previous != self.file.name:
            storage = self.file.storage
            transaction.on_commit(lambda: files.delete_file(storage, previous))
