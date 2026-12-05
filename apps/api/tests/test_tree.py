"""Tests du point d'accès « arbre centré sur une personne » (/api/v1/arbre/{id})."""

import pytest

from apps.api.api import MAX_GENERATIONS
from apps.genealogy.dates import parse_gedcom_date
from apps.genealogy.models import Event, Filiation, Person, Place, Union

pytestmark = pytest.mark.django_db

BIO = Filiation.Kind.BIOLOGICAL
ADOPTED = Filiation.Kind.ADOPTED


def person(name: str) -> Person:
    return Person.objects.create(given_names=name)


def union(partner1: Person | None, partner2: Person | None, *kids: Person, kind=BIO) -> Union:
    u = Union.objects.create(partner1=partner1, partner2=partner2)
    for kid in kids:
        Filiation.objects.create(child=kid, union=u, kind=kind)
    return u


def get_tree(client, root: Person, **params) -> dict:
    response = client.get(f"/api/v1/arbre/{root.pk}", params)
    assert response.status_code == 200, response.content
    return response.json()


def by_name(tree: dict) -> dict[str, dict]:
    return {p["given_names"]: p for p in tree["persons"]}


def generations(tree: dict) -> dict[str, list[int]]:
    return {name: p["generations"] for name, p in by_name(tree).items()}


# Dates incertaines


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
            "à partir de mars 1820",
            {"qualifier": "from", "min": "1820-03-01", "max": None, "precision": "month"},
            id="a-partir-de",
        ),
        pytest.param(
            parse_gedcom_date("@#DJULIAN@ 1700"),
            {"qualifier": "uninterpreted", "interpreted": False, "sort": None, "min": None},
            id="autre-calendrier",
        ),
    ],
)
def test_uncertain_dates(client, value, expected):
    jean = person("Jean")
    Event.objects.create(kind=Event.Kind.BIRTH, person=jean, date=value)

    date = by_name(get_tree(client, jean))["Jean"]["birth"]["date"]

    assert {key: date[key] for key in expected} == expected


def test_old_years_are_written_with_four_digits(client):
    jean = person("Jean")
    Event.objects.create(kind=Event.Kind.BIRTH, person=jean, date="12 mars 850")

    date = by_name(get_tree(client, jean))["Jean"]["birth"]["date"]

    assert (date["min"], date["max"]) == ("0850-03-12", "0850-03-12")


def test_birth_prefers_birth_over_baptism(client):
    jean = person("Jean")
    Event.objects.create(kind=Event.Kind.BAPTISM, person=jean, date="1850")
    Event.objects.create(kind=Event.Kind.BIRTH, person=jean)  # sans date : reste la naissance

    birth = by_name(get_tree(client, jean))["Jean"]["birth"]

    assert (birth["kind"], birth["date"]) == ("birth", None)


# Partenaires et filiations


def test_unknown_partner_is_null(client):
    marie, paul = person("Marie"), person("Paul")
    u = union(None, marie, paul)

    tree = get_tree(client, paul)

    assert tree["unions"] == [
        {"id": u.pk, "partners": [None, marie.pk], "kind": "unknown", "marriage": None}
    ]
    assert set(by_name(tree)) == {"Marie", "Paul"}


def test_adoption_shows_both_families(client):
    jean, marie, luc, anne, paul = (person(n) for n in ("Jean", "Marie", "Luc", "Anne", "Paul"))
    bio = union(jean, marie, paul)
    adoptive = union(luc, anne, paul, kind=ADOPTED)

    tree = get_tree(client, paul)

    assert tree["filiations"] == [
        {"child": paul.pk, "union": bio.pk, "kind": "biological"},
        {"child": paul.pk, "union": adoptive.pk, "kind": "adopted"},
    ]
    assert generations(tree) == {"Jean": [1], "Marie": [1], "Luc": [1], "Anne": [1], "Paul": [0]}


