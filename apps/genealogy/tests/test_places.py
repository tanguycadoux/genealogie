"""Tests des lieux : hiérarchie, coordonnées et leur origine."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import ProtectedError

from apps.genealogy.models import Place

pytestmark = pytest.mark.django_db


@pytest.fixture
def france():
    return Place.objects.create(name="France", kind=Place.Kind.COUNTRY)


@pytest.fixture
def bretagne(france):
    return Place.objects.create(name="Bretagne", kind=Place.Kind.REGION, parent=france)


@pytest.fixture
def finistere(bretagne):
    return Place.objects.create(name="Finistère", kind=Place.Kind.DEPARTMENT, parent=bretagne)


@pytest.fixture
def brest(finistere):
    return Place.objects.create(name="Brest", kind=Place.Kind.MUNICIPALITY, parent=finistere)


# Hiérarchie et affichage


def test_str_lists_the_hierarchy_like_a_gedcom_plac(brest):
    assert str(brest) == "Brest, Finistère, Bretagne, France"


def test_str_of_a_top_level_place(france):
    assert str(france) == "France"


def test_hierarchy_goes_from_most_precise_to_widest(brest, finistere, bretagne, france):
    assert brest.hierarchy() == [brest, finistere, bretagne, france]


def test_with_hierarchy_displays_four_levels_in_one_query(brest, django_assert_num_queries):
    with django_assert_num_queries(1):
        place = Place.objects.with_hierarchy().get(pk=brest.pk)
        assert str(place) == "Brest, Finistère, Bretagne, France"


def test_kind_may_be_unknown():
    place = Place.objects.create(name="Kerlouan")
    place.full_clean()
    assert place.kind == ""


def test_same_name_allowed_under_different_parents(france):
    other = Place.objects.create(name="Belgique", kind=Place.Kind.COUNTRY)
    Place.objects.create(name="Saint-Martin", parent=france)
    Place.objects.create(name="Saint-Martin", parent=other)
    assert Place.objects.filter(name="Saint-Martin").count() == 2


def test_same_name_refused_under_the_same_parent(finistere):
    Place.objects.create(name="Brest", parent=finistere)
    with pytest.raises(IntegrityError):
        Place.objects.create(name="Brest", parent=finistere)


def test_same_name_refused_at_top_level(france):
    with pytest.raises(IntegrityError):
        Place.objects.create(name="France")


def test_duplicate_is_reported_by_validation(brest, finistere):
    with pytest.raises(ValidationError, match="existe déjà"):
        Place(name="Brest", parent=finistere).full_clean()


def test_place_cannot_be_its_own_parent_in_database(france):
    france.parent = france
    with pytest.raises(IntegrityError):
        france.save()


def test_cycle_is_refused_by_validation(france, brest):
    france.parent = brest
    with pytest.raises(ValidationError) as error:
        france.full_clean()
    assert error.value.error_dict["parent"][0].code == "place_cycle"


def test_deleting_a_place_that_contains_others_is_refused(finistere, brest):
    with pytest.raises(ProtectedError):
        finistere.delete()


# Coordonnées


def test_place_without_coordinates_is_valid(brest):
    brest.full_clean()
    assert not brest.has_coordinates
    assert brest.coordinates_source == ""
    assert brest.can_be_geocoded


def test_coordinates_are_stored_as_decimals(brest):
    brest.latitude = Decimal("48.390394")
    brest.longitude = Decimal("-4.486076")
    brest.coordinates_source = Place.CoordinatesSource.MANUAL
    brest.full_clean()
    brest.save()
    brest.refresh_from_db()
    assert (brest.latitude, brest.longitude) == (Decimal("48.390394"), Decimal("-4.486076"))
    assert brest.has_coordinates


@pytest.mark.parametrize(
    ("latitude", "longitude", "field"),
    [
        (Decimal("90.000001"), Decimal(0), "latitude"),
        (Decimal(-91), Decimal(0), "latitude"),
        (Decimal(0), Decimal("180.5"), "longitude"),
        (Decimal(0), Decimal(-181), "longitude"),
    ],
)
def test_out_of_range_coordinates_are_refused_by_validation(latitude, longitude, field):
    place = Place(
        name="Nulle part",
        latitude=latitude,
        longitude=longitude,
        coordinates_source=Place.CoordinatesSource.MANUAL,
    )
    with pytest.raises(ValidationError) as error:
        place.full_clean()
    assert field in error.value.error_dict


def test_out_of_range_coordinates_are_refused_in_database():
    with pytest.raises(IntegrityError):
        Place.objects.create(
            name="Nulle part",
            latitude=Decimal(95),
            longitude=Decimal(0),
            coordinates_source=Place.CoordinatesSource.MANUAL,
        )


@pytest.mark.parametrize(
    ("latitude", "longitude", "source"),
    [
        (Decimal(48), None, Place.CoordinatesSource.MANUAL),  # longitude manquante
        (None, Decimal(-4), Place.CoordinatesSource.MANUAL),  # latitude manquante
        (Decimal(48), Decimal(-4), ""),  # origine inconnue
        (None, None, Place.CoordinatesSource.GEOCODED),  # origine sans coordonnées
    ],
)
def test_incomplete_coordinates_are_refused(latitude, longitude, source):
    place = Place(name="Brest", latitude=latitude, longitude=longitude, coordinates_source=source)
    with pytest.raises(ValidationError, match="vont ensemble"):
        place.full_clean()
    with pytest.raises(IntegrityError):
        place.save()


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (Place.CoordinatesSource.GEOCODED, True),
        (Place.CoordinatesSource.MANUAL, False),
        (Place.CoordinatesSource.IMPORTED, False),
    ],
)
def test_geocoding_never_overwrites_manual_or_imported_coordinates(source, expected):
    place = Place(
        name="Brest", latitude=Decimal(48), longitude=Decimal(-4), coordinates_source=source
    )
    assert place.can_be_geocoded is expected


@pytest.mark.parametrize("code", ["29019", "2A004", "2B033"])
def test_valid_insee_codes(brest, code):
    brest.insee_code = code
    brest.full_clean()


@pytest.mark.parametrize("code", ["2901", "29 019", "2C004", "ABCDE"])
def test_invalid_insee_codes_are_refused(brest, code):
    brest.insee_code = code
    with pytest.raises(ValidationError) as exc:
        brest.full_clean()
    assert exc.value.error_dict["insee_code"][0].code == "invalid_insee_code"
