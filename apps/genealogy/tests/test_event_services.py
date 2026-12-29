"""Tests des services de la frise et de la carte (apps.genealogy.services) : événements de
la descendance, événements localisés et repli sur les lieux englobants."""

from decimal import Decimal

import pytest

from apps.genealogy import services
from apps.genealogy.models import Event, EventParticipant, Filiation, Person, Place, Union

pytestmark = pytest.mark.django_db

BIRTH, DEATH, MARRIAGE = Event.Kind.BIRTH, Event.Kind.DEATH, Event.Kind.MARRIAGE
OCCUPATION, RESIDENCE = Event.Kind.OCCUPATION, Event.Kind.RESIDENCE
MANUAL = Place.CoordinatesSource.MANUAL


def person(name: str) -> Person:
    return Person.objects.create(given_names=name)


def union(partner1: Person | None, partner2: Person | None, *kids: Person) -> Union:
    u = Union.objects.create(partner1=partner1, partner2=partner2)
    for kid in kids:
        Filiation.objects.create(child=kid, union=u)
    return u


def place(name: str, parent: Place | None = None, located: bool = False) -> Place:
    coordinates = {"latitude": Decimal("48.4"), "longitude": Decimal("-4.5")} if located else {}
    source = MANUAL if located else ""
    return Place.objects.create(name=name, parent=parent, coordinates_source=source, **coordinates)


def event(kind, subject, date="", where=None) -> Event:
    target = {"union": subject} if isinstance(subject, Union) else {"person": subject}
    return Event.objects.create(kind=kind, date=date, place=where, **target)


def names(people) -> set[str]:
    return {p.given_names for p in people}


# Frise


@pytest.fixture
def family():
    """Jean épouse Marie : Paul et Léa. Paul vit avec Anne : Tom."""
    p = {n: person(n) for n in ("Jean", "Marie", "Paul", "Léa", "Anne", "Tom")}
    p["u_parents"] = union(p["Jean"], p["Marie"], p["Paul"], p["Léa"])
    p["u_paul"] = union(p["Paul"], p["Anne"], p["Tom"])
    return p


def test_timeline_gathers_all_events_in_chronological_order(family):
    jean = family["Jean"]
    death = event(DEATH, jean, "1910")
    undated = event(RESIDENCE, jean)
    birth = event(BIRTH, jean, "vers 1850")
    uninterpreted = event(OCCUPATION, jean, "(an XII)")
    work = event(OCCUPATION, jean, "1875")
    marriage = event(MARRIAGE, family["u_parents"], "1876")

    timeline = services.person_timeline(jean, 2)

    assert timeline.person_events[jean.pk] == [birth, work, death, undated, uninterpreted]
    assert timeline.union_events[family["u_parents"].pk] == [marriage]
    assert names(timeline.tree.people.values()) == {"Jean", "Marie", "Paul", "Léa", "Anne", "Tom"}
    assert names(timeline.tree.people[pk] for pk in timeline.tree.partners) == {"Marie", "Anne"}


def test_timeline_without_partner_events(family):
    event(BIRTH, family["Marie"], "1852")
    event(BIRTH, family["Paul"], "1877")

    timeline = services.person_timeline(family["Jean"], 1, with_partner_events=False)

    assert timeline.person_events[family["Marie"].pk] == []
    assert len(timeline.person_events[family["Paul"].pk]) == 1
    # La conjointe reste dans l'arbre : l'union la désigne.
    assert family["Marie"].pk in timeline.tree.people


def test_timeline_limited_in_generations(family):
    timeline = services.person_timeline(family["Jean"], 1)

    assert "Tom" not in names(timeline.tree.people.values())
    # L'union de la dernière génération est là (avec Anne), sans sa filiation vers Tom.
    assert family["u_paul"].pk in timeline.union_events


