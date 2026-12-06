"""Tests de la fiche personne (services.person_profile)."""

import pytest

from apps.genealogy import services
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
from apps.genealogy.services import SiblingKind

pytestmark = pytest.mark.django_db


def person(name: str, birth: str = "") -> Person:
    p = Person.objects.create(given_names=name)
    if birth:
        Event.objects.create(person=p, kind=Event.Kind.BIRTH, date=birth)
    return p


def test_profile_of_a_person_alone():
    jean = person("Jean")

    profile = services.person_profile(jean)

    assert profile.person is jean
    assert (profile.events, profile.origins, profile.siblings, profile.unions) == ([], [], [], [])
    assert profile.citations == []


def test_events_in_chronological_order_with_place_hierarchy_and_participants():
    jean, parrain = person("Jean"), person("Pierre")
    france = Place.objects.create(name="France")
    finistere = Place.objects.create(name="Finistère", parent=france)
    brest = Place.objects.create(name="Brest", parent=finistere)
    death = Event.objects.create(person=jean, kind=Event.Kind.DEATH, date="1920")
    undated = Event.objects.create(person=jean, kind=Event.Kind.OCCUPATION, description="marin")
    baptism = Event.objects.create(person=jean, kind=Event.Kind.BAPTISM, date="4 mars 1850")
    birth = Event.objects.create(
        person=jean, kind=Event.Kind.BIRTH, date="3 mars 1850", place=brest
    )
    EventParticipant.objects.create(event=baptism, person=parrain, role="godfather")

    profile = services.person_profile(jean)

    assert profile.events == [birth, baptism, death, undated]
    assert str(profile.events[0].place) == "Brest, Finistère, France"
    assert [p.person for p in profile.events[1].participants.all()] == [parrain]


def test_parents_with_unknown_partner_and_filiation_kind():
    jean, marie, paul = person("Jean"), person("Marie"), person("Paul")
    bio = Union.objects.create(partner1=None, partner2=marie)
    adoptive = Union.objects.create(partner1=jean, partner2=None)
    Filiation.objects.create(child=paul, union=bio)
    Filiation.objects.create(child=paul, union=adoptive, kind=Filiation.Kind.ADOPTED)

    profile = services.person_profile(paul)

    assert [(o.union, o.kind, o.parents) for o in profile.origins] == [
        (bio, Filiation.Kind.BIOLOGICAL, (None, marie)),
        (adoptive, Filiation.Kind.ADOPTED, (jean, None)),
    ]


def test_siblings_from_eldest_to_youngest():
    jean, marie = person("Jean"), person("Marie")
    paul, anne, luc = person("Paul", "1852"), person("Anne", "1850"), person("Luc")
    union = Union.objects.create(partner1=jean, partner2=marie)
    for child in (luc, paul, anne):
        Filiation.objects.create(child=child, union=union)

    profile = services.person_profile(paul)

    assert [(s.sibling, s.kind) for s in profile.siblings] == [
        (anne, SiblingKind.FULL),
        (luc, SiblingKind.FULL),
    ]


def test_unions_with_partner_events_and_children_in_order():
    jean, marie, claire = person("Jean"), person("Marie"), person("Claire")
    first = Union.objects.create(partner1=jean, partner2=marie, kind=Union.Kind.MARRIAGE)
    second = Union.objects.create(partner1=claire, partner2=jean)
    unknown = Union.objects.create(partner1=jean, partner2=None)
    marriage = Event.objects.create(union=first, kind=Event.Kind.MARRIAGE, date="1875")
    Event.objects.create(union=second, kind=Event.Kind.MARRIAGE, date="1890")
    younger, elder = person("Louis", "1880"), person("Rose", "1877")
    Filiation.objects.create(child=younger, union=first)
    Filiation.objects.create(child=elder, union=first, kind=Filiation.Kind.ADOPTED)

    profile = services.person_profile(jean)

    assert [(d.union, d.partner) for d in profile.unions] == [
        (first, marie),
        (second, claire),
        (unknown, None),
    ]
    assert profile.unions[0].events == [marriage]
    assert [(f.child, f.kind) for f in profile.unions[0].children] == [
        (elder, Filiation.Kind.ADOPTED),
        (younger, Filiation.Kind.BIOLOGICAL),
    ]
    assert profile.events == []  # les événements des unions restent dans leur union


def test_citations_of_the_person_its_events_its_unions_and_their_events():
    jean, marie, other = person("Jean", "1850"), person("Marie"), person("Autre", "1851")
    union = Union.objects.create(partner1=jean, partner2=marie)
    marriage = Event.objects.create(union=union, kind=Event.Kind.MARRIAGE, date="1875")
    source = Source.objects.create(title="État civil")
    birth = jean.events.get()
    cited = [
        Citation.objects.create(source=source, person=jean),
        Citation.objects.create(source=source, event=birth),
        Citation.objects.create(source=source, union=union),
        Citation.objects.create(source=source, event=marriage),
    ]
    Citation.objects.create(source=source, event=other.events.get())

    profile = services.person_profile(jean)

    assert profile.citations == cited
    assert profile.citations[1].event is profile.events[0]
    assert profile.citations[3].event is profile.unions[0].events[0]


def _family(width: int) -> Person:
    """Une personne avec ``width`` de chaque chose : événements, parents, frères et sœurs,
    unions, enfants, participants, citations ; lieux sur quatre niveaux."""
    place = None
    for name in ("France", "Bretagne", "Finistère", "Brest"):
        place = Place.objects.create(name=name, parent=place)
    source = Source.objects.create(title="Registre")
    center = person("Centre", "1850")
    for i in range(width):
        parents = Union.objects.create(partner1=person(f"P{i}"), partner2=person(f"M{i}"))
        Filiation.objects.create(child=center, union=parents)
        Filiation.objects.create(child=person(f"F{i}", "1851"), union=parents)
        event = Event.objects.create(person=center, kind=Event.Kind.RESIDENCE, place=place)
        EventParticipant.objects.create(event=event, person=person(f"T{i}"), role="witness")
        Citation.objects.create(source=source, event=event)
        union = Union.objects.create(partner1=center, partner2=person(f"C{i}"))
        marriage = Event.objects.create(union=union, kind=Event.Kind.MARRIAGE, place=place)
        Citation.objects.create(source=source, event=marriage)
        Citation.objects.create(source=source, union=union)
        for j in range(width):
            Filiation.objects.create(child=person(f"E{i}{j}", "1880"), union=union)
    return center


@pytest.mark.parametrize("width", [1, 4])
def test_query_count_does_not_depend_on_the_size_of_the_family(django_assert_num_queries, width):
    center = _family(width)

    with django_assert_num_queries(9):
        profile = services.person_profile(center)
        # Tout est chargé : parcourir la fiche ne fait plus de requête.
        for event in profile.events + [e for d in profile.unions for e in d.events]:
            str(event.place)
            for participant in event.participants.all():
                assert participant.person.birth is None
        for detail in profile.unions:
            for filiation in detail.children:
                assert filiation.child.birth is not None
        for link in profile.siblings:
            assert link.sibling.birth is not None
        for citation in profile.citations:
            str(citation)
        assert profile.person.birth is not None
        assert all(detail.union.marriage is not None for detail in profile.unions)

    assert len(profile.unions) == width
    assert len(profile.citations) == 3 * width
