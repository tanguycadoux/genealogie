"""Tests des conversions de valeurs (Python pur) : noms, lieux, coordonnées."""

from decimal import Decimal

import pytest

from apps.gedcom.convert import (
    Name,
    PlaceLevel,
    parse_coordinate,
    parse_name,
    parse_place_form,
    place_level,
    split_place,
)

FORM = parse_place_form("Lieudit, Commune, Code_INSEE, Code_Postal, Département, Région, Pays")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Aimé Bernard /Étoilemont/", Name("Aimé Bernard", "Étoilemont", True)),
        ("Céleste /De la Lune/", Name("Céleste", "De la Lune", True)),
        ("/Lunaris/", Name("", "Lunaris", True)),
        ("Zénobe /Lunaris/ fils", Name("Zénobe fils", "Lunaris", True)),
        ("  Prosper   //  ", Name("Prosper", "", True)),
        ("Orphée Sansnom", Name("Orphée Sansnom", "", False)),
        ("", Name("", "", False)),
    ],
)
def test_parse_name(value, expected):
    assert parse_name(value) == expected


def test_place_form_levels():
    assert FORM == (
        PlaceLevel.LOCALITY,
        PlaceLevel.MUNICIPALITY,
        PlaceLevel.INSEE,
        PlaceLevel.CODE,
        PlaceLevel.DEPARTMENT,
        PlaceLevel.REGION,
        PlaceLevel.COUNTRY,
    )


@pytest.mark.parametrize(
    ("label", "level"),
    [
        ("City", PlaceLevel.MUNICIPALITY),
        ("Zip code", PlaceLevel.CODE),
        ("Code postal", PlaceLevel.CODE),
        ("Code INSEE", PlaceLevel.INSEE),
        ("INSEE", PlaceLevel.INSEE),
        ("County", PlaceLevel.DEPARTMENT),
        ("State", PlaceLevel.REGION),
        ("Country", PlaceLevel.COUNTRY),
        ("Paroisse", PlaceLevel.MUNICIPALITY),
        ("Autre chose", PlaceLevel.UNKNOWN),
    ],
)
def test_place_level_labels(label, level):
    assert place_level(label) == level


def test_split_place_with_form_drops_codes_and_empty_parts():
    parts = split_place(", Brumeval, 99001, 99100, , Région Imaginaire, Utopie", FORM)
    assert parts.levels == (
        ("Utopie", PlaceLevel.COUNTRY),
        ("Région Imaginaire", PlaceLevel.REGION),
        ("Brumeval", PlaceLevel.MUNICIPALITY),
    )
    assert parts.codes == 1
    assert parts.insee_code == "99001"
    assert not parts.form_mismatch


def test_split_place_with_locality_and_department():
    parts = split_place("Les Granges, Brumeval, , , Val-Fictif, , Utopie", FORM)
    assert [name for name, _ in parts.levels] == ["Utopie", "Val-Fictif", "Brumeval", "Les Granges"]
    assert parts.levels[-1][1] == PlaceLevel.LOCALITY
    assert parts.codes == 0


def test_split_place_without_form_keeps_every_non_empty_part():
    parts = split_place("Brumeval, , Région Imaginaire, Utopie")
    assert parts.levels == (
        ("Utopie", PlaceLevel.UNKNOWN),
        ("Région Imaginaire", PlaceLevel.UNKNOWN),
        ("Brumeval", PlaceLevel.UNKNOWN),
    )
    assert not parts.form_mismatch


def test_split_place_not_matching_form():
    parts = split_place("Bourg-Perdu, Utopie", FORM)
    assert parts.form_mismatch
    assert [name for name, _ in parts.levels] == ["Utopie", "Bourg-Perdu"]


def test_split_empty_place():
    assert split_place(" , , , , , , ", FORM).levels == ()


@pytest.mark.parametrize(
    ("value", "latitude", "expected"),
    [
        ("N45.12345", True, Decimal("45.123450")),
        ("S12.5", True, Decimal("-12.500000")),
        ("E3.1234", False, Decimal("3.123400")),
        ("W0.5", False, Decimal("-0.500000")),
        ("N45", True, Decimal("45.000000")),
        ("N45.1234567", True, Decimal("45.123457")),
        ("-1,25", False, Decimal("-1.250000")),
        ("n 45.5", True, Decimal("45.500000")),
    ],
)
def test_parse_coordinate(value, latitude, expected):
    assert parse_coordinate(value, latitude=latitude) == expected


@pytest.mark.parametrize(
    ("value", "latitude"),
    [
        ("E3.1", True),  # mauvais axe
        ("N45.1", False),
        ("N95", True),  # hors limites
        ("W181", False),
        ("N-4", True),  # direction et signe à la fois
        ("abc", True),
        ("", True),
    ],
)
def test_parse_coordinate_invalid(value, latitude):
    assert parse_coordinate(value, latitude=latitude) is None