def test_timeline_with_ancestors(family):
    """Les ascendants sont dans la frise avec leurs événements et ceux de leur union."""
    paul = family["Paul"]
    jean = family["Jean"]
    birth = event(BIRTH, jean, "1850")
    marriage = event(MARRIAGE, family["u_parents"], "1876")

    timeline = services.person_timeline(paul, 1, ancestors_generations=1)

    assert {"Jean", "Marie", "Paul", "Anne", "Tom"} <= names(timeline.tree.people.values())
    assert timeline.person_events[jean.pk] == [birth]
    assert timeline.union_events[family["u_parents"].pk] == [marriage]
    assert set(timeline.tree.ancestors.nodes) == {paul.pk, jean.pk, family["Marie"].pk}


def build_descendance(depth: int, width: int) -> Person:
    """Une descendance sur ``depth`` générations, ``width`` enfants par couple ; chacun a
    trois événements datés, chaque union un mariage."""
    brest = place("Brest", located=True)
    root = person("Racine")
    level = [root]
    for _ in range(depth):
        children = []
        for parent in level:
            kids = [person("Enfant") for _ in range(width)]
            u = union(parent, person("Conjoint"), *kids)
            event(MARRIAGE, u, "1870", brest)
            children += kids
        level = children
    for p in Person.objects.all():
        for kind, date in ((BIRTH, "1850"), (OCCUPATION, "1870"), (DEATH, "1900")):
            event(kind, p, date, brest)
    return root


def test_timeline_queries_with_ancestors_add_one_per_generation(django_assert_max_num_queries):
    root = build_descendance(2, 2)
    child = Person.objects.filter(filiations__union__partner1=root).first()

    # Une requête par génération d'ascendants s'ajoute à celles de la descendance.
    with django_assert_max_num_queries(1 + 2 * 1 + 3 + 2):
        services.person_timeline(child, 1, ancestors_generations=1)


@pytest.mark.parametrize("width", [1, 3])
def test_timeline_queries_are_bounded_by_generation(django_assert_max_num_queries, width):
    root = build_descendance(3, width)

    # Descendants (2 par génération), unions de la lignée (1), événements principaux (2),
    # puis tous les événements des personnes (1) et des unions (1).
    with django_assert_max_num_queries(2 * 3 + 3 + 2):
        timeline = services.person_timeline(root, 3)
    with django_assert_max_num_queries(0):
        for p in timeline.tree.people.values():
            _ = (p.birth, p.death)
        for events in (*timeline.person_events.values(), *timeline.union_events.values()):
            for e in events:
                _ = e.place.name
    assert sum(map(len, timeline.person_events.values())) == 3 * len(timeline.tree.people)


# Carte : repli sur les lieux englobants


@pytest.fixture
def places():
    """France (localisée) > Bretagne > Finistère (localisé) > Brest (localisée) ; Quimper,
    dans le Finistère, sans coordonnées ; Atlantide, sans coordonnées ni lieu englobant."""
    france = place("France", located=True)
    bretagne = place("Bretagne", france)
    finistere = place("Finistère", bretagne, located=True)
    return {
        "France": france,
        "Finistère": finistere,
        "Brest": place("Brest", finistere, located=True),
        "Quimper": place("Quimper", finistere),
        "Atlantide": place("Atlantide"),
    }


def test_map_falls_back_on_the_nearest_located_place(places):
    jean = person("Jean")
    in_brest = event(BIRTH, jean, "1850", places["Brest"])
    in_quimper = event(DEATH, jean, "1900", places["Quimper"])
    nowhere = event(RESIDENCE, jean, "1880", places["Atlantide"])
    event(OCCUPATION, jean, "1870")  # sans lieu

    result = services.event_map()

    assert result.events == [in_brest, in_quimper]
    assert result.located_at == {in_brest.pk: places["Brest"], in_quimper.pk: places["Finistère"]}
    assert set(result.places) == {places["Brest"].pk, places["Finistère"].pk}
    assert (result.without_place, result.without_coordinates) == (1, 1)
    assert nowhere not in result.events
    assert not result.truncated


def test_map_loads_deep_place_hierarchies(django_assert_max_num_queries):
    """Au-delà de quatre niveaux, une requête de plus par tranche de quatre niveaux."""
    top = place("Niveau 0", located=True)
    current = top
    for level in range(1, 10):
        current = place(f"Niveau {level}", current)
    jean = person("Jean")
    e = event(BIRTH, jean, "1850", current)

    with django_assert_max_num_queries(5 + 2):
        result = services.event_map()
    with django_assert_max_num_queries(0):
        full_name = str(result.events[0].place)

    assert result.located_at[e.pk] == top
    assert full_name.startswith("Niveau 9, Niveau 8")
    assert full_name.endswith("Niveau 0")


