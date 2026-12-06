"""Tests des pages : ce qu'elles ajoutent aux services (recherche, fiche, erreurs)."""

import pytest
from django.urls import reverse

from apps.core.views import SEARCH_LIMIT
from apps.genealogy.models import (
    Citation,
    Event,
    EventParticipant,
    Filiation,
    Person,
    Place,
    Source,
    Union,
)

pytestmark = pytest.mark.django_db


def search(client, query):
    return client.get(reverse("core:home"), {"q": query})


# Accueil et recherche


def test_home_page_shows_the_search_form_without_results(client, django_assert_num_queries):
    with django_assert_num_queries(0):
        response = client.get(reverse("core:home"))

    html = response.content.decode()
    assert response.status_code == 200
    assert 'name="q"' in html
    assert "Résultats" not in html


@pytest.mark.parametrize("query", ["Eloise", "éloïse le goel", "LE GOËL"])
def test_search_ignores_accents_and_case(client, query):
    eloise = Person.objects.create(given_names="Éloïse", surname="Le Goël")
    Event.objects.create(
        person=eloise, kind=Event.Kind.BIRTH, date="1850", place=Place.objects.create(name="Brest")
    )
    Person.objects.create(given_names="Louise", surname="Martin")

    response = search(client, query)

    html = response.content.decode()
    assert reverse("core:person", args=[eloise.pk]) in html
    assert "Éloïse LE GOËL" in html
    assert "(1850 –)" in html
    assert "Brest" in html
    assert "Louise" not in html
    assert "1 personne trouvée." in html


def test_search_without_result(client):
    Person.objects.create(given_names="Jean")

    html = search(client, "dupont").content.decode()

    assert "Aucune personne ne correspond à « dupont »." in html


def test_search_keeps_the_query_in_the_form(client):
    html = search(client, "  jean <b> ").content.decode()

    assert 'value="jean &lt;b&gt;"' in html


def test_search_is_limited_and_says_so(client, django_assert_num_queries):
    Person.objects.bulk_create(Person(given_names="Jean") for _ in range(SEARCH_LIMIT + 1))

    with django_assert_num_queries(2):
        html = search(client, "jean").content.decode()

    assert html.count('href="/personnes/') == SEARCH_LIMIT
    assert f"Les {SEARCH_LIMIT} premières personnes trouvées" in html


# Fiche personne


@pytest.fixture
def family():
    """Une famille fictive : Paul, ses parents, sa sœur, son épouse, son fils, une source."""
    jean = Person.objects.create(given_names="Jean", surname="Kerivel", sex="M")
    marie = Person.objects.create(given_names="Marie", surname="Le Goff", sex="F")
    paul = Person.objects.create(given_names="Paul", surname="Kerivel", sex="M", notes="Marin.")
    anne = Person.objects.create(given_names="Anne", surname="Kerivel", sex="F")
    rose = Person.objects.create(given_names="Rose", surname="Tanguy", sex="F")
    louis = Person.objects.create(given_names="Louis", surname="Kerivel", sex="M")
    parents = Union.objects.create(partner1=jean, partner2=marie)
    Filiation.objects.create(child=paul, union=parents)
    Filiation.objects.create(child=anne, union=parents)
    couple = Union.objects.create(partner1=paul, partner2=rose, kind=Union.Kind.MARRIAGE)
    Filiation.objects.create(child=louis, union=couple, kind=Filiation.Kind.ADOPTED)
    brest = Place.objects.create(name="Brest", parent=Place.objects.create(name="Finistère"))
    birth = Event.objects.create(person=paul, kind=Event.Kind.BIRTH, date="1/3/1850", place=brest)
    EventParticipant.objects.create(event=birth, person=jean, role="informant")
    Event.objects.create(person=paul, kind=Event.Kind.DEATH, date="v. 1920")
    marriage = Event.objects.create(union=couple, kind=Event.Kind.MARRIAGE, date="12/05/1875")
    source = Source.objects.create(
        title="État civil de Brest", call_number="3 E 12", url="https://example.org/acte"
    )
    Citation.objects.create(source=source, event=birth, page="acte 12", confidence=3)
    Citation.objects.create(source=source, event=marriage)
    return {"paul": paul, "jean": jean, "marie": marie, "anne": anne, "rose": rose, "louis": louis}


def test_person_page_shows_the_whole_record(client, family):
    paul = family["paul"]

    response = client.get(reverse("core:person", args=[paul.pk]))

    html = response.content.decode()
    assert response.status_code == 200
    assert "<title>Paul KERIVEL · Généalogie</title>" in html
    assert "1850 – v. 1920" in html
    assert "Masculin" in html
    assert "Marin." in html
    # Événements en ordre chronologique, dates en français, lieu complet.
    assert html.index("1er mars 1850") < html.index("vers 1920")
    assert "Brest, Finistère" in html
    assert "Déclarant" in html
    # Union, son mariage, l'enfant et sa filiation.
    assert "Mariage avec" in html
    assert "12 mai 1875" in html
    assert "filiation adoptive" in html
    assert "Sœur :" in html
    # Sources, avec le lien externe en nouvel onglet.
    assert "acte 12" in html
    assert "Preuve directe" in html
    assert "cote 3 E 12" in html
    assert 'href="https://example.org/acte" target="_blank"' in html
    # Chaque personne citée est un lien vers sa fiche.
    for name in ("jean", "marie", "anne", "rose", "louis"):
        assert f'href="{reverse("core:person", args=[family[name].pk])}"' in html


def test_person_page_without_relatives(client):
    alone = Person.objects.create(given_names="Seul")

    html = client.get(reverse("core:person", args=[alone.pk])).content.decode()

    assert "Aucun parent connu." in html
    assert "Aucune union connue." in html
    assert "Aucun événement connu." in html
    assert "Aucune source citée." in html
    assert "Frères et sœurs" not in html


def test_person_page_has_no_display_zone_while_no_display_exists(client):
    """Aucun affichage n'existe encore : pas de zone « Affichages », donc pas de lien mort."""
    alone = Person.objects.create(given_names="Seul")

    html = client.get(reverse("core:person", args=[alone.pk])).content.decode()

    assert "Affichages" not in html


def test_unknown_person_is_a_404(client):
    response = client.get(reverse("core:person", args=[999]))

    assert response.status_code == 404
    assert "Page introuvable" in response.content.decode()


@pytest.mark.parametrize("width", [1, 3])
def test_person_page_query_count_is_fixed(client, family, django_assert_num_queries, width):
    paul = family["paul"]
    couple = Union.objects.get(partner1=paul)
    for i in range(width):
        child = Person.objects.create(given_names=f"Enfant {i}")
        Filiation.objects.create(child=child, union=couple)
        Event.objects.create(person=child, kind=Event.Kind.BIRTH, date=f"{1876 + i}")
        event = Event.objects.create(person=paul, kind=Event.Kind.RESIDENCE, date=f"{1880 + i}")
        Citation.objects.create(source=Source.objects.first(), event=event)
        sibling = Person.objects.create(given_names=f"Frère {i}")
        Filiation.objects.create(child=sibling, union=Union.objects.get(partner1=family["jean"]))

    # La personne, puis les neuf requêtes de services.person_profile.
    with django_assert_num_queries(1 + 9):
        response = client.get(reverse("core:person", args=[paul.pk]))

    assert response.status_code == 200
