"""Tests du stockage en base des dates généalogiques.

Les tests du champ lui-même ne passent pas par :class:`~apps.genealogy.models.Event`, qui
l'utilise depuis #7 : ils déclarent un modèle temporaire minimal, isolé du registre des
applications, dont la table est créée puis supprimée autour de chaque test qui touche la
base. Ainsi, une évolution du modèle Event ne les touche pas.
"""

from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, models
from django.test.utils import isolate_apps

from apps.genealogy.dates import GenealogicalDate, InvalidDateError, parse_date
from apps.genealogy.fields import GenealogicalDateField, GenealogicalDateFormField


@pytest.fixture(scope="module")
def event_model():
    with isolate_apps("apps.core"):

        class Event(models.Model):
            label = models.CharField(max_length=50, blank=True)
            date = GenealogicalDateField(
                blank=True, min_field="date_min", max_field="date_max", sort_field="date_sort"
            )
            date_min = models.DateField(null=True, editable=False)
            date_max = models.DateField(null=True, editable=False)
            date_sort = models.IntegerField(null=True, editable=False)

            class Meta:
                app_label = "core"

            def __str__(self):
                return self.label

    return Event


@pytest.fixture
def event_table(event_model, transactional_db):
    # L'éditeur de schéma de SQLite refuse de tourner dans une transaction : d'où
    # transactional_db plutôt que db.
    with connection.schema_editor() as editor:
        editor.create_model(event_model)
    yield event_model
    with connection.schema_editor() as editor:
        editor.delete_model(event_model)


# Sans base


def test_assignment_converts_and_updates_derived_fields(event_model):
    event = event_model(date="vers 1850")

    assert event.date == parse_date("vers 1850")
    assert event.date_min == date(1845, 1, 1)
    assert event.date_max == date(1855, 12, 31)
    assert event.date_sort == parse_date("vers 1850").sort_key

    event.date = parse_date("avant 1900")
    assert event.date_min is None
    assert event.date_max == date(1899, 12, 31)

    event.date = ""
    assert event.date is None
    assert (event.date_min, event.date_max, event.date_sort) == (None, None, None)


def test_assignment_accepts_gedcom_and_phrases(event_model):
    assert event_model(date="BET 1820 AND 1825").date == parse_date("entre 1820 et 1825")
    assert event_model(date="(à la Saint-Jean)").date == GenealogicalDate.uninterpreted(
        "à la Saint-Jean"
    )


def test_assignment_rejects_unreadable_text(event_model):
    with pytest.raises(InvalidDateError, match="Date illisible"):
        event_model(date="n'importe quoi")


def test_stored_form_is_gedcom(event_model):
    field = event_model._meta.get_field("date")

    assert field.get_prep_value(parse_date("vers 1850")) == "ABT 1850"
    assert field.get_prep_value("entre 1820 et 1825") == "BET 1820 AND 1825"
    assert field.get_prep_value(GenealogicalDate.uninterpreted("x")) == "(x)"
    assert field.get_prep_value(None) == ""
    assert field.value_to_string(event_model(date="12 mars 1901")) == "12 MAR 1901"


def test_from_db_value_reads_gedcom(event_model):
    field = event_model._meta.get_field("date")

    assert field.from_db_value("ABT 1850", None, connection) == parse_date("vers 1850")
    assert field.from_db_value("(x)", None, connection) == GenealogicalDate.uninterpreted("x")
    assert field.from_db_value("", None, connection) is None
    assert field.from_db_value(None, None, connection) is None


def test_full_clean_reports_invalid_text_and_length(event_model):
    field = event_model._meta.get_field("date")

    with pytest.raises(ValidationError, match="Date illisible"):
        field.clean("n'importe quoi", None)
    with pytest.raises(ValidationError):
        field.clean(GenealogicalDate.uninterpreted("x" * 300), None)
    assert field.clean("vers 1850", None) == parse_date("vers 1850")


