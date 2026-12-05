"""Stockage en base des dates généalogiques (voir :mod:`apps.genealogy.dates`).

:class:`GenealogicalDateField` stocke une :class:`~apps.genealogy.dates.GenealogicalDate`
dans une colonne texte, sous sa forme GEDCOM (``ABT 1850``, ``BET 1820 AND 1825``,
``(texte non interprété)``) : lisible, stable, sans perte, et déjà nécessaire pour
l'import GEDCOM.

Pour trier et filtrer par période en base, le champ peut tenir à jour trois colonnes
déclarées à côté de lui dans le modèle (même principe que ``width_field`` et
``height_field`` d'``ImageField``)::

    class Event(models.Model):
        date = GenealogicalDateField(
            blank=True, min_field="date_min", max_field="date_max", sort_field="date_sort"
        )
        date_min = models.DateField(null=True, editable=False)
        date_max = models.DateField(null=True, editable=False)
        date_sort = models.IntegerField(null=True, editable=False, db_index=True)

        class Meta:
            ordering = [F("date_sort").asc(nulls_last=True)]

    Event.objects.filter(Event._meta.get_field("date").overlap_q(start, end))

Les colonnes dérivées sont recalculées à chaque affectation de la date sur une instance
(``event.date = …``, création, lecture depuis la base). Elles ne le sont **pas** par
``QuerySet.update()`` ni ``bulk_update()`` : passer par les instances, ou les calculer
soi-même avec ``min_date``, ``max_date`` et ``sort_key``. Avec ``save(update_fields=…)``,
inclure les colonnes dérivées.
"""

from __future__ import annotations

from datetime import date

from django import forms
from django.core import checks, exceptions
from django.core.exceptions import FieldDoesNotExist
from django.db import models
from django.db.models.query_utils import DeferredAttribute

from apps.genealogy.dates import (
    GenealogicalDate,
    InvalidDateError,
    parse_gedcom_date,
    parse_input,
)

DEFAULT_MAX_LENGTH = 255


def _coerce(value: object) -> GenealogicalDate | None:
    """Convertit une valeur Python en date généalogique ; lève :class:`InvalidDateError`."""
    if value is None or isinstance(value, GenealogicalDate):
        return value
    if isinstance(value, str):
        return parse_input(value) if value.strip() else None
    raise InvalidDateError(f"Valeur de date inattendue : {value!r}.")


class GenealogicalDateFormField(forms.CharField):
    """Champ de formulaire : saisie en français (ou GEDCOM), affichage en français.

    Une date non interprétée s'affiche entre parenthèses, ``(texte)``, pour pouvoir être
    renvoyée telle quelle.
    """

    def __init__(self, *, max_length=None, **kwargs):
        # La longueur est vérifiée par le champ de modèle, sur la forme stockée.
        super().__init__(**kwargs)

    def prepare_value(self, value):
        if isinstance(value, GenealogicalDate):
            return str(value) if value.is_interpreted else value.to_gedcom()
        return value

    def to_python(self, value):
        if isinstance(value, GenealogicalDate):
            return value
        value = super().to_python(value)
        if value in self.empty_values:
            return None
        try:
            return parse_input(value)
        except InvalidDateError as error:
            raise exceptions.ValidationError(str(error), code="invalid") from None


class GenealogicalDateDescriptor(DeferredAttribute):
    """Convertit la valeur affectée et tient à jour les colonnes dérivées."""

    def __set__(self, instance, value):
        instance.__dict__[self.field.attname] = _coerce(value)
        self.field.update_derived_fields(instance)


