"""Tests du point d'accès de la frise (/api/v1/frise/{id})."""

import pytest

from apps.api.api import MAX_GENERATIONS
from apps.genealogy.models import Event, Filiation, Person, Place, Union

pytestmark = pytest.mark.django_db


def person(name: str) -> Person:
    return Person.objects.create(given_names=name)


def union(partner1: Person | None, partner2: Person | None, *kids: Person) -> Union:
    u = Union.objects.create(partner1=partner1, partner2=partner2)
    for kid in kids:
        Filiation.objects.create(child=kid, union=u)
    return u


def get_timeline(client, root: Person, **params) -> dict:
    response = client.get(f"/api/v1/frise/{root.pk}", params)
    assert response.status_code == 200, response.content
    return response.json()


def by_name(timeline: dict) -> dict[str, dict]:
    return {p["given_names"]: p for p in timeline["persons"]}


def chain(length: int) -> list[Person]:
    """Une lignée de ``length`` personnes, chacune enfant de la précédente."""
    people = [person(f"P{i}") for i in range(length)]
    for parent, child in zip(people, people[1:], strict=False):
        union(parent, None, child)
    return people


# Étendue des dates


def test_span_uses_known_bounds_and_counts_undated_events(client):
    jean = person("Jean")
    Event.objects.create(kind=Event.Kind.BIRTH, person=jean, date="avant 1850")
    Event.objects.create(kind=Event.Kind.DEATH, person=jean, date="après 1900")
    Event.objects.create(kind=Event.Kind.RESIDENCE, person=jean)
    Event.objects.create(kind=Event.Kind.OCCUPATION, person=jean, date="(an XII)")

    span = get_timeline(client, jean)["span"]

    assert span == {"start": "1849-12-31", "end": "1901-01-01", "undated": 2}


def test_span_without_any_date(client):
    jean = person("Jean")
    assert get_timeline(client, jean)["span"] == {"start": None, "end": None, "undated": 0}


# Ascendants


def test_ancestors_are_off_by_default_and_numbered_like_the_tree(client):
    grand, mother, child = person("Grand"), person("Mere"), person("Enfant")
    union(grand, None, mother)
    union(mother, person("Pere"), child)
    for p in (grand, mother, child):
        Event.objects.create(kind=Event.Kind.BIRTH, person=p, date="1850")
    Union.objects.get(partner1=mother).events.create(kind=Event.Kind.MARRIAGE, date="1870")

    default = get_timeline(client, mother)
    up = get_timeline(client, child, ascendants=2, descendants=0)
    people = by_name(up)

    assert (default["ancestors"], len(default["persons"])) == (0, 3)
    assert "Grand" not in by_name(get_timeline(client, child))
    assert up["ancestors"] == 2
    assert [people[n]["generations"] for n in ("Enfant", "Mere", "Grand")] == [[0], [1], [2]]
    assert len(people["Grand"]["events"]) == 1
    assert people["Pere"]["generations"] == [1]
    assert [len(u["events"]) for u in up["unions"]] == [0, 1]


def test_ancestor_implex(client):
    """Les parents d'un enfant sont cousins : leur grand-père est atteint deux fois."""
    jean = person("Jean")
    a, b = person("A"), person("B")
    union(jean, None, a, b)
    ca, cb = person("Ca"), person("Cb")
    union(a, None, ca)
    union(b, None, cb)
    kid = person("Kid")
    union(ca, cb, kid)

    jean_json = by_name(get_timeline(client, kid, ascendants=3, descendants=0))["Jean"]

    assert (jean_json["generations"], jean_json["implex"]) == ([3], True)


# Descendance et conjoints


