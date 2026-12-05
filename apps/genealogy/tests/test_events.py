"""Tests des événements : sujet, participants, dates, lieux et suppressions."""

from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from apps.genealogy.dates import parse_date
from apps.genealogy.models import Event, EventParticipant, Person, Place, Union

pytestmark = pytest.mark.django_db


@pytest.fixture
def jean():
    return Person.objects.create(given_names="Jean", surname="Dupont", sex=Person.Sex.MALE)


@pytest.fixture
def marie():
    return Person.objects.create(given_names="Marie", surname="Martin", sex=Person.Sex.FEMALE)


@pytest.fixture
def paul():
    return Person.objects.create(given_names="Paul", surname="Dupont", sex=Person.Sex.MALE)


@pytest.fixture
def union(jean, marie):
    return Union.objects.create(partner1=jean, partner2=marie, kind=Union.Kind.MARRIAGE)


@pytest.fixture
def brest():
    france = Place.objects.create(name="France", kind=Place.Kind.COUNTRY)
    return Place.objects.create(name="Brest", kind=Place.Kind.MUNICIPALITY, parent=france)


# Création et affichage


def test_create_a_birth_with_date_and_place(jean, brest):
    event = Event.objects.create(
        kind=Event.Kind.BIRTH, person=jean, date="3 mars 1901", place=brest
    )
    event.full_clean()
    event.refresh_from_db()

    assert event.date == parse_date("3 mars 1901")
    assert str(event) == "Naissance de Jean DUPONT, 3 mars 1901, Brest"


def test_create_a_marriage_for_a_union(union):
    event = Event.objects.create(kind=Event.Kind.MARRIAGE, union=union, date="vers 1925")
    event.full_clean()
    assert list(union.events.all()) == [event]
    assert str(event) == "Mariage de Jean DUPONT & Marie MARTIN, vers 1925"


def test_occupation_shows_its_description(jean):
    event = Event(kind=Event.Kind.OCCUPATION, person=jean, description="Charpentier")
    assert str(event) == "Profession (Charpentier) de Jean DUPONT"


def test_other_event_shows_its_description_only(jean):
    event = Event(kind=Event.Kind.OTHER, person=jean, description="Service militaire")
    assert str(event) == "Service militaire de Jean DUPONT"


def test_event_without_date_nor_place(jean):
    event = Event.objects.create(kind=Event.Kind.DEATH, person=jean)
    event.full_clean()
    event.refresh_from_db()
    assert event.date is None
    assert (event.date_min, event.date_max, event.date_sort) == (None, None, None)
    assert event.place is None


def test_event_at_a_place_without_coordinates(jean, brest):
    event = Event.objects.create(kind=Event.Kind.RESIDENCE, person=jean, place=brest)
    event.full_clean()
    assert not event.place.has_coordinates


def test_residence_and_other_may_concern_a_person_or_a_union(jean, union):
    for kind in (Event.Kind.RESIDENCE, Event.Kind.OTHER):
        Event(kind=kind, person=jean).full_clean()
        Event(kind=kind, union=union).full_clean()


def test_kind_values_cover_the_main_gedcom_tags():
    assert set(Event.Kind.values) >= {
        "birth",
        "baptism",
        "marriage",
        "divorce",
        "death",
        "burial",
        "residence",
        "occupation",
        "other",
    }


# Sujet de l'événement : une personne ou une union, une seule


def test_event_without_subject_is_refused(jean):
    with pytest.raises(ValidationError, match="soit une personne, soit une union"):
        Event(kind=Event.Kind.RESIDENCE).full_clean()
    with pytest.raises(IntegrityError):
        Event.objects.create(kind=Event.Kind.RESIDENCE)


def test_event_with_both_person_and_union_is_refused(jean, union):
    with pytest.raises(ValidationError, match="soit une personne, soit une union"):
        Event(kind=Event.Kind.RESIDENCE, person=jean, union=union).full_clean()
    with pytest.raises(IntegrityError):
        Event.objects.create(kind=Event.Kind.RESIDENCE, person=jean, union=union)


@pytest.mark.parametrize(
    "kind",
    [Event.Kind.BIRTH, Event.Kind.BAPTISM, Event.Kind.DEATH, Event.Kind.OCCUPATION],
)
def test_person_event_cannot_concern_a_union(union, kind):
    with pytest.raises(ValidationError, match="concerne une personne"):
        Event(kind=kind, union=union).full_clean()
    with pytest.raises(IntegrityError):
        Event.objects.create(kind=kind, union=union)


