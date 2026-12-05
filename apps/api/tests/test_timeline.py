"""Tests du point d'accès de la frise (/api/v1/frise/{id})."""

import pytest

from apps.api.api import MAX_GENERATIONS
from apps.genealogy.dates import parse_gedcom_date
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


# Dates


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(
            "avant 1900",
            {"qualifier": "before", "min": None, "max": "1899-12-31", "precision": "year"},
            id="avant",
        ),
        pytest.param(
            "de 1820 à 1825",
            {"qualifier": "from_to", "min": "1820-01-01", "max": "1825-12-31"},
            id="periode",
        ),
        pytest.param(
            parse_gedcom_date("@#DJULIAN@ 1700"),
            {"qualifier": "uninterpreted", "interpreted": False, "sort": None, "min": None},
            id="autre-calendrier",
        ),
    ],
)
def test_uncertain_and_uninterpreted_dates_are_kept(client, value, expected):
    jean = person("Jean")
    Event.objects.create(kind=Event.Kind.OCCUPATION, person=jean, date=value)

    events = by_name(get_timeline(client, jean))["Jean"]["events"]

    assert len(events) == 1
    assert {key: events[0]["date"][key] for key in expected} == expected


def test_events_without_date_come_last(client):
    jean = person("Jean")
    Event.objects.create(kind=Event.Kind.RESIDENCE, person=jean)
    Event.objects.create(kind=Event.Kind.DEATH, person=jean, date="1900")
    Event.objects.create(kind=Event.Kind.BIRTH, person=jean, date="1850")

    events = by_name(get_timeline(client, jean))["Jean"]["events"]

    assert [(e["kind"], e["date"] and e["date"]["text"]) for e in events] == [
        ("birth", "1850"),
        ("death", "1900"),
        ("residence", None),
    ]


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


def test_life_span_falls_back_on_baptism_and_burial(client):
    jean = person("Jean")
    Event.objects.create(kind=Event.Kind.BAPTISM, person=jean, date="1850")
    Event.objects.create(kind=Event.Kind.BURIAL, person=jean, date="1900")

    jean_json = by_name(get_timeline(client, jean))["Jean"]

    assert (jean_json["birth"]["kind"], jean_json["death"]["kind"]) == ("baptism", "burial")


# Descendance et conjoints


def test_descendants_partners_and_links_to_parents(client):
    jean, marie, paul, anne, tom = (person(n) for n in ("Jean", "Marie", "Paul", "Anne", "Tom"))
    u1 = union(jean, marie, paul)
    u2 = union(paul, anne, tom)

    timeline = get_timeline(client, jean, descendants=2)
    people = by_name(timeline)

    assert {name: p["generations"] for name, p in people.items()} == {
        "Jean": [0],
        "Marie": [],
        "Paul": [-1],
        "Anne": [],
        "Tom": [-2],
    }
    assert [u["id"] for u in timeline["unions"]] == [u1.pk, u2.pk]
    assert timeline["filiations"] == [
        {"child": paul.pk, "union": u1.pk, "kind": "biological"},
        {"child": tom.pk, "union": u2.pk, "kind": "biological"},
    ]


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
        ({"descendants": "deux"}, "descendants", "doit être un nombre entier."),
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


def test_unknown_person_is_a_json_404(client):
    response = client.get("/api/v1/frise/999999")

    assert response.status_code == 404
    assert response.json() == {"detail": "Aucune personne n'a l'identifiant 999999."}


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
