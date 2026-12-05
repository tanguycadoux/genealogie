"""Tests des dates généalogiques (Python pur, sans base de données)."""

from datetime import date

import pytest

from apps.genealogy.dates import (
    ABOUT_MARGIN_YEARS,
    GenealogicalDate,
    InvalidDateError,
    PartialDate,
    Precision,
    Qualifier,
    parse_date,
    parse_gedcom_date,
    parse_input,
)

Q = Qualifier
P = PartialDate


def gd(qualifier, start=None, end=None):
    return GenealogicalDate(qualifier, start, end)


# Dates partielles


@pytest.mark.parametrize(
    ("partial", "precision", "first", "last"),
    [
        (P(1901, 3, 12), Precision.DAY, date(1901, 3, 12), date(1901, 3, 12)),
        (P(1901, 3), Precision.MONTH, date(1901, 3, 1), date(1901, 3, 31)),
        (P(1900, 2), Precision.MONTH, date(1900, 2, 1), date(1900, 2, 28)),
        (P(2000, 2), Precision.MONTH, date(2000, 2, 1), date(2000, 2, 29)),
        (P(1901), Precision.YEAR, date(1901, 1, 1), date(1901, 12, 31)),
    ],
)
def test_partial_date_precision_and_bounds(partial, precision, first, last):
    assert partial.precision is precision
    assert partial.first_day == first
    assert partial.last_day == last


@pytest.mark.parametrize(
    ("year", "month", "day", "message"),
    [
        (0, None, None, "Année hors limites"),
        (10000, None, None, "Année hors limites"),
        (1901, 13, None, "Mois invalide"),
        (1901, 0, None, "Mois invalide"),
        (1901, None, 12, "jour sans mois"),
        (1901, 2, 29, "Jour invalide"),
        (1901, 4, 31, "Jour invalide"),
        (1901, 4, 0, "Jour invalide"),
    ],
)
def test_partial_date_rejects_invalid_values(year, month, day, message):
    with pytest.raises(InvalidDateError, match=message):
        P(year, month, day)


# Cohérence des valeurs


def test_values_are_immutable():
    value = parse_date("vers 1850")
    with pytest.raises(AttributeError):
        value.qualifier = Q.EXACT


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"qualifier": Q.EXACT}, "Il manque la date"),
        ({"qualifier": Q.BETWEEN, "start": P(1820)}, "seconde date"),
        ({"qualifier": Q.EXACT, "start": P(1820), "end": P(1825)}, "deux dates"),
        ({"qualifier": Q.BETWEEN, "start": P(1825), "end": P(1820)}, "postérieure"),
        ({"qualifier": Q.EXACT, "start": P(1820), "text": "x"}, "porte du texte"),
        ({"qualifier": Q.UNINTERPRETED, "text": "  "}, "garder son texte"),
        ({"qualifier": Q.UNINTERPRETED, "start": P(1820), "text": "x"}, "que du texte"),
    ],
)
def test_inconsistent_values_are_rejected(kwargs, message):
    with pytest.raises(InvalidDateError, match=message):
        GenealogicalDate(**kwargs)


def test_between_accepts_same_year():
    assert parse_date("entre mars 1820 et 1820").end == P(1820)


