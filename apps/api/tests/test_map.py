"""Tests du point d'accès de la carte (/api/v1/carte)."""

from decimal import Decimal

import pytest

from apps.api.api import DEFAULT_MAP_LIMIT, MAX_GENERATIONS, MAX_MAP_LIMIT
from apps.genealogy.models import Event, EventParticipant, Filiation, Person, Place, Union

pytestmark = pytest.mark.django_db

BIRTH, DEATH, MARRIAGE = Event.Kind.BIRTH, Event.Kind.DEATH, Event.Kind.MARRIAGE


def person(name: str) -> Person:
    return Person.objects.create(given_names=name)


def union(partner1: Person | None, partner2: Person | None, *kids: Person) -> Union:
    u = Union.objects.create(partner1=partner1, partner2=partner2)
    for kid in kids:
        Filiation.objects.create(child=kid, union=u)
    return u


def place(name: str, parent: Place | None = None, located: bool = False) -> Place:
    if not located:
        return Place.objects.create(name=name, parent=parent)
    return Place.objects.create(
        name=name,
        parent=parent,
        latitude=Decimal("48.4"),
        longitude=Decimal("-4.5"),
        coordinates_source=Place.CoordinatesSource.IMPORTED,
    )


def get_map(client, **params) -> dict:
    response = client.get("/api/v1/carte", params)
    assert response.status_code == 200, response.content
    return response.json()


def event_ids(result: dict) -> set[int]:
    return {e["id"] for e in result["events"]}


@pytest.fixture
def brest():
    return place("Brest", place("Finistère"), located=True)


# Toute la base


def test_whole_base_without_filter(client, brest):
    jean, marie = person("Jean"), person("Marie")
    births = {
        Event.objects.create(kind=BIRTH, person=p, date="1850", place=brest).pk
        for p in (jean, marie)
    }

    result = get_map(client)

    assert result["filter"] is None
    assert event_ids(result) == births
    assert [p["id"] for p in result["persons"]] == [jean.pk, marie.pk]
    assert result["summary"]["limit"] == DEFAULT_MAP_LIMIT


def test_empty_base(client):
    result = get_map(client)

    assert (result["places"], result["events"], result["persons"], result["unions"]) == (
        [],
        [],
        [],
        [],
    )
    assert result["summary"] == {
        "located": 0,
        "approximate": 0,
        "without_place": 0,
        "without_coordinates": 0,
        "limit": DEFAULT_MAP_LIMIT,
        "truncated": False,
    }


def test_limit_truncates_the_most_recent_events(client, brest):
    jean = person("Jean")
    first = Event.objects.create(kind=BIRTH, person=jean, date="1850", place=brest)
    Event.objects.create(kind=DEATH, person=jean, date="1900", place=brest)

    result = get_map(client, limite=1)

    assert event_ids(result) == {first.pk}
    assert result["summary"]["truncated"] is True


# Repli sur le lieu englobant


def test_place_without_any_located_ancestor_is_counted_but_not_shown(client):
    jean = person("Jean")
    Event.objects.create(kind=BIRTH, person=jean, date="1850", place=place("Ys", place("Lyonesse")))
    Event.objects.create(kind=DEATH, person=jean, date="1900")

    result = get_map(client)

    assert result["events"] == []
    assert result["places"] == []
    assert result["persons"] == []
    assert (result["summary"]["without_coordinates"], result["summary"]["without_place"]) == (1, 1)


def test_unknown_place_kind_is_null(client):
    jean = person("Jean")
    ys = place("Ys", located=True)
    Event.objects.create(kind=BIRTH, person=jean, place=ys)

    [p] = get_map(client)["places"]

    assert (p["kind"], p["coordinates_source"], p["full_name"]) == (None, "imported", "Ys")


# Dates


def test_undated_and_uninterpreted_events_are_on_the_map_last(client, brest):
    jean = person("Jean")
    undated = Event.objects.create(kind=Event.Kind.RESIDENCE, person=jean, place=brest)
    uninterpreted = Event.objects.create(
        kind=Event.Kind.OCCUPATION, person=jean, date="(an XII)", place=brest
    )
    birth = Event.objects.create(kind=BIRTH, person=jean, date="vers 1850", place=brest)

    events = get_map(client)["events"]

    assert [e["id"] for e in events] == [birth.pk, undated.pk, uninterpreted.pk]
    assert events[0]["date"]["qualifier"] == "about"
    assert events[1]["date"] is None
    assert events[2]["date"]["interpreted"] is False