def test_partners_of_the_lineage_are_included(client):
    """Toutes les unions de la lignée et l'autre partenaire, même hors lignée ; pas les
    enfants d'une union hors du chemin de la lignée."""
    jean, marie, claire, demi, paul, anne, lea, bruno = (
        person(n) for n in ("Jean", "Marie", "Claire", "Demi", "Paul", "Anne", "Léa", "Bruno")
    )
    union(jean, marie, paul)
    second = union(jean, claire, demi)  # remariage d'un ascendant
    union(paul, anne, lea)
    last = union(lea, bruno)  # union de la dernière génération descendue

    tree = get_tree(client, paul, ascendants=1, descendants=1)

    assert generations(tree) == {
        "Jean": [1],
        "Marie": [1],
        "Claire": [],
        "Paul": [0],
        "Anne": [],
        "Léa": [-1],
        "Bruno": [],
    }
    union_ids = {u["id"] for u in tree["unions"]}
    assert {second.pk, last.pk} <= union_ids
    assert demi.pk not in {f["child"] for f in tree["filiations"]}


def test_partner_who_is_also_in_the_lineage_keeps_its_generations(client):
    """Deux descendants mariés entre eux : chacun garde sa génération."""
    root, c1, c2, x, y, e, f = (person(n) for n in ("Racine", "C1", "C2", "X", "Y", "E", "F"))
    union(root, None, c1, c2)
    union(c1, x, e)
    union(c2, y, f)
    union(e, f)

    tree = get_tree(client, root, ascendants=0, descendants=2)

    assert generations(tree)["E"] == [-2]
    assert generations(tree)["F"] == [-2]


# Implexes


def test_ancestor_implex_appears_once(client):
    """Mariage entre cousins germains : les arrière-grands-parents communs, deux fois
    ancêtres, n'apparaissent qu'une fois."""
    a, b, c, d, x, y, e, f, g = (person(n) for n in "ABCDXYEFG")
    union(a, b, c, d)
    union(c, x, e)
    union(d, y, f)
    union(e, f, g)

    tree = get_tree(client, g, ascendants=3, descendants=0)

    names = [p["given_names"] for p in tree["persons"]]
    assert sorted(names) == sorted("ABCDXYEFG")
    flags = {name: p["implex"] for name, p in by_name(tree).items()}
    assert flags == {n: n in "AB" for n in "ABCDXYEFG"}
    assert generations(tree)["A"] == [3]


def test_implex_at_two_generations(client):
    """Mariage d'un oncle et de sa nièce : leur ancêtre commun l'est à deux distances."""
    a, b, x, c, d = (person(n) for n in "ABXCD")
    union(a, None, b, x)
    union(b, None, c)
    union(c, x, d)  # X est l'oncle de C

    by = by_name(get_tree(client, d, ascendants=3, descendants=0))

    assert (by["A"]["generations"], by["A"]["implex"]) == ([2, 3], True)
    assert (by["X"]["generations"], by["X"]["implex"]) == ([1], False)


def test_descendant_implex(client):
    root, c1, c2, e, f, g = (person(n) for n in ("Racine", "C1", "C2", "E", "F", "G"))
    union(root, None, c1, c2)
    union(c1, None, e)
    union(c2, None, f)
    union(e, f, g)

    by = by_name(get_tree(client, root, ascendants=0, descendants=3))

    assert (by["G"]["generations"], by["G"]["implex"]) == ([-3], True)
    assert by["E"]["implex"] is False


# Limites des générations


def chain(length: int) -> list[Person]:
    """Une lignée de ``length`` personnes, de la plus ancienne à la plus récente."""
    people = [person(f"P{i}") for i in range(length)]
    for parent, child in zip(people, people[1:], strict=False):
        union(parent, None, child)
    return people


def test_generation_limits(client):
    people = chain(5)

    tree = get_tree(client, people[2], ascendants=1, descendants=1)

    assert generations(tree) == {"P1": [1], "P2": [0], "P3": [-1]}