def test_deconstruct_keeps_derived_field_names(event_model):
    _, path, _, kwargs = event_model._meta.get_field("date").deconstruct()

    assert path == "apps.genealogy.fields.GenealogicalDateField"
    assert kwargs == {
        "blank": True,
        "min_field": "date_min",
        "max_field": "date_max",
        "sort_field": "date_sort",
    }


def test_check_reports_missing_derived_field():
    with isolate_apps("apps.core"):

        class Broken(models.Model):
            date = GenealogicalDateField(sort_field="missing")

            class Meta:
                app_label = "core"

            def __str__(self):
                return str(self.date)

        errors = Broken._meta.get_field("date").check()

    assert [e.id for e in errors] == ["genealogy.E001"]


def test_overlap_q_requires_derived_fields():
    with pytest.raises(ValueError, match="min_field"):
        GenealogicalDateField().overlap_q(date(1800, 1, 1), None)


# Formulaire


def test_form_field_reads_french_and_shows_french():
    form_field = GenealogicalDateFormField(required=False)

    assert form_field.clean("v. 1850") == parse_date("vers 1850")
    assert form_field.clean("") is None
    assert form_field.prepare_value(parse_date("ca 1850")) == "vers 1850"
    uninterpreted = GenealogicalDate.uninterpreted("à la Saint-Jean")
    assert form_field.prepare_value(uninterpreted) == "(à la Saint-Jean)"
    assert form_field.clean(form_field.prepare_value(uninterpreted)) == uninterpreted


def test_form_field_error_is_explicit():
    with pytest.raises(ValidationError, match="Mois inconnu"):
        GenealogicalDateFormField().clean("12 brumaire 1801")


def test_model_formfield(event_model):
    form_field = event_model._meta.get_field("date").formfield()

    assert isinstance(form_field, GenealogicalDateFormField)
    assert form_field.clean("entre 1820 et 1825") == parse_date("entre 1820 et 1825")


# Avec base


def test_save_and_reload(event_table):
    event_table.objects.create(label="naissance", date="vers 1850")

    event = event_table.objects.get()
    assert event.date == parse_date("vers 1850")
    assert event.date_min == date(1845, 1, 1)
    assert event.date_sort == parse_date("vers 1850").sort_key
    assert event_table.objects.filter(date="ABT 1850").exists()
    assert event_table.objects.filter(date=parse_date("vers 1850")).exists()


def test_empty_and_deferred_dates(event_table):
    event_table.objects.create(label="vide")

    assert event_table.objects.get().date is None
    deferred = event_table.objects.only("label").get()
    assert deferred.date_sort is None
    assert deferred.date is None  # chargé à la demande


def test_order_by_sort_column(event_table):
    texts = ["après 1850", "1849", "vers 1850", "avant 1850", "1851", "12 mars 1850"]
    for text in texts:
        event_table.objects.create(label=text, date=text)

    ordered = event_table.objects.order_by("date_sort").values_list("label", flat=True)
    assert list(ordered) == [str(d) for d in sorted(parse_date(t) for t in texts)]


def test_filter_by_period(event_table):
    texts = ["1700", "avant 1750", "vers 1800", "entre 1820 et 1825", "après 1900", "1950"]
    for text in texts:
        event_table.objects.create(label=text, date=text)
    event_table.objects.create(label="julien", date="(@#DJULIAN@ 1820)")
    field = event_table._meta.get_field("date")

    def labels(start, end):
        found = event_table.objects.filter(field.overlap_q(start, end))
        return sorted(found.values_list("label", flat=True))

    assert labels(date(1800, 1, 1), date(1850, 12, 31)) == sorted(
        ["vers 1800", "entre 1820 et 1825"]
    )
    assert labels(None, date(1749, 12, 31)) == sorted(["1700", "avant 1750"])
    assert labels(date(1920, 1, 1), None) == sorted(["après 1900", "1950"])
    # Même résultat que le calcul en Python.
    start, end = date(1795, 1, 1), date(1830, 1, 1)
    assert labels(start, end) == sorted(t for t in texts if parse_date(t).may_overlap(start, end))