# Filtres


@pytest.fixture
def lineage(brest):
    """Grand-père → Père → Paul (marié à Conjointe) → Fils ; chacun naît à Brest."""
    names = ("Grand-père", "Père", "Paul", "Conjointe", "Fils")
    p = {n: person(n) for n in names}
    union(p["Grand-père"], None, p["Père"])
    union(p["Père"], None, p["Paul"])
    p["union"] = union(p["Paul"], p["Conjointe"], p["Fils"])
    p["births"] = {
        n: Event.objects.create(kind=BIRTH, person=p[n], date="1900", place=brest).pk for n in names
    }
    p["wedding"] = Event.objects.create(
        kind=MARRIAGE, union=p["union"], date="1925", place=brest
    ).pk
    return p


@pytest.mark.parametrize(
    ("params", "expected", "branch"),
    [
        ({"branche": "ascendants", "generations": 1}, ["Père", "Paul"], "ancestors"),
        ({"branche": "descendants", "generations": 1}, ["Paul", "Fils"], "descendants"),
        ({"generations": 2}, ["Grand-père", "Père", "Paul", "Fils"], None),
        ({"generations": 0}, ["Paul"], None),
    ],
)
def test_filter_by_person_and_branch(client, lineage, params, expected, branch):
    result = get_map(client, personne=lineage["Paul"].pk, **params)

    # Le mariage de Paul en est toujours ; la naissance de sa conjointe jamais.
    assert event_ids(result) == {lineage["births"][n] for n in expected} | {lineage["wedding"]}
    assert result["filter"] == {
        "person": lineage["Paul"].pk,
        "branch": branch,
        "generations": params["generations"],
    }
    assert [u["id"] for u in result["unions"]] == [lineage["union"].pk]
    assert "Conjointe" in {p["given_names"] for p in result["persons"]}


def test_filter_default_generations(client, lineage):
    result = get_map(client, personne=lineage["Fils"].pk, branche="ascendants")

    assert result["filter"]["generations"] == 3
    # Toutes les naissances (Conjointe est la mère de Fils) et le mariage de ses parents.
    assert event_ids(result) == {*lineage["births"].values(), lineage["wedding"]}


def test_route_of_a_person_can_be_rebuilt(client):
    """Le parcours : les événements dont la personne est le sujet, ou dont l'union sujet
    la compte parmi ses partenaires, dans l'ordre de la réponse."""
    a, b, c = (place(n, located=True) for n in ("A", "B", "C"))
    jean, marie = person("Jean"), person("Marie")
    u = union(jean, marie)
    Event.objects.create(kind=DEATH, person=jean, date="1900", place=c)
    Event.objects.create(kind=MARRIAGE, union=u, date="1875", place=b)
    Event.objects.create(kind=BIRTH, person=jean, date="1850", place=a)
    EventParticipant.objects.create(
        event=Event.objects.get(kind=MARRIAGE), person=person("Témoin"), role="witness"
    )

    result = get_map(client, personne=jean.pk, generations=0)
    unions = {x["id"]: x["partners"] for x in result["unions"]}
    route = [
        e["located_at"]
        for e in result["events"]
        if e["person"] == jean.pk or (e["union"] and jean.pk in unions[e["union"]])
    ]

    assert route == [a.pk, b.pk, c.pk]
    # Chaque personne référencée est dans la liste, une seule fois.
    referenced = {e["person"] for e in result["events"] if e["person"]}
    referenced |= {p for e in result["events"] for p in (x["person"] for x in e["participants"])}
    referenced |= {p for partners in unions.values() for p in partners if p}
    ids = [p["id"] for p in result["persons"]]
    assert sorted(set(ids)) == ids
    assert set(ids) == referenced


# Erreurs


