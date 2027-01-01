"""Tests du voisinage familial pour le graphe en réseau (services.network)."""

import pytest

from apps.genealogy import services
from apps.genealogy.models import Event, Filiation, Person, Union

pytestmark = pytest.mark.django_db

BIO = Filiation.Kind.BIOLOGICAL
ADOPTED = Filiation.Kind.ADOPTED
FOSTER = Filiation.Kind.FOSTER
UNKNOWN = Filiation.Kind.UNKNOWN


def person(name: str) -> Person:
    return Person.objects.create(given_names=name)


def union(partner1: Person | None, partner2: Person | None, *kids: Person, kind=BIO) -> Union:
    u = Union.objects.create(partner1=partner1, partner2=partner2)
    for kid in kids:
        Filiation.objects.create(child=kid, union=u, kind=kind)
    return u


def degrees(network) -> dict[str, int]:
    return {network.people[pk].given_names: d for pk, d in network.degrees.items()}


def names(network, ids) -> set[str]:
    return {network.people[pk].given_names for pk in ids}


@pytest.fixture
def family():
    """Gp et Gm ont Jean et Oncle. Jean et Marie ont Paul et Léa ; Jean, remarié avec
    Claire, a Tom. Paul et Anne ont Zoé. Les parents de Marie sont Mp et Mm."""
    p = {n: person(n) for n in ("Gp", "Gm", "Jean", "Oncle", "Marie", "Mp", "Mm", "Claire")}
    p.update({n: person(n) for n in ("Paul", "Léa", "Tom", "Anne", "Zoé")})
    union(p["Gp"], p["Gm"], p["Jean"], p["Oncle"])
    union(p["Mp"], p["Mm"], p["Marie"])
    union(p["Jean"], p["Marie"], p["Paul"], p["Léa"])
    union(p["Jean"], p["Claire"], p["Tom"])
    union(p["Paul"], p["Anne"], p["Zoé"])
    return p


# Degrés


def test_degree_counts_parent_child_and_partner_hops(family):
    network = services.network(family["Paul"], 2)

    assert degrees(network) == {
        "Paul": 0,
        "Jean": 1,
        "Marie": 1,
        "Anne": 1,
        "Zoé": 1,
        # Frère et sœur, demi-frère par le père, grands-parents, belle-mère.
        "Léa": 2,
        "Tom": 2,
        "Gp": 2,
        "Gm": 2,
        "Mp": 2,
        "Mm": 2,
        "Claire": 2,
    }
    assert "Oncle" not in degrees(network)  # trois sauts : père, grand-père, oncle


def test_zero_degrees_gives_the_person_alone(family):
    network = services.network(family["Paul"], 0)

    assert degrees(network) == {"Paul": 0}
    assert network.unions == {}
    assert network.filiations == []
    assert network.expandable == {family["Paul"].pk}


def test_negative_degrees_are_refused(family):
    with pytest.raises(ValueError, match="degrés"):
        services.network(family["Paul"], -1)


def test_implex_keeps_the_shortest_distance():
    """Cousins germains mariés : leur grand-père commun est à deux sauts de leur enfant
    par ses deux parents ; il n'apparaît qu'une fois."""
    gp, f1, f2, c1, c2, kid = (person(n) for n in ("Gp", "F1", "F2", "C1", "C2", "Enfant"))
    union(gp, None, f1, f2)
    union(f1, None, c1)
    union(f2, None, c2)
    union(c1, c2, kid)

    network = services.network(kid, 3)

    assert degrees(network) == {"Enfant": 0, "C1": 1, "C2": 1, "F1": 2, "F2": 2, "Gp": 3}


def test_siblings_without_known_parent_are_not_linked():
    """Issus d'une union aux deux partenaires inconnus : l'union et la filiation de la
    personne sont là, pas l'autre enfant (aucun parent par qui passer)."""
    paul, lea = person("Paul"), person("Léa")
    u = union(None, None, paul, lea)

    network = services.network(paul, 5)

    assert degrees(network) == {"Paul": 0}
    assert list(network.unions) == [u.pk]
    assert [(f.child_id, f.union_id) for f in network.filiations] == [(paul.pk, u.pk)]
    assert network.expandable == set()


def test_isolated_person():
    seul = person("Seul")

    network = services.network(seul, 3)

    assert degrees(network) == {"Seul": 0}
    assert (network.unions, network.filiations, network.expandable) == ({}, [], set())


def test_childless_union_and_unknown_partner():
    jean, marie, paul = person("Jean"), person("Marie"), person("Paul")
    childless = union(jean, marie)
    single = union(jean, None, paul)

    network = services.network(jean, 1)

    assert degrees(network) == {"Jean": 0, "Marie": 1, "Paul": 1}
    assert set(network.unions) == {childless.pk, single.pk}
    assert [f.child_id for f in network.filiations] == [paul.pk]


def test_filiations_of_every_kind_are_hops():
    child = person("Enfant")
    bio, adoptive, foster, unknown = (person(n) for n in ("Bio", "Adoptif", "Accueil", "Inconnu"))
    union(bio, None, child)
    union(adoptive, None, child, kind=ADOPTED)
    union(foster, None, child, kind=FOSTER)
    union(unknown, None, child, kind=UNKNOWN)

    network = services.network(child, 1)

    assert set(degrees(network)) == {"Enfant", "Bio", "Adoptif", "Accueil", "Inconnu"}
    assert sorted(f.kind for f in network.filiations) == sorted([BIO, ADOPTED, FOSTER, UNKNOWN])