def test_map_gathers_subjects_and_participants_once(places):
    jean, marie, temoin = person("Jean"), person("Marie"), person("Témoin")
    u = union(jean, marie)
    wedding = event(MARRIAGE, u, "1875", places["Brest"])
    event(BIRTH, jean, "1850", places["Brest"])
    EventParticipant.objects.create(event=wedding, person=temoin, role="witness")

    result = services.event_map()

    assert names(result.people.values()) == {"Jean", "Marie", "Témoin"}
    assert list(result.unions) == [u.pk]


def test_map_filtered_by_branch(places):
    """La lignée et les unions de ses membres ; pas les événements personnels des conjoints."""
    gp, pere, paul, conjointe, fils = (
        person(n) for n in ("Grand-père", "Père", "Paul", "Conjointe", "Fils")
    )
    union(gp, None, pere)
    union(pere, None, paul)
    u_paul = union(paul, conjointe, fils)
    brest = places["Brest"]
    ev = {p.given_names: event(BIRTH, p, "1900", brest) for p in (gp, pere, paul, conjointe, fils)}
    wedding = event(MARRIAGE, u_paul, "1920", brest)

    up = services.event_map(paul, ancestors_generations=1)
    down = services.event_map(paul, descendants_generations=1)
    both = services.event_map(paul, ancestors_generations=2, descendants_generations=1)
    alone = services.event_map(paul)

    assert set(up.events) == {ev["Père"], ev["Paul"], wedding}
    assert set(down.events) == {ev["Paul"], ev["Fils"], wedding}
    assert set(both.events) == {ev["Grand-père"], ev["Père"], ev["Paul"], ev["Fils"], wedding}
    assert set(alone.events) == {ev["Paul"], wedding}
    # La conjointe est référencée par l'union du mariage.
    assert "Conjointe" in names(alone.people.values())


def test_map_limit_keeps_the_oldest_events(places):
    jean = person("Jean")
    first = event(BIRTH, jean, "1850", places["Brest"])
    event(DEATH, jean, "1900", places["Brest"])

    result = services.event_map(limit=1)

    assert result.events == [first]
    assert result.truncated


@pytest.mark.parametrize("width", [1, 3])
def test_map_queries_are_constant(django_assert_max_num_queries, width):
    root = build_descendance(3, width)
    brest = Place.objects.get()
    for e in Event.objects.all():
        EventParticipant.objects.create(event=e, person=root, role="witness")
    Place.objects.filter(pk=brest.pk).update(latitude=None, longitude=None, coordinates_source="")
    brest.refresh_from_db()
    finistere = place("Finistère", located=True)
    Place.objects.filter(pk=brest.pk).update(parent=finistere)

    # Décompte sans lieu, événements, participants, filiations, événements principaux (2).
    with django_assert_max_num_queries(6):
        everything = services.event_map()
    # Plus les descendants (2 par génération) et les ascendants (aucun ici : 1).
    with django_assert_max_num_queries(6 + 2 * 3 + 1 + 1):
        branch = services.event_map(root, ancestors_generations=3, descendants_generations=3)
    with django_assert_max_num_queries(0):
        for e in everything.events:
            _ = (str(e.place), e.person, e.union, [p.person for p in e.participants.all()])
        for p in everything.people.values():
            _ = (p.birth, p.death)

    assert len(everything.events) == Event.objects.count()
    assert all(at == finistere for at in everything.located_at.values())
    # Sans les événements personnels des conjoints, hors lignée.
    assert len(branch.events) == Event.objects.exclude(person__given_names="Conjoint").count()


def test_negative_generations_or_limit_are_refused():
    jean = person("Jean")
    with pytest.raises(ValueError, match="générations"):
        services.event_map(jean, ancestors_generations=-1)
    with pytest.raises(ValueError, match="limite"):
        services.event_map(limit=-1)
