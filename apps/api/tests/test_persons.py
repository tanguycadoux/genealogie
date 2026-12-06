"""Tests des points d'accès des personnes (/api/v1/personnes)."""

import pytest

from apps.api.api import MAX_SEARCH_LIMIT
from apps.genealogy.models import Event, Person

pytestmark = pytest.mark.django_db


def test_person_summary_uses_baptism_when_birth_is_unknown(client):
    jean = Person.objects.create(surname="Martin", given_names="Jean")
    Event.objects.create(kind=Event.Kind.BAPTISM, person=jean, date="5 mai 1850")

    birth = client.get(f"/api/v1/personnes/{jean.pk}").json()["birth"]

    assert (birth["kind"], birth["date"]["text"]) == ("baptism", "5 mai 1850")


def search(client, **params) -> dict:
    response = client.get("/api/v1/personnes", params)
    assert response.status_code == 200, response.content
    return response.json()


def names(result: dict) -> list[str]:
    return [p["display_name"] for p in result["results"]]


def test_search_matches_every_word_in_surname_or_given_names(client):
    Person.objects.create(surname="Dupont", given_names="Jean")
    Person.objects.create(surname="Dupont", given_names="Marie")
    Person.objects.create(surname="Martin", given_names="Jean")

    assert names(search(client, q="jean dup")) == ["Jean DUPONT"]
    assert names(search(client, q="DUPONT")) == ["Jean DUPONT", "Marie DUPONT"]
    assert search(client, q="durand") == {"results": [], "more": False}
    assert search(client, q="   ") == {"results": [], "more": False}


@pytest.mark.parametrize("q", ["eloise", "ÉLOÏSE le goel", "goël"])
def test_search_ignores_accents_and_case(client, q):
    Person.objects.create(surname="Le Goël", given_names="Éloïse")
    Person.objects.create(surname="Martin", given_names="Louise")

    assert names(search(client, q=q)) == ["Éloïse LE GOËL"]


def test_search_limit(client, django_assert_num_queries):
    for i in range(5):
        person = Person.objects.create(surname="Dupont", given_names=f"Enfant {i}")
        Event.objects.create(kind=Event.Kind.BIRTH, person=person, date="1900")

    with django_assert_num_queries(2):
        result = search(client, q="dupont", limite=3)

    assert len(result["results"]) == 3
    assert result["more"] is True


@pytest.mark.parametrize(
    ("params", "parameter", "message"),
    [
        ({}, "q", "est obligatoire."),
        ({"q": ""}, "q", "doit contenir au moins 1 caractère(s)."),
        ({"q": "a", "limite": "0"}, "limite", "doit être supérieur ou égal à 1."),
        (
            {"q": "a", "limite": str(MAX_SEARCH_LIMIT + 1)},
            "limite",
            f"doit être inférieur ou égal à {MAX_SEARCH_LIMIT}.",
        ),
    ],
)
def test_search_invalid_parameters(client, params, parameter, message):
    response = client.get("/api/v1/personnes", params)

    assert response.status_code == 422
    assert response.json()["errors"] == [{"parameter": parameter, "message": message}]