# Lecture en français


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12 mars 1901", gd(Q.EXACT, P(1901, 3, 12))),
        ("1er mars 1901", gd(Q.EXACT, P(1901, 3, 1))),
        ("1 mars 1901", gd(Q.EXACT, P(1901, 3, 1))),
        ("mars 1901", gd(Q.EXACT, P(1901, 3))),
        ("1901", gd(Q.EXACT, P(1901))),
        ("850", gd(Q.EXACT, P(850))),
        ("vers 1850", gd(Q.ABOUT, P(1850))),
        ("avant 1900", gd(Q.BEFORE, P(1900))),
        ("après 1820", gd(Q.AFTER, P(1820))),
        ("entre 1820 et 1825", gd(Q.BETWEEN, P(1820), P(1825))),
        ("de 1820 à 1825", gd(Q.FROM_TO, P(1820), P(1825))),
        ("à partir de 1820", gd(Q.FROM, P(1820))),
        ("jusqu'en 1825", gd(Q.TO, P(1825))),
        ("estimé 1850", gd(Q.ESTIMATED, P(1850))),
        ("calculé 1850", gd(Q.CALCULATED, P(1850))),
    ],
)
def test_parse_french(text, expected):
    assert parse_date(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Casse, espaces, accents
        ("  VERS   1850 ", gd(Q.ABOUT, P(1850))),
        ("12 MARS 1901", gd(Q.EXACT, P(1901, 3, 12))),
        ("apres 1820", gd(Q.AFTER, P(1820))),
        ("12 fevrier 1901", gd(Q.EXACT, P(1901, 2, 12))),
        ("15 aout 1901", gd(Q.EXACT, P(1901, 8, 15))),
        ("15 Août 1901", gd(Q.EXACT, P(1901, 8, 15))),
        # Abréviations de « vers »
        ("v. 1850", gd(Q.ABOUT, P(1850))),
        ("v.1850", gd(Q.ABOUT, P(1850))),
        ("v 1850", gd(Q.ABOUT, P(1850))),
        ("ca 1850", gd(Q.ABOUT, P(1850))),
        ("ca. 1850", gd(Q.ABOUT, P(1850))),
        ("c. 1850", gd(Q.ABOUT, P(1850))),
        ("circa 1850", gd(Q.ABOUT, P(1850))),
        ("env. 1850", gd(Q.ABOUT, P(1850))),
        ("environ 1850", gd(Q.ABOUT, P(1850))),
        ("~1850", gd(Q.ABOUT, P(1850))),
        ("~ 1850", gd(Q.ABOUT, P(1850))),
        # Autres abréviations
        ("av. 1900", gd(Q.BEFORE, P(1900))),
        ("ap. 1820", gd(Q.AFTER, P(1820))),
        ("apr. 1820", gd(Q.AFTER, P(1820))),
        ("estimée 1850", gd(Q.ESTIMATED, P(1850))),
        ("cal. 1850", gd(Q.CALCULATED, P(1850))),
        # Mois abrégés
        ("12 févr. 1901", gd(Q.EXACT, P(1901, 2, 12))),
        ("janv. 1901", gd(Q.EXACT, P(1901, 1))),
        ("sept 1901", gd(Q.EXACT, P(1901, 9))),
        ("déc. 1901", gd(Q.EXACT, P(1901, 12))),
        # Formats numériques
        ("12/03/1901", gd(Q.EXACT, P(1901, 3, 12))),
        ("12.03.1901", gd(Q.EXACT, P(1901, 3, 12))),
        ("12-03-1901", gd(Q.EXACT, P(1901, 3, 12))),
        ("2/3/1901", gd(Q.EXACT, P(1901, 3, 2))),
        ("03/1901", gd(Q.EXACT, P(1901, 3))),
        ("1901-03-12", gd(Q.EXACT, P(1901, 3, 12))),
        ("1901-03", gd(Q.EXACT, P(1901, 3))),
        ("vers 12/03/1901", gd(Q.ABOUT, P(1901, 3, 12))),
        # Articles et élisions
        ("avant le 12 mars 1900", gd(Q.BEFORE, P(1900, 3, 12))),
        ("vers le 12 mars 1900", gd(Q.ABOUT, P(1900, 3, 12))),
        ("entre le 1er mars 1820 et le 5 avril 1825", gd(Q.BETWEEN, P(1820, 3, 1), P(1825, 4, 5))),
        ("du 12 mars 1820 au 5 avril 1825", gd(Q.FROM_TO, P(1820, 3, 12), P(1825, 4, 5))),
        ("d'avril 1820 à août 1825", gd(Q.FROM_TO, P(1820, 4), P(1825, 8))),
        ("d’avril 1820 a août 1825", gd(Q.FROM_TO, P(1820, 4), P(1825, 8))),
        ("de avril 1820 à 1825", gd(Q.FROM_TO, P(1820, 4), P(1825))),
        ("à partir du 12 mars 1820", gd(Q.FROM, P(1820, 3, 12))),
        ("à partir d'octobre 1820", gd(Q.FROM, P(1820, 10))),
        ("depuis 1820", gd(Q.FROM, P(1820))),
        ("depuis le 12 mars 1820", gd(Q.FROM, P(1820, 3, 12))),
        ("jusqu'au 5 avril 1825", gd(Q.TO, P(1825, 4, 5))),
        ("jusqu’à 1825", gd(Q.TO, P(1825))),
        ("jusqu'en avril 1825", gd(Q.TO, P(1825, 4))),
    ],
)
def test_parse_french_is_tolerant(text, expected):
    assert parse_date(text) == expected


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "vide"),
        ("   ", "vide"),
        ("n'importe quoi", "Formes acceptées"),
        ("12 brumaire 1801", "Mois inconnu : « brumaire »"),
        ("31 février 1901", "Jour invalide : 31 février 1901"),
        ("31/04/1901", "Jour invalide"),
        ("13/1901", "Mois invalide"),
        ("1901-13-01", "Mois invalide"),
        ("0", "Année hors limites"),
        ("12/03", "Formes acceptées"),
        ("12/03/01", "Formes acceptées"),
        ("entre 1825 et 1820", "postérieure"),
        ("entre 1820", "deux dates"),
        ("de 1820", "à partir de 1820"),
        ("du 12 mars 1820", "à partir de 1820"),
        ("vers", "Formes acceptées"),
        ("ABT 1850", "Mois inconnu : « abt »"),
        ("1850 ?", "Formes acceptées"),
    ],
)
def test_parse_french_errors_are_explicit(text, message):
    with pytest.raises(InvalidDateError, match=message):
        parse_date(text)


