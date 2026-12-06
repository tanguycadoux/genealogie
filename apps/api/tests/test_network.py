"""Tests du point d'accès « graphe en réseau » (/api/v1/reseau)."""

import pytest

from apps.api.api import MAX_NETWORK_DEGREES, MAX_NETWORK_LIMIT
from apps.genealogy.models import Event, Filiation, Person, Union

pytestmark = pytest.mark.django_db


def person(name: str) -> Person:
    return Person.objects.create(given_names=name)


def union(partner1: Person | None, partner2: Person | None, *kids: Person) -> Union:
    u = Union.objects.create(partner1=partner1, partner2=partner2)
    for kid in kids:
        Filiation.objects.create(child=kid, union=u)
    return u


def get_network(client, **params) -> dict:
    response = client.get("/api/v1/reseau", params)
    assert response.status_code == 200, response.content
    return response.json()


def degrees(network: dict) -> dict[str, int | None]:
    return {p["given_names"]: p["degree"] for p in network["persons"]}


@pytest.fixture
def chain():
    """Une lignée de cinq générations : A parent de B, parent de C…"""
    people = [person(n) for n in "ABCDE"]
    for parent, child in zip(people, people[1:], strict=False):
        union(parent, None, child)
    return people


def test_default_degrees(client, chain):
    network = get_network(client, personne=chain[2].pk)

    assert (network["root"], network["degrees"]) == (chain[2].pk, 2)
    assert degrees(network) == {"A": 2, "B": 1, "C": 0, "D": 1, "E": 2}


def test_degrees_parameter(client, chain):
    network = get_network(client, personne=chain[0].pk, degres=1)

    assert degrees(network) == {"A": 0, "B": 1}
    expandable = {p["given_names"] for p in network["persons"] if p["expandable"]}
    assert expandable == {"B"}


def test_whole_base(client, chain):
    network = get_network(client)

    assert (network["root"], network["degrees"]) == (None, None)
    assert set(degrees(network).values()) == {None}
    assert len(network["persons"]) == 5
    assert len(network["filiations"]) == 4


def test_limit(client, chain):
    network = get_network(client, personne=chain[2].pk, limite=3)

    assert (network["limit"], network["truncated"]) == (3, True)
    assert degrees(network) == {"B": 1, "C": 0, "D": 1}


def test_maximum_degrees_is_accepted(client, chain):
    network = get_network(client, personne=chain[0].pk, degres=MAX_NETWORK_DEGREES)
    assert len(network["persons"]) == 5


# Erreurs


@pytest.mark.parametrize(
    ("params", "parameter", "message"),
    [
        (
            {"degres": str(MAX_NETWORK_DEGREES + 1), "personne": "1"},
            "degres",
            f"doit être inférieur ou égal à {MAX_NETWORK_DEGREES}.",
        ),
        ({"degres": "-1", "personne": "1"}, "degres", "doit être supérieur ou égal à 0."),
        ({"degres": "deux", "personne": "1"}, "degres", "doit être un nombre entier."),
        ({"limite": "0"}, "limite", "doit être supérieur ou égal à 1."),
        (
            {"limite": str(MAX_NETWORK_LIMIT + 1)},
            "limite",
            f"doit être inférieur ou égal à {MAX_NETWORK_LIMIT}.",
        ),
        ({"degres": "2"}, "degres", "n'est possible qu'avec « personne »."),
    ],
)
def test_invalid_parameters(client, params, parameter, message):
    response = client.get("/api/v1/reseau", params)

    assert response.status_code == 422
    assert response.json() == {
        "detail": f"Paramètres invalides : « {parameter} » {message}",
        "errors": [{"parameter": parameter, "message": message}],
    }


# Nombre de requêtes


def build_family(width: int, depth: int) -> Person:
    """``depth`` générations de descendants, ``width`` enfants par couple, chacun avec un
    conjoint ; tous ont une naissance, chaque union un mariage."""
    root = person("Racine")
    level = [root]
    for _ in range(depth):
        children = []
        for parent in level:
            kids = [person("Enfant") for _ in range(width)]
            u = union(parent, person("Conjoint"), *kids)
            Event.objects.create(kind=Event.Kind.MARRIAGE, union=u, date="1870")
            children += kids
        level = children
    for p in Person.objects.all():
        Event.objects.create(kind=Event.Kind.BIRTH, person=p, date="1850")
    return root


@pytest.mark.parametrize("width", [1, 3])
def test_queries_constant_or_bounded_by_degree(client, django_assert_max_num_queries, width):
    root = build_family(width, 4)
    depth = 3

    # Personnes, unions, filiations, événements principaux (2), positions.
    with django_assert_max_num_queries(6):
        everything = get_network(client)
    # La personne (1), trois par degré, trois pour les liens du dernier, événements (2),
    # positions (1).
    with django_assert_max_num_queries(1 + 3 * depth + 3 + 2 + 1):
        around = get_network(client, personne=root.pk, degres=depth)

    assert len(everything["persons"]) == Person.objects.count()
    assert len(everything["unions"]) == Union.objects.count()
    assert all(p["birth"]["date"]["text"] == "1850" for p in around["persons"])
    assert all(u["marriage"]["date"]["text"] == "1870" for u in around["unions"])
    assert max(p["degree"] for p in around["persons"]) == depth