def test_partner_events_can_be_left_out(client):
    jean, marie, paul = person("Jean"), person("Marie"), person("Paul")
    union(jean, marie, paul)
    for p in (jean, marie, paul):
        Event.objects.create(kind=Event.Kind.BIRTH, person=p, date="1850")

    timeline = get_timeline(client, jean, conjoints="false")
    people = by_name(timeline)

    assert timeline["partner_events"] is False
    assert people["Marie"]["events"] == []
    assert people["Marie"]["birth"]["date"]["text"] == "1850"  # le résumé reste
    assert len(people["Paul"]["events"]) == 1


def test_descendant_implex(client):
    """Deux cousins, descendants de Jean, ont un enfant : il descend de Jean deux fois."""
    jean = person("Jean")
    a, b = person("A"), person("B")
    union(jean, None, a, b)
    ca, cb = person("Ca"), person("Cb")
    union(a, None, ca)
    union(b, None, cb)
    kid = person("Kid")
    union(ca, cb, kid)

    kid_json = by_name(get_timeline(client, jean))["Kid"]

    assert (kid_json["generations"], kid_json["implex"]) == ([-3], True)


def test_defaults_and_maximum(client):
    people = chain(MAX_GENERATIONS + 3)

    default = get_timeline(client, people[0])
    maximum = get_timeline(client, people[0], descendants=MAX_GENERATIONS)

    assert (default["descendants"], default["partner_events"]) == (3, True)
    assert len(default["persons"]) == 4
    assert len(maximum["persons"]) == MAX_GENERATIONS + 1


# Erreurs


@pytest.mark.parametrize(
    ("params", "parameter", "message"),
    [
        ({"descendants": "11"}, "descendants", "doit être inférieur ou égal à 10."),
        ({"descendants": "-1"}, "descendants", "doit être supérieur ou égal à 0."),
        ({"ascendants": "11"}, "ascendants", "doit être inférieur ou égal à 10."),
        ({"conjoints": "peut-être"}, "conjoints", "doit valoir true ou false."),
    ],
)
def test_invalid_parameters(client, params, parameter, message):
    jean = person("Jean")

    response = client.get(f"/api/v1/frise/{jean.pk}", params)

    assert response.status_code == 422
    assert response.json() == {
        "detail": f"Paramètres invalides : « {parameter} » {message}",
        "errors": [{"parameter": parameter, "message": message}],
    }


# Nombre de requêtes


def build_descendance(width: int, depth: int) -> Person:
    """``depth`` générations de descendants, ``width`` enfants par couple ; chacun a trois
    événements avec un lieu, chaque union un mariage et un contrat de mariage."""
    brest = Place.objects.create(name="Brest")
    root = person("Racine")
    level = [root]
    for _ in range(depth):
        children = []
        for parent in level:
            kids = [person("Enfant") for _ in range(width)]
            u = union(parent, person("Conjoint"), *kids)
            for kind in (Event.Kind.MARRIAGE_CONTRACT, Event.Kind.MARRIAGE):
                Event.objects.create(kind=kind, union=u, date="1870", place=brest)
            children += kids
        level = children
    for p in Person.objects.all():
        for kind in (Event.Kind.BIRTH, Event.Kind.OCCUPATION, Event.Kind.DEATH):
            Event.objects.create(kind=kind, person=p, date="1850", place=brest)
    return root


@pytest.mark.parametrize("width", [1, 3])
def test_queries_bounded_by_generation_not_by_person(client, django_assert_max_num_queries, width):
    depth = 3
    root = build_descendance(width, depth)

    # Personne (1), descendants (2 par génération), unions de la lignée (1), événements
    # principaux (2), tous les événements des personnes (1) et des unions (1).
    with django_assert_max_num_queries(1 + 2 * depth + 3 + 2):
        timeline = get_timeline(client, root, descendants=depth)

    lineage = [p for p in timeline["persons"] if p["generations"]]
    assert len(lineage) == 1 + width + width**2 + width**3
    assert all(len(p["events"]) == 3 for p in timeline["persons"])
    assert all(len(u["events"]) == 2 for u in timeline["unions"])
