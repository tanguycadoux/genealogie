"""Modèles du domaine : personnes, unions et filiations.

Un lien familial passe toujours par une union : un enfant est rattaché à une
union (filiation), et une union réunit jusqu'à deux partenaires. Un parent
inconnu est un partenaire vide ; un enfant sans parent connu n'a simplement
aucune filiation.

Les requêtes de parenté (parents, fratrie, ascendants…) ne sont pas ici : elles
appartiennent à la couche `services` (voir docs/architecture.md).
"""

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q


class Person(models.Model):
    """Une personne de l'arbre.

    Les dates et lieux (naissance, décès…) seront portés par des événements,
    pas par la personne elle-même.
    """

    class Sex(models.TextChoices):
        # Les valeurs reprennent celles du GEDCOM (`SEX M/F/X/U`).
        MALE = "M", "Masculin"
        FEMALE = "F", "Féminin"
        OTHER = "X", "Autre"
        UNKNOWN = "U", "Inconnu"

    surname = models.CharField(
        "nom de famille",
        max_length=200,
        blank=True,
        help_text="Nom de naissance.",
    )
    given_names = models.CharField("prénoms", max_length=200, blank=True)
    sex = models.CharField("sexe", max_length=1, choices=Sex, default=Sex.UNKNOWN)
    notes = models.TextField("notes", blank=True)
    gedcom_id = models.CharField(
        "identifiant GEDCOM",
        max_length=100,
        blank=True,
        help_text="Identifiant de la personne dans le fichier GEDCOM importé (ex. « @I1@ »).",
    )

    class Meta:
        verbose_name = "personne"
        verbose_name_plural = "personnes"
        ordering = ["surname", "given_names", "pk"]
        indexes = [
            models.Index(fields=["surname", "given_names"], name="person_name_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["gedcom_id"],
                condition=~Q(gedcom_id=""),
                name="person_unique_gedcom_id",
                violation_error_message="Une personne porte déjà cet identifiant GEDCOM.",
            ),
        ]

    def __str__(self):
        name = " ".join(part for part in (self.given_names, self.surname.upper()) if part)
        return name or "(sans nom)"


class Union(models.Model):
    """Une union entre deux partenaires, dont chacun peut être inconnu.

    Une personne peut appartenir à plusieurs unions (remariages) : les enfants
    de chacune sont alors demi-frères et sœurs des enfants des autres.
    """

    class Kind(models.TextChoices):
        MARRIAGE = "marriage", "Mariage"
        CIVIL_PARTNERSHIP = "civil_partnership", "PACS"
        COHABITATION = "cohabitation", "Union libre"
        OTHER = "other", "Autre"
        UNKNOWN = "unknown", "Inconnu"

    # SET_NULL : supprimer une personne ne supprime pas ses unions. Le partenaire
    # devient inconnu et les enfants de l'union restent frères et sœurs.
    partner1 = models.ForeignKey(
        Person,
        verbose_name="partenaire 1",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="unions_as_partner1",
    )
    partner2 = models.ForeignKey(
        Person,
        verbose_name="partenaire 2",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="unions_as_partner2",
    )
    kind = models.CharField("type", max_length=20, choices=Kind, default=Kind.UNKNOWN)
    notes = models.TextField("notes", blank=True)
    gedcom_id = models.CharField(
        "identifiant GEDCOM",
        max_length=100,
        blank=True,
        help_text="Identifiant de la famille dans le fichier GEDCOM importé (ex. « @F1@ »).",
    )

    class Meta:
        verbose_name = "union"
        verbose_name_plural = "unions"
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                # Un partenaire inconnu (NULL) ne viole pas la contrainte.
                condition=~Q(partner1=F("partner2")),
                name="union_partners_distinct",
                violation_error_message="Une personne ne peut pas être sa propre partenaire.",
            ),
            models.UniqueConstraint(
                fields=["gedcom_id"],
                condition=~Q(gedcom_id=""),
                name="union_unique_gedcom_id",
                violation_error_message="Une union porte déjà cet identifiant GEDCOM.",
            ),
        ]

    def __str__(self):
        partners = (self.partner1, self.partner2)
        return " & ".join(str(p) if p else "?" for p in partners)

    def clean(self):
        """Refuse qu'un enfant de l'union en soit aussi partenaire."""
        super().clean()
        if self.pk is None:
            return
        partner_ids = [pid for pid in (self.partner1_id, self.partner2_id) if pid]
        if partner_ids and self.filiations.filter(child_id__in=partner_ids).exists():
            raise ValidationError(
                "Un enfant de cette union ne peut pas en être partenaire.",
                code="partner_is_child",
            )


class Filiation(models.Model):
    """Le rattachement d'un enfant à l'union dont il est issu.

    Un enfant peut avoir plusieurs filiations (par exemple biologique et
    adoptive), mais une seule par union.
    """

    class Kind(models.TextChoices):
        # Correspond au `PEDI` du GEDCOM (birth, adopted, foster).
        BIOLOGICAL = "biological", "Biologique"
        ADOPTED = "adopted", "Adoptive"
        FOSTER = "foster", "D'accueil"
        OTHER = "other", "Autre"
        UNKNOWN = "unknown", "Inconnue"

    # CASCADE : une filiation n'est qu'un lien. Supprimer l'enfant ou l'union
    # supprime le lien, jamais une autre personne.
    child = models.ForeignKey(
        Person,
        verbose_name="enfant",
        on_delete=models.CASCADE,
        related_name="filiations",
    )
    union = models.ForeignKey(
        Union,
        verbose_name="union",
        on_delete=models.CASCADE,
        related_name="filiations",
    )
    # Biologique par défaut, comme en GEDCOM quand `PEDI` est absent.
    kind = models.CharField("type", max_length=20, choices=Kind, default=Kind.BIOLOGICAL)

    class Meta:
        verbose_name = "filiation"
        verbose_name_plural = "filiations"
        ordering = ["union", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["child", "union"],
                name="filiation_unique_child_union",
                violation_error_message="Cet enfant est déjà rattaché à cette union.",
            ),
        ]

    def __str__(self):
        return f"{self.child}, enfant de {self.union}"

    def clean(self):
        """Refuse qu'un enfant soit partenaire de l'union dont il est issu."""
        super().clean()
        if self.child_id is None or self.union_id is None:
            return
        if self.child_id in (self.union.partner1_id, self.union.partner2_id):
            raise ValidationError(
                {"child": "Un enfant ne peut pas être partenaire de l'union dont il est issu."},
                code="child_is_partner",
            )