def test_parse_error_quotes_the_input():
    with pytest.raises(InvalidDateError, match="Date illisible : « 12 brumaire an IX »"):
        parse_date("12 brumaire an IX")


def test_invalid_date_error_is_a_value_error():
    assert issubclass(InvalidDateError, ValueError)


# Affichage en français


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (gd(Q.EXACT, P(1901, 3, 12)), "12 mars 1901"),
        (gd(Q.EXACT, P(1901, 3, 1)), "1er mars 1901"),
        (gd(Q.EXACT, P(1901, 3)), "mars 1901"),
        (gd(Q.EXACT, P(1901)), "1901"),
        (gd(Q.ABOUT, P(1850)), "vers 1850"),
        (gd(Q.ABOUT, P(1850, 3, 12)), "vers le 12 mars 1850"),
        (gd(Q.ESTIMATED, P(1850)), "estimé 1850"),
        (gd(Q.CALCULATED, P(1850, 3)), "calculé mars 1850"),
        (gd(Q.BEFORE, P(1900)), "avant 1900"),
        (gd(Q.BEFORE, P(1900, 3, 12)), "avant le 12 mars 1900"),
        (gd(Q.AFTER, P(1820)), "après 1820"),
        (gd(Q.AFTER, P(1820, 8)), "après août 1820"),
        (gd(Q.BETWEEN, P(1820), P(1825)), "entre 1820 et 1825"),
        (gd(Q.BETWEEN, P(1820, 3, 1), P(1825)), "entre le 1er mars 1820 et 1825"),
        (gd(Q.FROM_TO, P(1820), P(1825)), "de 1820 à 1825"),
        (gd(Q.FROM_TO, P(1820, 4), P(1825, 8)), "d'avril 1820 à août 1825"),
        (gd(Q.FROM_TO, P(1820, 3, 12), P(1825, 4, 5)), "du 12 mars 1820 au 5 avril 1825"),
        (gd(Q.FROM, P(1820)), "à partir de 1820"),
        (gd(Q.FROM, P(1820, 10)), "à partir d'octobre 1820"),
        (gd(Q.FROM, P(1820, 3, 12)), "à partir du 12 mars 1820"),
        (gd(Q.TO, P(1825)), "jusqu'en 1825"),
        (gd(Q.TO, P(1825, 4, 5)), "jusqu'au 5 avril 1825"),
        (GenealogicalDate.uninterpreted("à la Saint-Jean"), "à la Saint-Jean"),
    ],
)
def test_format_french(value, text):
    assert str(value) == text
    assert value.format() == text