@pytest.mark.parametrize("kind", [Event.Kind.MARRIAGE, Event.Kind.DIVORCE])
def test_union_event_cannot_concern_a_person(jean, kind):
    with pytest.raises(ValidationError, match="concerne une union"):
        Event(kind=kind, person=jean).full_clean()
    with pytest.raises(IntegrityError):
        Event.objects.create(kind=kind, person=jean)


# Participants


def test_baptism_with_godparents(paul, jean, marie):
    baptism = Event.objects.create(kind=Event.Kind.BAPTISM, person=paul, date="1930")
    EventParticipant.objects.create(
        event=baptism, person=jean, role=EventParticipant.Role.GODFATHER
    )
    EventParticipant.objects.create(
        event=baptism, person=marie, role=EventParticipant.Role.GODMOTHER
    )

    roles = {p.person: p.role for p in baptism.participants.all()}
    assert roles == {jean: "godfather", marie: "godmother"}
    assert [p.event for p in jean.event_participations.all()] == [baptism]


def test_witness_of_a_marriage(union, paul):
    marriage = Event.objects.create(kind=Event.Kind.MARRIAGE, union=union)
    witness = EventParticipant.objects.create(
        event=marriage, person=paul, role=EventParticipant.Role.WITNESS, description="frère"
    )
    witness.full_clean()
    assert str(witness).startswith("Paul DUPONT, témoin (Mariage de")


def test_same_role_twice_is_refused(paul, jean):
    baptism = Event.objects.create(kind=Event.Kind.BAPTISM, person=paul)
    EventParticipant.objects.create(event=baptism, person=jean, role="witness")
    with pytest.raises(ValidationError, match="déjà ce rôle"):
        EventParticipant(event=baptism, person=jean, role="witness").full_clean()
    with pytest.raises(IntegrityError):
        EventParticipant.objects.create(event=baptism, person=jean, role="witness")


def test_subject_cannot_be_a_participant(paul):
    baptism = Event.objects.create(kind=Event.Kind.BAPTISM, person=paul)
    with pytest.raises(ValidationError) as error:
        EventParticipant(event=baptism, person=paul, role="witness").full_clean()
    assert error.value.error_dict["person"][0].code == "participant_is_subject"


# Dates : colonnes dérivées, tri et filtre par période


def test_derived_date_columns_are_stored(jean):
    event = Event.objects.create(kind=Event.Kind.BIRTH, person=jean, date="entre 1820 et 1825")
    row = Event.objects.values("date_min", "date_max", "date_sort").get(pk=event.pk)
    assert row == {
        "date_min": date(1820, 1, 1),
        "date_max": date(1825, 12, 31),
        "date_sort": parse_date("entre 1820 et 1825").sort_key,
    }


def test_events_are_sorted_by_date_undated_last(jean):
    texts = ["1901", "", "avant 1850", "vers 1850", "après 1850", "3 mars 1850"]
    for text in texts:
        Event.objects.create(kind=Event.Kind.RESIDENCE, person=jean, description=text, date=text)

    assert [e.description for e in Event.objects.all()] == [
        "avant 1850",
        "vers 1850",
        "3 mars 1850",
        "après 1850",
        "1901",
        "",
    ]


def test_events_are_filtered_by_period(jean):
    for text in ["1830", "vers 1850", "avant 1840", "après 1870", "1900", "", "(Saint-Jean)"]:
        Event.objects.create(kind=Event.Kind.RESIDENCE, person=jean, description=text, date=text)

    in_period = Event.objects.filter(Event.date_overlap_q(date(1845, 1, 1), date(1860, 12, 31)))

    # « vers 1850 » couvre 1845-1855 ; « après 1870 » et « avant 1840 » sont hors période ;
    # les dates vides ou non interprétées sont exclues.
    assert [e.description for e in in_period] == ["vers 1850"]


def test_changing_the_date_updates_the_derived_columns(jean):
    event = Event.objects.create(kind=Event.Kind.DEATH, person=jean, date="1900")
    event.date = "1910"
    event.save()
    assert Event.objects.filter(Event.date_overlap_q(date(1910, 6, 1), date(1910, 6, 1))).exists()
    assert not Event.objects.filter(Event.date_overlap_q(date(1900, 1, 1), date(1900, 12, 31)))


# Événements principaux d'une personne