def test_zero_generations_gives_the_person_and_its_partners(client):
    jean, marie, paul = person("Jean"), person("Marie"), person("Paul")
    union(jean, marie, paul)

    tree = get_tree(client, jean, ascendants=0, descendants=0)

    assert generations(tree) == {"Jean": [0], "Marie": []}
    assert tree["filiations"] == []


def test_defaults_and_maximum(client):
    people = chain(2 * MAX_GENERATIONS + 3)
    middle = people[MAX_GENERATIONS + 1]

    default = get_tree(client, middle)
    maximum = get_tree(client, middle, ascendants=MAX_GENERATIONS, descendants=MAX_GENERATIONS)

    assert (default["ancestors"], default["descendants"]) == (3, 3)
    assert len(default["persons"]) == 7
    assert len(maximum["persons"]) == 2 * MAX_GENERATIONS + 1


# Erreurs


@pytest.mark.parametrize(
    ("params", "parameter", "message"),
    [
        ({"ascendants": "11"}, "ascendants", "doit être inférieur ou égal à 10."),
        ({"descendants": "-1"}, "descendants", "doit être supérieur ou égal à 0."),
        ({"ascendants": "deux"}, "ascendants", "doit être un nombre entier."),
        ({"descendants": "1.5"}, "descendants", "doit être un nombre entier."),
    ],
)
def test_invalid_parameters(client, params, parameter, message):
    jean = person("Jean")

    response = client.get(f"/api/v1/arbre/{jean.pk}", params)

    assert response.status_code == 422
    assert response.json() == {
        "detail": f"Paramètres invalides : « {parameter} » {message}",
        "errors": [{"parameter": parameter, "message": message}],
    }


def test_invalid_identifier(client):
    response = client.get("/api/v1/arbre/abc")

    assert response.status_code == 422
    assert response.json()["errors"] == [
        {"parameter": "person_id", "message": "doit être un nombre entier."}
    ]


def test_unknown_person_is_a_json_404(client):
    response = client.get("/api/v1/arbre/999999")

    assert response.status_code == 404
    assert response.json() == {"detail": "Aucune personne n'a l'identifiant 999999."}


# Nombre de requêtes


def build_tree(width: int, depth: int) -> Person:
    """Une personne centrale avec ``depth`` générations d'ascendants complètes (deux
    parents chacun) et ``depth`` générations de descendants, ``width`` enfants par union ;
    chaque personne a naissance et décès, chaque union un mariage, tous avec un lieu."""
    place = Place.objects.create(name="Brest")
    count = [0]

    def new() -> Person:
        count[0] += 1
        p = person(f"P{count[0]}")
        Event.objects.create(kind=Event.Kind.BIRTH, person=p, date="vers 1850", place=place)
        Event.objects.create(kind=Event.Kind.DEATH, person=p, date="1900", place=place)
        return p

    def wed(a: Person, b: Person, *kids: Person) -> None:
        u = union(a, b, *kids)
        Event.objects.create(kind=Event.Kind.MARRIAGE, union=u, date="1870", place=place)

    root = new()
    level = [root]
    for _ in range(depth):
        parents = []
        for child in level:
            father, mother = new(), new()
            wed(father, mother, child)
            parents += [father, mother]
        level = parents
    level = [root]
    for _ in range(depth):
        children = []
        for parent in level:
            kids = [new() for _ in range(width)]
            wed(parent, new(), *kids)
            children += kids
        level = children
    return root


# Fratrie