# Aller-retour

ROUND_TRIP_VALUES = [
    gd(Q.EXACT, P(1901, 3, 12)),
    gd(Q.EXACT, P(1901, 3, 1)),
    gd(Q.EXACT, P(1901, 3)),
    gd(Q.EXACT, P(1901)),
    *(gd(q, P(1850)) for q in (Q.ABOUT, Q.ESTIMATED, Q.CALCULATED, Q.BEFORE, Q.AFTER)),
    *(gd(q, P(1850, m, 1)) for q in (Q.ABOUT, Q.BEFORE, Q.AFTER) for m in (4, 8, 10)),
    *(gd(q, P(1850, m)) for q in (Q.FROM, Q.TO) for m in (None, 3, 4, 8, 10)),
    *(gd(q, P(1850, 3, 12)) for q in (Q.FROM, Q.TO, Q.ESTIMATED, Q.CALCULATED)),
    *(
        gd(q, a, b)
        for q in (Q.BETWEEN, Q.FROM_TO)
        for a, b in [
            (P(1820), P(1825)),
            (P(1820, 4), P(1825, 8)),
            (P(1820, 3, 12), P(1825, 4, 5)),
            (P(1820, 10, 1), P(1825)),
            (P(1820), P(1825, 10, 1)),
        ]
    ),
]


@pytest.mark.parametrize("value", ROUND_TRIP_VALUES, ids=str)
def test_french_round_trip(value):
    assert parse_date(str(value)) == value


@pytest.mark.parametrize(
    "value", [*ROUND_TRIP_VALUES, GenealogicalDate.uninterpreted("à la Saint-Jean (?)")], ids=str
)
def test_gedcom_round_trip(value):
    assert parse_gedcom_date(value.to_gedcom()) == value
    assert parse_input(value.to_gedcom()) == value


# Lecture et écriture GEDCOM


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12 MAR 1901", gd(Q.EXACT, P(1901, 3, 12))),
        ("MAR 1901", gd(Q.EXACT, P(1901, 3))),
        ("1901", gd(Q.EXACT, P(1901))),
        ("ABT 1850", gd(Q.ABOUT, P(1850))),
        ("EST 1850", gd(Q.ESTIMATED, P(1850))),
        ("CAL 1850", gd(Q.CALCULATED, P(1850))),
        ("BEF 1900", gd(Q.BEFORE, P(1900))),
        ("AFT 1820", gd(Q.AFTER, P(1820))),
        ("BET 1820 AND 1825", gd(Q.BETWEEN, P(1820), P(1825))),
        ("BET 12 MAR 1820 AND APR 1825", gd(Q.BETWEEN, P(1820, 3, 12), P(1825, 4))),
        ("FROM 1820 TO 1825", gd(Q.FROM_TO, P(1820), P(1825))),
        ("FROM 1820", gd(Q.FROM, P(1820))),
        ("TO 1825", gd(Q.TO, P(1825))),
        ("abt 1850", gd(Q.ABOUT, P(1850))),
        ("  12   mar  1901 ", gd(Q.EXACT, P(1901, 3, 12))),
        ("@#DGREGORIAN@ 12 MAR 1901", gd(Q.EXACT, P(1901, 3, 12))),
        ("BET @#DGREGORIAN@ 1820 AND @#DGREGORIAN@ 1825", gd(Q.BETWEEN, P(1820), P(1825))),
        ("(vers la Saint-Jean)", GenealogicalDate.uninterpreted("vers la Saint-Jean")),
    ],
)
def test_parse_gedcom(text, expected):
    assert parse_gedcom_date(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "@#DJULIAN@ 12 MAR 1700",
        "@#DFRENCH R@ 12 BRUM 9",
        "BET @#DJULIAN@ 1700 AND 1710",
        "INT 1850 (vers la Saint-Jean)",
        "1750/51",
        "44 B.C.",
        "31 FEB 1901",
        "12 XYZ 1901",
        "FROM 1825 TO 1820",
        "BET 1820 TO 1825",
        "FROM 1820 AND 1825",
        "12 1901",
        "n'importe quoi",
    ],
)
def test_parse_gedcom_keeps_what_it_cannot_read(text):
    value = parse_gedcom_date(text)
    assert value.qualifier is Q.UNINTERPRETED
    assert value.text == text
    assert not value.is_interpreted
    assert value.to_gedcom() == f"({text})"
    assert str(value) == text