def test_birth_and_death_of_a_person(jean, brest):
    birth = Event.objects.create(kind=Event.Kind.BIRTH, person=jean, date="1901", place=brest)
    death = Event.objects.create(kind=Event.Kind.DEATH, person=jean, date="1980")
    Event.objects.create(kind=Event.Kind.RESIDENCE, person=jean, date="1950")

    assert jean.birth == birth
    assert jean.death == death
    assert jean.baptism is None
    assert jean.burial is None


def test_main_event_prefers_the_earliest_dated_event(jean):
    Event.objects.create(kind=Event.Kind.BIRTH, person=jean)
    earliest = Event.objects.create(kind=Event.Kind.BIRTH, person=jean, date="1901")
    Event.objects.create(kind=Event.Kind.BIRTH, person=jean, date="1902")
    assert jean.birth == earliest


def test_main_event_of_an_unsaved_person_is_none():
    assert Person(given_names="Jean").birth is None


def test_main_event_refuses_other_kinds(jean):
    with pytest.raises(ValueError, match="pas un événement principal"):
        jean.main_event(Event.Kind.RESIDENCE)


def test_marriage_of_a_union(union, brest):
    assert union.marriage is None
    marriage = Event.objects.create(kind=Event.Kind.MARRIAGE, union=union, date="1875", place=brest)
    Event.objects.create(kind=Event.Kind.DIVORCE, union=union, date="1890")

    assert union.marriage == marriage
    with pytest.raises(ValueError, match="pas un événement principal"):
        union.main_event(Event.Kind.DIVORCE)


def test_union_with_main_events_loads_marriages_in_one_query(
    union, brest, django_assert_num_queries
):
    Event.objects.create(kind=Event.Kind.MARRIAGE, union=union, date="1875", place=brest)

    with django_assert_num_queries(2):
        marriages = [
            (str(u.marriage.date), u.marriage.place.name) for u in Union.objects.with_main_events()
        ]

    assert marriages == [("1875", "Brest")]


def test_with_main_events_avoids_one_query_per_person(
    jean, marie, paul, brest, django_assert_num_queries
):
    for person, year in ((jean, "1901"), (marie, "1905"), (paul, "1930")):
        Event.objects.create(kind=Event.Kind.BIRTH, person=person, date=year, place=brest)
    Event.objects.create(kind=Event.Kind.DEATH, person=jean, date="1980")

    with django_assert_num_queries(2):
        people = list(Person.objects.with_main_events())
        births = {str(p): (str(p.birth.date), p.birth.place.name) for p in people}
        deaths = {str(p): p.death for p in people}

    assert births["Paul DUPONT"] == ("1930", "Brest")
    assert deaths["Marie MARTIN"] is None
    assert str(deaths["Jean DUPONT"].date) == "1980"


# Suppressions


def test_deleting_a_place_keeps_its_events(jean, brest):
    event = Event.objects.create(kind=Event.Kind.BIRTH, person=jean, place=brest)
    brest.delete()
    event.refresh_from_db()
    assert event.place is None


def test_deleting_a_person_deletes_its_own_events_and_participations(jean, marie, paul, union):
    birth = Event.objects.create(kind=Event.Kind.BIRTH, person=jean)
    marriage = Event.objects.create(kind=Event.Kind.MARRIAGE, union=union)
    baptism = Event.objects.create(kind=Event.Kind.BAPTISM, person=paul)
    EventParticipant.objects.create(event=baptism, person=jean, role="godfather")

    jean.delete()

    # Ses propres événements disparaissent, avec ses participations à ceux des autres ;
    # le mariage de son union reste (l'union aussi, avec un partenaire inconnu).
    assert not Event.objects.filter(pk=birth.pk).exists()
    assert Event.objects.filter(pk=marriage.pk).exists()
    assert Event.objects.filter(pk=baptism.pk).exists()
    assert not baptism.participants.exists()


def test_deleting_a_union_deletes_its_events_but_not_the_partners(jean, union):
    Event.objects.create(kind=Event.Kind.MARRIAGE, union=union)
    union.delete()
    assert not Event.objects.exists()
    assert Person.objects.filter(pk=jean.pk).exists()


def test_deleting_an_event_deletes_its_participations_only(paul, jean):
    baptism = Event.objects.create(kind=Event.Kind.BAPTISM, person=paul)
    EventParticipant.objects.create(event=baptism, person=jean, role="godfather")
    baptism.delete()
    assert not EventParticipant.objects.exists()
    assert Person.objects.count() == 2
