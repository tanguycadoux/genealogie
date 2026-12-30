"""Les documents : scans d'actes, photos, courriers… (M9), et leurs liens avec l'arbre.

Un document est **un seul fichier**, un PDF (complet) ou une image. Ses liens avec les
personnes (:class:`DocumentPerson`) et ce qu'il prouve (:class:`Evidence`) sont ici, et non
dans le domaine, qui ignore ses extensions.
"""

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import F

from apps.documents import files
from apps.genealogy.fields import GenealogicalDateField
from apps.genealogy.models import Citation, Event, Person, Source, Union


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
    # Illustration sans valeur de preuve (une photo de mariage) ; les preuves sont des
    # citations (Evidence).
    events = models.ManyToManyField(
        Event, verbose_name="événements illustrés", blank=True, related_name="documents"
    )
    unions = models.ManyToManyField(
        Union, verbose_name="unions illustrées", blank=True, related_name="documents"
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

    @property
    def is_pdf(self) -> bool:
        return self.file.name.lower().endswith(".pdf") if self.file else False

    def clean(self):
        """Les preuves d'un document citent sa source : on ne peut pas en changer sous elles,
        ni remplacer un PDF dont des preuves désignent une page par une image."""
        super().clean()
        if self.pk is None:
            return
        if self.evidences.exclude(citation__source_id=self.source_id).exists():
            raise ValidationError({"source": "Des preuves de ce document citent une autre source."})
        # Un nouveau fichier n'a pas encore son nom définitif : on regarde son contenu.
        new_file = self.file and not self.file._committed
        is_pdf = files.detect_extension(self.file) == "pdf" if new_file else self.is_pdf
        if not is_pdf and self.evidences.filter(page__isnull=False).exists():
            raise ValidationError(
                {"file": "Des preuves désignent une page : le fichier doit rester un PDF."}
            )


class DocumentPerson(models.Model):
    """Une personne qui figure sur un document, avec son rôle."""

    class Role(models.TextChoices):
        SUBJECT = "subject", "Sujet"
        SPOUSE = "spouse", "Conjoint"
        PARENT = "parent", "Parent"
        CHILD = "child", "Enfant"
        WITNESS = "witness", "Témoin"
        MENTIONED = "mentioned", "Mentionné"

    document = models.ForeignKey(
        Document, verbose_name="document", on_delete=models.CASCADE, related_name="person_links"
    )
    person = models.ForeignKey(
        Person, verbose_name="personne", on_delete=models.CASCADE, related_name="document_links"
    )
    role = models.CharField("rôle", max_length=20, choices=Role, default=Role.MENTIONED)

    class Meta:
        verbose_name = "personne du document"
        verbose_name_plural = "personnes du document"
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["document", "person", "role"],
                name="documentperson_unique_role",
                violation_error_message="Cette personne a déjà ce rôle sur ce document.",
            ),
        ]

    def __str__(self):
        return f"{self.person} ({self.get_role_display().lower()})"


class Evidence(models.Model):
    """« Ce document, page N, prouve ceci » : le document et la page d'une citation.

    Le sujet prouvé (événement, union ou personne) et la confiance sont ceux de la
    citation. Une citation a un document au plus ; un document appuie autant de citations
    qu'il faut. Supprimer le document (ou ce lien) garde la citation.
    """

    document = models.ForeignKey(
        Document, verbose_name="document", on_delete=models.CASCADE, related_name="evidences"
    )
    citation = models.OneToOneField(
        Citation, verbose_name="citation", on_delete=models.CASCADE, related_name="evidence"
    )
    page = models.PositiveIntegerField(
        "page du PDF", null=True, blank=True, help_text="Page du fichier, à partir de 1."
    )

    class Meta:
        verbose_name = "preuve"
        verbose_name_plural = "preuves"
        ordering = ["page", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(page__isnull=True) | models.Q(page__gte=1),
                name="evidence_page_positive",
                violation_error_message="Les pages se comptent à partir de 1.",
            ),
        ]

    def __str__(self):
        page = f", page {self.page}" if self.page else ""
        return f"{self.document}{page}"

    def clean(self):
        super().clean()
        if self.document_id is None:
            return
        if self.page is not None and not self.document.is_pdf:
            raise ValidationError({"page": "Seul un PDF a des pages."})
        if self.citation_id is not None and self.citation.source_id != self.document.source_id:
            raise ValidationError(
                {"citation": "La citation et le document n'ont pas la même source."}
            )