# Liens retenus


def test_links_only_between_people_of_the_network(family):
    """Au bord du réseau : l'union de Jean et Claire n'y est pas (Claire est à deux
    sauts), ni la filiation de Tom ; Jean, Marie et Zoé ont des proches hors du réseau."""
    p = family

    network = services.network(p["Paul"], 1)

    assert set(degrees(network)) == {"Paul", "Jean", "Marie", "Anne", "Zoé"}
    partners = {
        frozenset(names(network, [u.partner1_id, u.partner2_id])) for u in network.unions.values()
    }
    assert partners == {frozenset({"Jean", "Marie"}), frozenset({"Paul", "Anne"})}
    assert names(network, [f.child_id for f in network.filiations]) == {"Paul", "Zoé"}
    assert names(network, network.expandable) == {"Jean", "Marie"}


def test_links_between_people_of_the_last_degree_are_given():
    """Les deux parents de Paul sont au dernier degré par deux chemins différents : leur
    union, qui les relie entre eux, est bien là."""
    paul, jean, marie, ami = person("Paul"), person("Jean"), person("Marie"), person("Ami")
    u = union(jean, marie, paul)
    union(ami, None, jean)

    network = services.network(ami, 2)

    assert degrees(network) == {"Ami": 0, "Jean": 1, "Paul": 2, "Marie": 2}
    assert u.pk in network.unions
    assert names(network, network.expandable) == set()


def test_accidental_cycle_does_not_loop():
    """Données incohérentes : une personne parent de son propre parent."""
    a, b = person("A"), person("B")
    union(a, None, b)
    union(b, None, a)

    network = services.network(a, 10)

    assert degrees(network) == {"A": 0, "B": 1}


# Toute la base et limite


def test_whole_base(family):
    network = services.network()

    assert network.root is None
    assert network.degrees == {}
    assert len(network.people) == Person.objects.count()
    assert len(network.unions) == Union.objects.count()
    assert len(network.filiations) == Filiation.objects.count()
    assert network.expandable == set()
    assert not network.truncated


def test_whole_base_limit_keeps_the_first_ids(family):
    network = services.network(limit=3)

    assert network.truncated
    assert names(network, network.people) == {"Gp", "Gm", "Jean"}
    assert [(u.partner1_id, u.partner2_id) for u in network.unions.values()] == [
        (family["Gp"].pk, family["Gm"].pk)
    ]
    assert names(network, [f.child_id for f in network.filiations]) == {"Jean"}
    # Oncle, frère de Jean, et l'épouse de Jean sont hors du réseau.
    assert names(network, network.expandable) == {"Gp", "Gm", "Jean"}


def test_limit_keeps_the_closest_people(family):
    network = services.network(family["Paul"], 5, limit=6)

    assert network.truncated
    # Paul, ses quatre proches à un saut, puis le premier saisi à deux sauts (Gp).
    assert degrees(network) == {"Paul": 0, "Jean": 1, "Marie": 1, "Anne": 1, "Zoé": 1, "Gp": 2}
    assert "Jean" in names(network, network.expandable)


def test_limit_not_reached(family):
    assert not services.network(family["Paul"], 1, limit=5).truncated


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
def test_queries_bounded_by_degree_not_by_person(django_assert_max_num_queries, width):
    root = build_family(width, 4)
    degrees_ = 3

    # Trois par degré, trois pour les liens du dernier degré, deux pour les événements.
    with django_assert_max_num_queries(3 * degrees_ + 3 + 2):
        network = services.network(root, degrees_)
    with django_assert_max_num_queries(0):
        for p in network.people.values():
            _ = (p.birth, p.death)
        for u in network.unions.values():
            _ = u.marriage
    # Descendants sur trois générations et leurs conjoints (un saut de plus) : Racine,
    # puis à chaque génération g ≤ 3, width**g enfants ; les conjoints de la génération
    # g sont à g + 1 sauts (jusqu'à 3).
    assert len(network.people) == sum(width**g for g in range(4)) + sum(width**g for g in range(3))

    # Toute la base : un nombre fixe.
    with django_assert_max_num_queries(5):
        everything = services.network()
    assert len(everything.people) == Person.objects.count()


@pytest.mark.parametrize("width", [1, 3])
def test_known_degrees_queries_are_bounded_by_degree(django_assert_num_queries, width):
    root = build_family(width, 4)
    expected = max(services.network(root, 50).degrees.values())

    # Trois requêtes par degré, plus trois pour constater la fin.
    with django_assert_num_queries(3 * expected + 3):
        assert services.known_degrees(root) == expected


def test_known_degrees_of_a_person_alone_or_in_a_cycle():
    alone = Person.objects.create(given_names="Seul")
    assert services.known_degrees(alone) == 0

    a, b = (Person.objects.create(given_names=n) for n in "AB")
    for parent, child in ((a, b), (b, a)):
        union = Union.objects.create(partner1=parent)
        Filiation.objects.create(child=child, union=union)
    assert services.known_degrees(a) == 1
