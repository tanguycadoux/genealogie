"""Tests du contrat JSON : un changement de forme de la réponse fait échouer ces tests.

S'ils échouent après une modification voulue du contrat, voir docs/architecture.md
(« Faire évoluer le contrat ») : version, affichages à adapter dans la même PR.
"""

from datetime import date
from typing import get_args

import pytest

from apps.api import schemas
from apps.genealogy import services
from apps.genealogy.dates import Precision, Qualifier
from apps.genealogy.models import Event, Filiation, Person, Place, Union


def sort_key(day: date, rank: int, precision: int) -> int:
    """Clé de tri attendue (voir apps.genealogy.dates) : écrite ici pour la lisibilité."""
    return day.toordinal() * 100 + rank * 10 + precision


@pytest.mark.django_db
def test_full_tree_response(client):
    """Réponse complète d'un petit arbre fictif, comparée champ par champ.

    Pierre MARTIN, partenaire d'une union au second partenaire inconnu, a un fils, Jean.
    Jean et Marie DUPONT, mariés, ont Paul (personne centrale). Paul vit avec Anne ;
    ils ont adopté Léa.
    """
    brest = Place.objects.create(name="Brest")
    pierre = Person.objects.create(surname="Martin", given_names="Pierre", sex="M")
    jean = Person.objects.create(surname="Martin", given_names="Jean", sex="M")
    marie = Person.objects.create(surname="Dupont", given_names="Marie", sex="F")
    paul = Person.objects.create(surname="Martin", given_names="Paul", sex="M")
    anne = Person.objects.create(given_names="Anne", sex="F")
    lea = Person.objects.create(surname="Martin", given_names="Léa", sex="F")
    u_pierre = Union.objects.create(partner1=pierre, partner2=None)
    u_parents = Union.objects.create(partner1=jean, partner2=marie, kind=Union.Kind.MARRIAGE)
    u_paul = Union.objects.create(partner1=paul, partner2=anne, kind=Union.Kind.COHABITATION)
    Filiation.objects.create(child=jean, union=u_pierre)
    Filiation.objects.create(child=paul, union=u_parents)
    Filiation.objects.create(child=lea, union=u_paul, kind=Filiation.Kind.ADOPTED)
    Event.objects.create(kind=Event.Kind.BIRTH, person=pierre, date="3 mars 1820", place=brest)
    Event.objects.create(kind=Event.Kind.BAPTISM, person=jean, date="vers 1850")
    Event.objects.create(kind=Event.Kind.BURIAL, person=jean, date="après 1910")
    Event.objects.create(kind=Event.Kind.BIRTH, person=marie, date="entre 1852 et 1855")
    Event.objects.create(kind=Event.Kind.DEATH, person=marie, date="(an XII)")
    Event.objects.create(kind=Event.Kind.DEATH, person=paul, place=brest)
    Event.objects.create(kind=Event.Kind.MARRIAGE, union=u_parents, date="mars 1875", place=brest)

    response = client.get(f"/api/v1/arbre/{paul.pk}?ascendants=2&descendants=1")

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json; charset=utf-8"
    brest_json = {"id": brest.pk, "name": "Brest"}
    assert response.json() == {
        "root": paul.pk,
        "ancestors": 2,
        "descendants": 1,
        "siblings": False,
        "persons": [
            {
                "id": pierre.pk,
                "surname": "Martin",
                "given_names": "Pierre",
                "display_name": "Pierre MARTIN",
                "sex": "M",
                "birth": {
                    "kind": "birth",
                    "date": {
                        "text": "3 mars 1820",
                        "gedcom": "3 MAR 1820",
                        "interpreted": True,
                        "qualifier": "exact",
                        "precision": "day",
                        "min": "1820-03-03",
                        "max": "1820-03-03",
                        "sort": sort_key(date(1820, 3, 3), 5, 2),
                    },
                    "place": brest_json,
                },
                "death": None,
                "generations": [2],
                "sibling": None,
                "implex": False,
            },
            {
                "id": jean.pk,
                "surname": "Martin",
                "given_names": "Jean",
                "display_name": "Jean MARTIN",
                "sex": "M",
                "birth": {
                    "kind": "baptism",
                    "date": {
                        "text": "vers 1850",
                        "gedcom": "ABT 1850",
                        "interpreted": True,
                        "qualifier": "about",
                        "precision": "year",
                        "min": "1845-01-01",
                        "max": "1855-12-31",
                        "sort": sort_key(date(1850, 1, 1), 2, 0),
                    },
                    "place": None,
                },
                "death": {
                    "kind": "burial",
                    "date": {
                        "text": "après 1910",
                        "gedcom": "AFT 1910",
                        "interpreted": True,
                        "qualifier": "after",
                        "precision": "year",
                        "min": "1911-01-01",
                        "max": None,
                        "sort": sort_key(date(1910, 12, 31), 9, 0),
                    },
                    "place": None,
                },
                "generations": [1],
                "sibling": None,
                "implex": False,
            },
            {
                "id": marie.pk,
                "surname": "Dupont",
                "given_names": "Marie",
                "display_name": "Marie DUPONT",
                "sex": "F",
                "birth": {
                    "kind": "birth",
                    "date": {
                        "text": "entre 1852 et 1855",
                        "gedcom": "BET 1852 AND 1855",
                        "interpreted": True,
                        "qualifier": "between",
                        "precision": "year",
                        "min": "1852-01-01",
                        "max": "1855-12-31",
                        "sort": sort_key(date(1852, 1, 1), 6, 0),
                    },
                    "place": None,
                },
                "death": {
                    "kind": "death",
                    "date": {
                        "text": "an XII",
                        "gedcom": "(an XII)",
                        "interpreted": False,
                        "qualifier": "uninterpreted",
                        "precision": None,
                        "min": None,
                        "max": None,
                        "sort": None,
                    },
                    "place": None,
                },
                "generations": [1],
                "sibling": None,
                "implex": False,
            },
            {
                "id": paul.pk,
                "surname": "Martin",
                "given_names": "Paul",
                "display_name": "Paul MARTIN",
                "sex": "M",
                "birth": None,
                "death": {"kind": "death", "date": None, "place": brest_json},
                "generations": [0],
                "sibling": None,
                "implex": False,
            },
            {
                "id": anne.pk,
                "surname": "",
                "given_names": "Anne",
                "display_name": "Anne",
                "sex": "F",
                "birth": None,
                "death": None,
                "generations": [],
                "sibling": None,
                "implex": False,
            },
            {
                "id": lea.pk,
                "surname": "Martin",
                "given_names": "Léa",
                "display_name": "Léa MARTIN",
                "sex": "F",
                "birth": None,
                "death": None,
                "generations": [-1],
                "sibling": None,
                "implex": False,
            },
        ],
        "unions": [
            {
                "id": u_pierre.pk,
                "partners": [pierre.pk, None],
                "kind": "unknown",
                "marriage": None,
            },
            {
                "id": u_parents.pk,
                "partners": [jean.pk, marie.pk],
                "kind": "marriage",
                "marriage": {
                    "kind": "marriage",
                    "date": {
                        "text": "mars 1875",
                        "gedcom": "MAR 1875",
                        "interpreted": True,
                        "qualifier": "exact",
                        "precision": "month",
                        "min": "1875-03-01",
                        "max": "1875-03-31",
                        "sort": sort_key(date(1875, 3, 1), 5, 1),
                    },
                    "place": brest_json,
                },
            },
            {
                "id": u_paul.pk,
                "partners": [paul.pk, anne.pk],
                "kind": "cohabitation",
                "marriage": None,
            },
        ],
        "filiations": [
            {"child": jean.pk, "union": u_pierre.pk, "kind": "biological"},
            {"child": paul.pk, "union": u_parents.pk, "kind": "biological"},
            {"child": lea.pk, "union": u_paul.pk, "kind": "adopted"},
        ],
    }