@pytest.mark.parametrize(
    ("params", "parameter", "message"),
    [
        (
            {"generations": "11", "personne": "1"},
            "generations",
            "doit être inférieur ou égal à 10.",
        ),
        ({"generations": "-1", "personne": "1"}, "generations", "doit être supérieur ou égal à 0."),
        ({"limite": "0"}, "limite", "doit être supérieur ou égal à 1."),
        (
            {"limite": str(MAX_MAP_LIMIT + 1)},
            "limite",
            f"doit être inférieur ou égal à {MAX_MAP_LIMIT}.",
        ),
        (
            {"branche": "cousins", "personne": "1"},
            "branche",
            "doit valoir « ascendants » ou « descendants ».",
        ),
        ({"branche": "ascendants"}, "branche", "n'est possible qu'avec « personne »."),
        ({"generations": "2"}, "generations", "n'est possible qu'avec « personne »."),
    ],
)
def test_invalid_parameters(client, params, parameter, message):
    response = client.get("/api/v1/carte", params)

    assert response.status_code == 422
    assert response.json() == {
        "detail": f"Paramètres invalides : « {parameter} » {message}",
        "errors": [{"parameter": parameter, "message": message}],
    }


def test_maximum_generations_is_accepted(client):
    jean = person("Jean")
    assert get_map(client, personne=jean.pk, generations=MAX_GENERATIONS)["events"] == []


# Nombre de requêtes


def build_family(width: int, depth: int) -> Person:
    """``depth`` générations de descendants, ``width`` enfants par couple. Chacun naît dans
    sa propre commune (sans coordonnées, repli sur le département) et meurt à Brest ; chaque
    mariage a un témoin."""
    finistere = place("Finistère", place("France"), located=True)
    brest = place("Brest", finistere, located=True)
    count = [0]

    def new(name: str) -> Person:
        count[0] += 1
        p = person(name)
        town = place(f"Commune {count[0]}", finistere)
        Event.objects.create(kind=BIRTH, person=p, date="1850", place=town)
        Event.objects.create(kind=DEATH, person=p, date="1900", place=brest)
        return p

    root = new("Racine")
    level = [root]
    for _ in range(depth):
        children = []
        for parent in level:
            kids = [new("Enfant") for _ in range(width)]
            u = union(parent, new("Conjoint"), *kids)
            wedding = Event.objects.create(kind=MARRIAGE, union=u, date="1875", place=brest)
            EventParticipant.objects.create(event=wedding, person=new("Témoin"), role="witness")
            children += kids
        level = children
    return root


@pytest.mark.parametrize("width", [1, 3])
def test_queries_constant_or_bounded_by_generation(client, django_assert_max_num_queries, width):
    depth = 3
    root = build_family(width, depth)

    # Décompte sans lieu, événements, participants, événements principaux (2).
    with django_assert_max_num_queries(6):
        everything = get_map(client)
    # Plus la personne (1), ses ascendants (1 : aucun) et descendants (2 par génération).
    with django_assert_max_num_queries(6 + 1 + 1 + 2 * depth):
        branch = get_map(client, personne=root.pk, branche="descendants", generations=depth)

    assert len(everything["events"]) == Event.objects.count()
    assert everything["summary"]["approximate"] == Person.objects.count()
    assert len(everything["places"]) == 2
    descendants = 1 + width + width**2 + width**3
    unions = width**0 + width + width**2
    assert len(branch["events"]) == 2 * descendants + unions


def test_filiations_of_the_people_born_on_the_map(client):
    """Les parents d'une personne née sur la carte sont donnés, même sans événement ; une
    filiation sans naissance ni baptême localisé ne l'est pas."""
    brest = Place.objects.create(
        name="Brest", latitude=48.39, longitude=-4.49, coordinates_source="manual"
    )
    mother, child, unborn = (Person.objects.create(given_names=n) for n in ("Marie", "Paul", "Luc"))
    union = Union.objects.create(partner1=None, partner2=mother)
    Filiation.objects.create(child=child, union=union, kind="adopted")
    Filiation.objects.create(child=unborn, union=union)
    Event.objects.create(person=child, kind="baptism", date="1900", place=brest)

    result = get_map(client)

    assert result["filiations"] == [
        {"child": child.pk, "union": union.pk, "kind": "adopted", "parents": [mother.pk]}
    ]
    assert [p["id"] for p in result["persons"]] == [mother.pk, child.pk]
