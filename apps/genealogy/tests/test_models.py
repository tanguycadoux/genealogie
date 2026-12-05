"""Tests des modèles du domaine : personnes, unions et filiations."""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from apps.genealogy.models import Filiation, Person, Union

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


# Personnes


def test_person_str_shows_given_names_then_surname_in_capitals(jean):
    assert str(jean) == "Jean DUPONT"


@pytest.mark.parametrize(
    ("given_names", "surname", "expected"),
    [
        ("Jean", "", "Jean"),
        ("", "Dupont", "DUPONT"),
        ("", "", "(sans nom)"),
    ],
)
def test_person_str_with_missing_names(given_names, surname, expected):
    assert str(Person(given_names=given_names, surname=surname)) == expected


def test_person_sex_defaults_to_unknown():
    assert Person.objects.create().sex == Person.Sex.UNKNOWN


def test_person_sex_values_match_gedcom():
    assert set(Person.Sex.values) == {"M", "F", "X", "U"}


def test_person_ordering_by_surname_then_given_names():
    b = Person.objects.create(given_names="Anne", surname="Bernard")
    a2 = Person.objects.create(given_names="Zoé", surname="Arnaud")
    a1 = Person.objects.create(given_names="Luc", surname="Arnaud")

    assert list(Person.objects.all()) == [a1, a2, b]


def test_person_gedcom_id_is_unique_when_set():
    Person.objects.create(gedcom_id="@I1@")

    with pytest.raises(IntegrityError):
        Person.objects.create(gedcom_id="@I1@")


def test_person_gedcom_id_may_be_empty_for_several_people():
    Person.objects.create()
    Person.objects.create()

    assert Person.objects.filter(gedcom_id="").count() == 2


def test_person_gedcom_id_duplicate_is_reported_by_validation():
    Person.objects.create(gedcom_id="@I1@")

    with pytest.raises(ValidationError, match="identifiant GEDCOM"):
        Person(gedcom_id="@I1@").full_clean()


# Unions


def test_union_str_shows_both_partners(jean, marie):
    assert str(Union(partner1=jean, partner2=marie)) == "Jean DUPONT & Marie MARTIN"


def test_union_with_unknown_parent(marie, paul):
    union = Union.objects.create(partner2=marie)
    Filiation.objects.create(child=paul, union=union)

    union.full_clean()
    assert str(union) == "? & Marie MARTIN"
    assert paul.filiations.get().union.partner1 is None


def test_union_with_both_partners_unknown_groups_siblings(paul):
    union = Union.objects.create()
    sister = Person.objects.create(given_names="Lucie", surname="Dupont")
    Filiation.objects.create(child=paul, union=union)
    Filiation.objects.create(child=sister, union=union)

    assert str(union) == "? & ?"
    assert union.filiations.count() == 2


def test_union_kind_defaults_to_unknown(jean, marie):
    assert Union.objects.create(partner1=jean, partner2=marie).kind == Union.Kind.UNKNOWN


def test_person_cannot_be_own_partner_in_database(jean):
    with pytest.raises(IntegrityError):
        Union.objects.create(partner1=jean, partner2=jean)


def test_person_cannot_be_own_partner_in_validation(jean):
    with pytest.raises(ValidationError, match="propre partenaire"):
        Union(partner1=jean, partner2=jean).full_clean()


def test_remarriage_gives_half_siblings(jean, marie, paul):
    claire = Person.objects.create(given_names="Claire", surname="Petit")
    first = Union.objects.create(partner1=jean, partner2=marie, kind=Union.Kind.MARRIAGE)
    second = Union.objects.create(partner1=jean, partner2=claire, kind=Union.Kind.COHABITATION)
    half_sister = Person.objects.create(given_names="Léa", surname="Dupont")
    Filiation.objects.create(child=paul, union=first)
    Filiation.objects.create(child=half_sister, union=second)

    assert set(jean.unions_as_partner1.all()) == {first, second}
    assert marie.unions_as_partner2.get() == first
    assert claire.unions_as_partner2.get() == second
    # Même père, unions différentes : demi-frère et demi-sœur.
    assert first.partner1 == second.partner1
    assert paul.filiations.get().union != half_sister.filiations.get().union