@pytest.fixture
def family():
    """Jean et Marie ont Paul (personne centrale) et Léa ; Jean et Claire ont Tom (demi-frère
    de Paul) ; Jean et Marie ont adopté Zoé ; Marie a eu Hugo d'une union au père inconnu."""
    names = ("Jean", "Marie", "Claire", "Paul", "Léa", "Tom", "Zoé", "Hugo", "Anne")
    p = {name: person(name) for name in names}
    parents = union(p["Jean"], p["Marie"], p["Paul"], p["Léa"])
    Filiation.objects.create(child=p["Zoé"], union=parents, kind=ADOPTED)
    union(p["Jean"], p["Claire"], p["Tom"])
    union(p["Marie"], None, p["Hugo"])
    union(p["Léa"], p["Anne"])  # conjointe d'une sœur : pas dans l'arbre
    return p


def test_siblings_are_absent_by_default(client, family):
    tree = get_tree(client, family["Paul"], ascendants=1, descendants=0)
    assert tree["siblings"] is False
    assert {"Léa", "Tom", "Zoé", "Hugo"}.isdisjoint(by_name(tree))
    assert all(p["sibling"] is None for p in tree["persons"])


def test_siblings_with_their_kind_and_filiations(client, family):
    tree = get_tree(client, family["Paul"], ascendants=1, descendants=0, fratrie="true")
    people = by_name(tree)
    assert tree["siblings"] is True
    assert {name: people[name]["sibling"] for name in ("Léa", "Tom", "Zoé", "Hugo")} == {
        "Léa": "full",
        "Tom": "half",
        "Zoé": "adoptive",
        "Hugo": "half",
    }
    assert people["Paul"]["sibling"] is None
    assert people["Tom"]["generations"] == [0]
    assert "Anne" not in people
    # Chaque frère ou sœur est relié à son union, présente avec ses partenaires.
    ids = {p["id"]: name for name, p in people.items()}
    unions = {u["id"]: u for u in tree["unions"]}
    parents_of = {}
    for f in tree["filiations"]:
        partners = {ids.get(pk) for pk in unions[f["union"]]["partners"]}
        parents_of[ids[f["child"]]] = partners
    assert parents_of["Tom"] == {"Jean", "Claire"}
    assert parents_of["Hugo"] == {"Marie", None}
    assert parents_of["Léa"] == parents_of["Paul"] == {"Jean", "Marie"}


def test_siblings_without_ancestors_keep_the_link_through_the_parents(client, family):
    tree = get_tree(client, family["Paul"], ascendants=0, descendants=0, fratrie="true")
    people = by_name(tree)
    ids = {p["id"]: name for name, p in people.items()}
    children = {ids[f["child"]] for f in tree["filiations"]}
    assert children == {"Paul", "Léa", "Tom", "Zoé", "Hugo"}
    # Les parents sont là, comme partenaires des unions, sans génération.
    assert people["Jean"]["generations"] == []
    assert people["Claire"]["generations"] == []


def test_person_without_siblings(client):
    paul = person("Paul")
    tree = get_tree(client, paul, fratrie="true")
    assert [p["given_names"] for p in tree["persons"]] == ["Paul"]


@pytest.mark.parametrize("width", [1, 3])
def test_queries_bounded_by_generation_not_by_person(client, django_assert_max_num_queries, width):
    depth = 3
    root = build_tree(width, depth)

    # Personne centrale (1), ascendants (1 par génération), descendants (2 par
    # génération), unions de la lignée (1), événements des personnes et des unions (2).
    with django_assert_max_num_queries(1 + depth + 2 * depth + 3):
        tree = get_tree(client, root, ascendants=depth, descendants=depth)
    # La fratrie ajoute trois requêtes, quel que soit son nombre.
    with django_assert_max_num_queries(1 + depth + 2 * depth + 3 + 3):
        get_tree(client, root, ascendants=depth, descendants=depth, fratrie="true")

    lineage = [p for p in tree["persons"] if p["generations"]]
    assert len(lineage) == 1 + (2 + 4 + 8) + (width + width**2 + width**3)
    assert all(p["birth"]["place"]["name"] == "Brest" for p in tree["persons"])
    assert all(u["marriage"]["date"]["text"] == "1870" for u in tree["unions"])