def test_parse_gedcom_rejects_empty_text():
    with pytest.raises(InvalidDateError, match="vide"):
        parse_gedcom_date("  ")


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (gd(Q.EXACT, P(1901, 3, 1)), "1 MAR 1901"),
        (gd(Q.EXACT, P(1901, 8)), "AUG 1901"),
        (gd(Q.ABOUT, P(1850)), "ABT 1850"),
        (gd(Q.BETWEEN, P(1820), P(1825, 12)), "BET 1820 AND DEC 1825"),
        (gd(Q.FROM_TO, P(1820), P(1825)), "FROM 1820 TO 1825"),
        (gd(Q.TO, P(1825)), "TO 1825"),
        (GenealogicalDate.uninterpreted("  à la Saint-Jean "), "(à la Saint-Jean)"),
    ],
)
def test_to_gedcom(value, text):
    assert value.to_gedcom() == text


# Saisie libre (français, sinon GEDCOM)


def test_parse_input_reads_french_then_gedcom():
    assert parse_input("vers 1850") == gd(Q.ABOUT, P(1850))
    assert parse_input("ABT 1850") == gd(Q.ABOUT, P(1850))
    assert parse_input("12 MAY 1901") == gd(Q.EXACT, P(1901, 5, 12))
    assert parse_input("(à la Saint-Jean)") == GenealogicalDate.uninterpreted("à la Saint-Jean")


@pytest.mark.parametrize("text", ["n'importe quoi", "@#DJULIAN@ 1700", ""])
def test_parse_input_rejects_unreadable_text_without_parentheses(text):
    with pytest.raises(InvalidDateError):
        parse_input(text)


# Bornes


@pytest.mark.parametrize(
    ("text", "min_date", "max_date"),
    [
        ("12 mars 1901", date(1901, 3, 12), date(1901, 3, 12)),
        ("mars 1901", date(1901, 3, 1), date(1901, 3, 31)),
        ("1901", date(1901, 1, 1), date(1901, 12, 31)),
        ("vers 1850", date(1845, 1, 1), date(1855, 12, 31)),
        ("estimé 1850", date(1845, 1, 1), date(1855, 12, 31)),
        ("calculé mars 1850", date(1845, 3, 1), date(1855, 3, 31)),
        ("vers le 29 février 1852", date(1847, 2, 28), date(1857, 2, 28)),
        ("avant 1900", None, date(1899, 12, 31)),
        ("avant mars 1900", None, date(1900, 2, 28)),
        ("avant le 12 mars 1900", None, date(1900, 3, 11)),
        ("après 1820", date(1821, 1, 1), None),
        ("après mars 1820", date(1820, 4, 1), None),
        ("entre 1820 et 1825", date(1820, 1, 1), date(1825, 12, 31)),
        ("de mars 1820 à avril 1825", date(1820, 3, 1), date(1825, 4, 30)),
        ("à partir de 1820", date(1820, 1, 1), None),
        ("jusqu'en 1825", None, date(1825, 12, 31)),
        ("vers 3", date(1, 1, 1), date(8, 12, 31)),
        ("avant le 1er janvier 1", None, date(1, 1, 1)),
        ("après 9999", date(9999, 12, 31), None),
    ],
)
def test_bounds(text, min_date, max_date):
    value = parse_date(text)
    assert value.min_date == min_date
    assert value.max_date == max_date