def test_same_person_can_be_partner1_in_one_union_and_partner2_in_another(jean, marie):
    other = Person.objects.create(given_names="Luc", surname="Bernard")
    Union.objects.create(partner1=jean, partner2=marie)
    Union.objects.create(partner1=other, partner2=marie)

    assert marie.unions_as_partner2.count() == 2


def test_union_clean_refuses_a_child_as_partner(jean, marie, paul):
    union = Union.objects.create(partner1=jean, partner2=marie)
    Filiation.objects.create(child=paul, union=union)
    union.partner2 = paul

    with pytest.raises(ValidationError, match="ne peut pas en être partenaire"):
        union.full_clean()


# Filiations


def test_filiation_str(jean, marie, paul):
    union = Union.objects.create(partner1=jean, partner2=marie)
    filiation = Filiation.objects.create(child=paul, union=union)

    assert str(filiation) == "Paul DUPONT, enfant de Jean DUPONT & Marie MARTIN"


def test_filiation_kind_defaults_to_biological(jean, paul):
    union = Union.objects.create(partner1=jean)

    assert Filiation.objects.create(child=paul, union=union).kind == Filiation.Kind.BIOLOGICAL


def test_child_without_known_union(paul):
    assert not paul.filiations.exists()


def test_duplicate_filiation_is_refused_in_database(jean, paul):
    union = Union.objects.create(partner1=jean)
    Filiation.objects.create(child=paul, union=union)

    with pytest.raises(IntegrityError):
        Filiation.objects.create(child=paul, union=union, kind=Filiation.Kind.ADOPTED)


def test_duplicate_filiation_is_refused_in_validation(jean, paul):
    union = Union.objects.create(partner1=jean)
    Filiation.objects.create(child=paul, union=union)

    with pytest.raises(ValidationError, match="déjà rattaché"):
        Filiation(child=paul, union=union).full_clean()


def test_child_can_have_biological_and_adoptive_filiations(jean, marie, paul):
    birth = Union.objects.create(partner2=marie)
    adoption = Union.objects.create(partner1=jean)
    Filiation.objects.create(child=paul, union=birth, kind=Filiation.Kind.BIOLOGICAL)
    Filiation.objects.create(child=paul, union=adoption, kind=Filiation.Kind.ADOPTED)

    kinds = set(paul.filiations.values_list("kind", flat=True))
    assert kinds == {Filiation.Kind.BIOLOGICAL, Filiation.Kind.ADOPTED}


def test_child_cannot_be_partner_of_own_union(jean, paul):
    union = Union.objects.create(partner1=jean, partner2=paul)

    with pytest.raises(ValidationError) as excinfo:
        Filiation(child=paul, union=union).full_clean()

    assert [error.code for error in excinfo.value.error_dict["child"]] == ["child_is_partner"]


# Suppression


def test_deleting_a_partner_keeps_union_children_and_other_partner(jean, marie, paul):
    union = Union.objects.create(partner1=jean, partner2=marie)
    Filiation.objects.create(child=paul, union=union)

    jean.delete()

    union.refresh_from_db()
    assert union.partner1 is None
    assert union.partner2 == marie
    assert union.filiations.get().child == paul


def test_deleting_a_child_removes_only_its_filiations(jean, marie, paul):
    union = Union.objects.create(partner1=jean, partner2=marie)
    Filiation.objects.create(child=paul, union=union)

    paul.delete()

    assert not Filiation.objects.exists()
    assert Union.objects.filter(pk=union.pk).exists()
    assert Person.objects.count() == 2


def test_deleting_a_union_keeps_partners_and_children(jean, marie, paul):
    union = Union.objects.create(partner1=jean, partner2=marie)
    Filiation.objects.create(child=paul, union=union)

    union.delete()

    assert not Filiation.objects.exists()
    assert Person.objects.count() == 3