class GenealogicalDateField(models.CharField):
    """Date généalogique stockée sous forme GEDCOM, avec colonnes dérivées facultatives.

    - ``min_field`` : nom d'un ``DateField(null=True)`` qui reçoit ``min_date`` ;
    - ``max_field`` : nom d'un ``DateField(null=True)`` qui reçoit ``max_date`` ;
    - ``sort_field`` : nom d'un ``IntegerField(null=True)`` qui reçoit ``sort_key``.

    Une date vide vaut ``None`` en Python et ``""`` en base (``NULL`` si ``null=True``).
    """

    descriptor_class = GenealogicalDateDescriptor
    description = "Date généalogique (forme GEDCOM)"

    def __init__(
        self,
        *args,
        min_field: str | None = None,
        max_field: str | None = None,
        sort_field: str | None = None,
        **kwargs,
    ):
        self.min_field = min_field
        self.max_field = max_field
        self.sort_field = sort_field
        kwargs.setdefault("max_length", DEFAULT_MAX_LENGTH)
        super().__init__(*args, **kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        if kwargs.get("max_length") == DEFAULT_MAX_LENGTH:
            del kwargs["max_length"]
        for option in ("min_field", "max_field", "sort_field"):
            if getattr(self, option):
                kwargs[option] = getattr(self, option)
        return name, path, args, kwargs

    def check(self, **kwargs):
        return [*super().check(**kwargs), *self._check_derived_fields()]

    def _check_derived_fields(self):
        errors = []
        for option in ("min_field", "max_field", "sort_field"):
            name = getattr(self, option)
            if not name:
                continue
            try:
                self.model._meta.get_field(name)
            except FieldDoesNotExist:
                errors.append(
                    checks.Error(
                        f"{option}={name!r} : ce champ n'existe pas sur le modèle.",
                        obj=self,
                        id="genealogy.E001",
                    )
                )
        return errors

    def contribute_to_class(self, cls, name, **kwargs):
        super().contribute_to_class(cls, name, **kwargs)
        # Après Model.__init__, les colonnes dérivées ont pu être écrasées par leurs valeurs
        # par défaut : on les recalcule (comme ImageField pour width_field / height_field).
        if not cls._meta.abstract and any((self.min_field, self.max_field, self.sort_field)):
            models.signals.post_init.connect(self._on_post_init, sender=cls)

    def _on_post_init(self, instance, **kwargs):
        self.update_derived_fields(instance)

    def update_derived_fields(self, instance) -> None:
        """Recopie bornes et clé de tri de la date dans les colonnes dérivées."""
        if self.attname not in instance.__dict__:  # champ différé (.only(), .defer())
            return
        value = instance.__dict__[self.attname]
        derived = (
            (self.min_field, value.min_date if value else None),
            (self.max_field, value.max_date if value else None),
            (self.sort_field, value.sort_key if value else None),
        )
        for field_name, derived_value in derived:
            if field_name:
                setattr(instance, field_name, derived_value)

    def overlap_q(self, start: date | None = None, end: date | None = None) -> models.Q:
        """Filtre « la date peut tomber dans ``[start, end]`` » (``None`` = pas de borne).

        Même règle que :meth:`GenealogicalDate.may_overlap` : une borne absente de la date
        (« avant », « après »…) ne l'exclut pas ; une date vide ou non interprétée est exclue.
        Demande ``min_field``, ``max_field`` et ``sort_field``.
        """
        if not (self.min_field and self.max_field and self.sort_field):
            raise ValueError("overlap_q() demande min_field, max_field et sort_field.")
        q = models.Q(**{f"{self.sort_field}__isnull": False})
        if end is not None:
            q &= models.Q(**{f"{self.min_field}__isnull": True}) | models.Q(
                **{f"{self.min_field}__lte": end}
            )
        if start is not None:
            q &= models.Q(**{f"{self.max_field}__isnull": True}) | models.Q(
                **{f"{self.max_field}__gte": start}
            )
        return q

    # Conversions

    def from_db_value(self, value, expression, connection):
        if not value:
            return None
        return parse_gedcom_date(value)

    def to_python(self, value):
        try:
            return _coerce(value)
        except InvalidDateError as error:
            raise exceptions.ValidationError(str(error), code="invalid") from None

    def get_prep_value(self, value):
        value = self.to_python(value)
        if value is None:
            return None if self.null else ""
        return value.to_gedcom()

    def value_to_string(self, obj):
        return self.get_prep_value(self.value_from_object(obj))

    def run_validators(self, value):
        # Les validateurs de CharField (longueur) portent sur la forme stockée.
        super().run_validators(self.get_prep_value(value))

    def formfield(self, **kwargs):
        return super().formfield(**{"form_class": GenealogicalDateFormField, **kwargs})
