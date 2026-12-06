"""Tests de la recherche par le nom, sans accents ni casse (Person.search_name)."""

import pytest

from apps.genealogy.models import Person, normalize_search_text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Éloïse", "eloise"),
        ("  LE   GOËL ", "le goel"),
        ("Œuvray Lætitia", "oeuvray laetitia"),
        ("Jean-François", "jean-francois"),
        ("Straße", "strasse"),
        ("", ""),
    ],
)
def test_normalize_search_text(text, expected):
    assert normalize_search_text(text) == expected


@pytest.mark.django_db
def test_save_keeps_search_name_up_to_date():
    person = Person.objects.create(given_names="Éloïse", surname="Le Goël")
    assert person.search_name == "eloise le goel"

    person.surname = "Kérivel"
    person.save(update_fields=["surname"])
    person.refresh_from_db()

    assert person.search_name == "eloise kerivel"


@pytest.mark.django_db
def test_bulk_create_and_bulk_update_keep_search_name_up_to_date():
    """L'import GEDCOM passe par bulk_create, qui n'appelle pas save()."""
    Person.objects.bulk_create([Person(given_names="Hélène", surname="Ménard")])
    person = Person.objects.get()
    assert person.search_name == "helene menard"

    person.given_names = "Anaïs"
    Person.objects.bulk_update([person], ["given_names"])
    person.refresh_from_db()

    assert person.search_name == "anais menard"


@pytest.mark.django_db
@pytest.mark.parametrize("query", ["eloise", "ÉLOÏSE", "eloïse goel", "  goel  ELO "])
def test_search_ignores_accents_and_case(query):
    eloise = Person.objects.create(given_names="Éloïse", surname="Le Goël")
    Person.objects.create(given_names="Louise", surname="Le Goff")

    assert list(Person.objects.search(query)) == [eloise]


@pytest.mark.django_db
def test_search_requires_every_word():
    jean = Person.objects.create(given_names="Jean", surname="Dupont")
    Person.objects.create(given_names="Jean", surname="Martin")

    assert list(Person.objects.search("jean dup")) == [jean]


@pytest.mark.django_db
@pytest.mark.parametrize("query", ["", "   "])
def test_search_without_words_finds_nobody(query):
    Person.objects.create(given_names="Jean")

    assert list(Person.objects.search(query)) == []