@pytest.mark.django_db
def test_person_summary_response(client):
    jean = Person.objects.create(surname="Martin", given_names="Jean", sex="M")

    response = client.get(f"/api/v1/personnes/{jean.pk}")

    assert response.status_code == 200
    assert response.json() == {
        "id": jean.pk,
        "surname": "Martin",
        "given_names": "Jean",
        "display_name": "Jean MARTIN",
        "sex": "M",
        "birth": None,
        "death": None,
    }


@pytest.mark.parametrize(
    ("contract", "domain"),
    [
        pytest.param(schemas.Sex, Person.Sex.values, id="sexe"),
        pytest.param(schemas.UnionKind, Union.Kind.values, id="type-union"),
        pytest.param(schemas.FiliationKind, Filiation.Kind.values, id="type-filiation"),
        pytest.param(
            schemas.SiblingKind, [k.value for k in services.SiblingKind], id="type-fratrie"
        ),
        pytest.param(schemas.Qualifier, [q.value for q in Qualifier], id="qualificatif"),
        pytest.param(schemas.Precision, [p.value for p in Precision], id="precision"),
        pytest.param(
            schemas.EventKind,
            [*Event.MAIN_PERSON_KINDS, *Event.MAIN_UNION_KINDS],
            id="type-evenement",
        ),
    ],
)
def test_contract_values_match_the_domain(contract, domain):
    """Le contrat recopie les valeurs du domaine : une valeur ajoutée d'un côté doit l'être
    de l'autre, délibérément (sinon la réponse serait refusée à la validation)."""
    assert set(get_args(contract)) == {str(value) for value in domain}


def test_openapi_documents_the_contract(client):
    schema = client.get("/api/v1/openapi.json").json()

    assert schema["info"]["version"] == "1"
    assert set(schema["paths"]) == {
        "/api/v1/arbre/{person_id}",
        "/api/v1/personnes/{person_id}",
        "/api/v1/personnes",
    }
    components = schema["components"]["schemas"]
    for name in ("Tree", "TreePerson", "PersonSummary", "Union", "Filiation", "Date"):
        assert components[name]["description"], name


def test_interactive_docs_are_served_locally(client):
    """La documentation n'appelle aucun CDN : tout est servi par le projet, hors ligne."""
    html = client.get("/api/v1/docs").content.decode()

    assert "/static/ninja/swagger-ui-bundle.js" in html
    assert "cdn" not in html.lower()