def test_about_margin_is_documented_constant():
    assert parse_date("vers 1850").min_date.year == 1850 - ABOUT_MARGIN_YEARS


def test_uninterpreted_has_no_bounds_nor_sort_key():
    value = GenealogicalDate.uninterpreted("@#DJULIAN@ 1700")
    assert value.min_date is None
    assert value.max_date is None
    assert value.sort_key is None
    assert value.precision is None


@pytest.mark.parametrize(
    ("text", "precision"),
    [("12 mars 1901", Precision.DAY), ("vers mars 1901", Precision.MONTH), ("1901", "year")],
)
def test_precision(text, precision):
    assert parse_date(text).precision == precision


@pytest.mark.parametrize(
    ("text", "start", "end", "expected"),
    [
        ("1850", date(1800, 1, 1), date(1900, 1, 1), True),
        ("1850", date(1851, 1, 1), None, False),
        ("1850", None, date(1849, 12, 31), False),
        ("1850", None, None, True),
        ("vers 1850", date(1855, 6, 1), date(1860, 1, 1), True),
        ("vers 1850", date(1856, 1, 1), date(1860, 1, 1), False),
        ("avant 1850", date(1700, 1, 1), date(1710, 1, 1), True),
        ("avant 1850", date(1850, 1, 1), date(1860, 1, 1), False),
        ("après 1850", date(1900, 1, 1), date(1910, 1, 1), True),
        ("après 1850", date(1800, 1, 1), date(1850, 12, 31), False),
        ("entre 1820 et 1825", date(1825, 12, 31), date(1830, 1, 1), True),
        ("entre 1820 et 1825", date(1826, 1, 1), date(1830, 1, 1), False),
    ],
)
def test_may_overlap(text, start, end, expected):
    assert parse_date(text).may_overlap(start, end) is expected


def test_uninterpreted_never_overlaps():
    assert not GenealogicalDate.uninterpreted("?").may_overlap(None, None)


# Tri


def sorted_texts(texts):
    return [str(d) for d in sorted(parse_input(t) for t in texts)]


def test_sort_places_dates_around_their_reference():
    expected = [
        "1849",
        "31 décembre 1849",
        "avant 1850",
        "jusqu'en 1850",
        "vers 1850",
        "estimé 1850",
        "calculé 1850",
        "1850",
        "janvier 1850",
        "1er janvier 1850",
        "entre 1850 et 1851",
        "entre 1850 et 1852",
        "de 1850 à 1851",
        "à partir de 1850",
        "mars 1850",
        "31 décembre 1850",
        "après 1850",
        "1851",
        "(texte libre)",
    ]
    shuffled = expected[::2] + expected[1::2]
    assert sorted_texts(shuffled) == [str(parse_input(t)) for t in expected]


def test_sort_key_orders_like_python_sort():
    values = sorted(parse_date(t) for t in ["après 1850", "1850", "avant 1850", "vers 1850"])
    keys = [v.sort_key for v in values]
    assert keys == sorted(keys)
    assert len(set(keys)) == len(keys)


def test_sort_key_fits_in_32_bit_integer():
    assert parse_date("après 9999").sort_key < 2**31 - 1
    assert parse_date("avant 1").sort_key >= 0


def test_sort_is_stable_for_equal_values():
    a, b = parse_date("v. 1850"), parse_date("ca 1850")
    assert a == b
    assert hash(a) == hash(b)
    assert not a < b
    assert not b < a
    assert a <= b


def test_uninterpreted_dates_sort_last_by_text():
    values = [
        GenealogicalDate.uninterpreted("b"),
        parse_date("9999"),
        GenealogicalDate.uninterpreted("a"),
    ]
    assert [str(v) for v in sorted(values)] == ["9999", "a", "b"]


def test_comparison_with_other_types_is_not_supported():
    with pytest.raises(TypeError):
        _ = parse_date("1850") < 1850
