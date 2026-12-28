"""Tests du modèle et des services de la disposition du graphe en réseau."""

import pytest
from django.db import IntegrityError

from apps.genealogy.models import Person
from apps.layouts.models import MAX_COORDINATE, NetworkPosition
from apps.layouts.services import (
    MAX_BATCH,
    Placement,
    network_positions,
    reset_network_positions,
    save_network_positions,
)

pytestmark = pytest.mark.django_db


def people(count: int) -> list[Person]:
    return Person.objects.bulk_create(Person(given_names=f"P{i}") for i in range(count))


def test_one_position_per_person_deleted_with_the_person():
    (person,) = people(1)
    NetworkPosition.objects.create(person=person, x=1.5, y=-2)

    assert str(NetworkPosition.objects.get()) == f"{person.pk} : (1.5, -2)"
    with pytest.raises(IntegrityError):
        NetworkPosition.objects.create(person=person, x=0, y=0)


def test_deleting_a_person_deletes_its_position():
    (person,) = people(1)
    NetworkPosition.objects.create(person=person, x=0, y=0)
    person.delete()

    assert not NetworkPosition.objects.exists()


def test_coordinates_are_bounded():
    (person,) = people(1)
    with pytest.raises(IntegrityError):
        NetworkPosition.objects.create(person=person, x=MAX_COORDINATE + 1, y=0)


def test_save_creates_then_updates():
    a, b = people(2)
    result = save_network_positions([Placement(a.pk, 1, 2), Placement(b.pk, 3, 4)])
    assert (result.saved, result.unknown) == (2, [])

    save_network_positions([Placement(a.pk, 10, 20)])
    positions = network_positions()
    assert (positions[a.pk].x, positions[a.pk].y) == (10, 20)
    assert (positions[b.pk].x, positions[b.pk].y) == (3, 4)


def test_unknown_people_are_ignored_and_reported():
    (a,) = people(1)
    result = save_network_positions([Placement(a.pk, 0, 0), Placement(999_999, 0, 0)])

    assert (result.saved, result.unknown) == (1, [999_999])


def test_last_placement_of_a_person_wins():
    (a,) = people(1)
    save_network_positions([Placement(a.pk, 1, 1), Placement(a.pk, 2, 2)])

    assert network_positions()[a.pk].x == 2


def test_batch_size_is_bounded():
    with pytest.raises(ValueError, match="Au plus"):
        save_network_positions(Placement(i, 0, 0) for i in range(1, MAX_BATCH + 2))


@pytest.mark.parametrize("count", [3, 300, MAX_BATCH])
def test_save_queries_are_constant(django_assert_num_queries, count):
    persons = people(count)
    save_network_positions([Placement(p.pk, 0, 0) for p in persons[: count // 2]])

    # SAVEPOINT, personnes existantes, INSERT … ON CONFLICT, RELEASE SAVEPOINT.
    with django_assert_num_queries(4):
        result = save_network_positions([Placement(p.pk, 1, 1) for p in persons])
    assert result.saved == count


@pytest.mark.parametrize("count", [3, 2000])
def test_read_is_one_query(django_assert_num_queries, count):
    persons = people(count)
    save_network_positions([Placement(p.pk, 0, 0) for p in persons])

    with django_assert_num_queries(1):
        positions = network_positions(p.pk for p in persons[1:])
    assert len(positions) == count - 1
    with django_assert_num_queries(1):
        assert len(network_positions()) == count


def test_reset():
    a, b = people(2)
    save_network_positions([Placement(a.pk, 0, 0), Placement(b.pk, 0, 0)])

    assert reset_network_positions() == 2
    assert network_positions() == {}
