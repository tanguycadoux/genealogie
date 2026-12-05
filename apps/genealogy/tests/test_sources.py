"""Tests des sources et des citations : sujet, contraintes, suppressions et lectures."""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import ProtectedError

from apps.genealogy.models import Citation, Event, Person, Place, Source, Union
from apps.genealogy.services import person_citations, union_citations

pytestmark = pytest.mark.django_db


@pytest.fixture
def jean():
    return Person.objects.create(given_names="Jean", surname="Dupont", sex=Person.Sex.MALE)


@pytest.fixture
def marie():
    return Person.objects.create(given_names="Marie", surname="Martin", sex=Person.Sex.FEMALE)


@pytest.fixture
def union(jean, marie):
    return Union.objects.create(partner1=jean, partner2=marie, kind=Union.Kind.MARRIAGE)


@pytest.fixture
def birth(jean):
    brest = Place.objects.create(name="Brest", kind=Place.Kind.MUNICIPALITY)
    return Event.objects.create(kind=Event.Kind.BIRTH, person=jean, date="3 mars 1901", place=brest)


@pytest.fixture
def registry():
    return Source.objects.create(
        title="État civil de Brest, naissances 1901",
        repository="Archives départementales du Finistère",
        call_number="3 E 12/4",
        url="https://recherche.archives.finistere.fr/",
    )


# Sources


def test_create_a_source(registry):
    registry.full_clean()
    assert str(registry) == "État civil de Brest, naissances 1901"


def test_source_str_shows_its_author():
    source = Source(title="Histoire de la famille Dupont", author="Paul Dupont")
    assert str(source) == "Histoire de la famille Dupont (Paul Dupont)"


def test_source_title_is_required():
    with pytest.raises(ValidationError) as excinfo:
        Source(title="").full_clean()
    assert "title" in excinfo.value.message_dict


def test_source_url_must_be_valid():
    with pytest.raises(ValidationError) as excinfo:
        Source(title="Registre", url="pas un lien").full_clean()
    assert "url" in excinfo.value.message_dict


def test_source_gedcom_id_is_unique():
    Source.objects.create(title="Registre A", gedcom_id="@S1@")
    with pytest.raises(IntegrityError):
        Source.objects.create(title="Registre B", gedcom_id="@S1@")


def test_source_gedcom_id_uniqueness_is_checked_by_full_clean():
    Source.objects.create(title="Registre A", gedcom_id="@S1@")
    with pytest.raises(ValidationError, match="déjà cet identifiant GEDCOM"):
        Source(title="Registre B", gedcom_id="@S1@").full_clean()


def test_several_sources_without_gedcom_id():
    Source.objects.create(title="Registre A")
    Source.objects.create(title="Registre B")
    Source(title="Registre C").full_clean()
    assert Source.objects.filter(gedcom_id="").count() == 2


def test_sources_are_ordered_by_title():
    Source.objects.create(title="Recensement 1906")
    Source.objects.create(title="Mémoires")
    assert [s.title for s in Source.objects.all()] == ["Mémoires", "Recensement 1906"]


# Citations : sujet


def test_cite_a_source_for_an_event(registry, birth):
    citation = Citation.objects.create(
        source=registry,
        event=birth,
        page="acte 12",
        text="L'an mil neuf cent un, le trois mars…",
        confidence=Citation.Confidence.PRIMARY,
    )
    citation.full_clean()

    assert list(birth.citations.all()) == [citation]
    assert list(registry.citations.all()) == [citation]
    assert citation.subject == birth
    assert str(citation) == (
        "État civil de Brest, naissances 1901, acte 12 "
        "(Naissance de Jean DUPONT, 3 mars 1901, Brest)"
    )


def test_cite_a_source_for_a_person(registry, jean):
    citation = Citation.objects.create(source=registry, person=jean)
    citation.full_clean()

    assert list(jean.citations.all()) == [citation]
    assert citation.subject == jean
    assert str(citation) == "État civil de Brest, naissances 1901 (Jean DUPONT)"


def test_cite_a_source_for_a_union(registry, union):
    citation = Citation.objects.create(source=registry, union=union, page="f° 3")
    citation.full_clean()

    assert list(union.citations.all()) == [citation]
    assert citation.subject == union
    assert (
        str(citation) == "État civil de Brest, naissances 1901, f° 3 (Jean DUPONT & Marie MARTIN)"
    )


def test_citation_without_subject_shows_only_its_reference(registry):
    citation = Citation(source=registry, page="acte 12")
    assert citation.subject is None
    assert str(citation) == "État civil de Brest, naissances 1901, acte 12"


def test_confidence_is_optional(registry, jean):
    citation = Citation.objects.create(source=registry, person=jean)
    citation.full_clean()
    assert citation.confidence is None


@pytest.mark.parametrize(
    "subject",
    [
        pytest.param({}, id="aucun"),
        pytest.param({"event": True, "person": True}, id="événement et personne"),
        pytest.param({"event": True, "union": True}, id="événement et union"),
        pytest.param({"person": True, "union": True}, id="personne et union"),
        pytest.param({"event": True, "person": True, "union": True}, id="les trois"),
    ],
)
def test_citation_has_exactly_one_subject(registry, birth, jean, union, subject):
    objects = {"event": birth, "person": jean, "union": union}
    citation = Citation(source=registry, **{key: objects[key] for key in subject})

    with pytest.raises(ValidationError, match="un seul des trois"):
        citation.full_clean()
    with pytest.raises(IntegrityError):
        citation.save()


def test_confidence_out_of_range_is_refused_by_full_clean(registry, jean):
    with pytest.raises(ValidationError) as excinfo:
        Citation(source=registry, person=jean, confidence=4).full_clean()
    assert "confidence" in excinfo.value.message_dict


def test_confidence_out_of_range_is_refused_by_the_database(registry, jean):
    with pytest.raises(IntegrityError):
        Citation.objects.create(source=registry, person=jean, confidence=4)


# Suppressions


def test_deleting_an_event_deletes_its_citations_but_not_the_source(registry, birth):
    Citation.objects.create(source=registry, event=birth)

    birth.delete()

    assert not Citation.objects.exists()
    assert Source.objects.filter(pk=registry.pk).exists()


def test_deleting_a_person_deletes_its_citations_and_those_of_its_events(registry, jean, birth):
    Citation.objects.create(source=registry, person=jean)
    Citation.objects.create(source=registry, event=birth)

    jean.delete()

    assert not Citation.objects.exists()
    assert Source.objects.filter(pk=registry.pk).exists()


def test_deleting_a_union_deletes_its_citations(registry, union):
    marriage = Event.objects.create(kind=Event.Kind.MARRIAGE, union=union)
    Citation.objects.create(source=registry, union=union)
    Citation.objects.create(source=registry, event=marriage)

    union.delete()

    assert not Citation.objects.exists()


def test_deleting_a_partner_keeps_the_union_citations(registry, jean, union):
    citation = Citation.objects.create(source=registry, union=union)

    jean.delete()

    assert Citation.objects.get() == citation


def test_a_cited_source_cannot_be_deleted(registry, jean):
    Citation.objects.create(source=registry, person=jean)

    with pytest.raises(ProtectedError):
        registry.delete()


def test_an_uncited_source_can_be_deleted(registry):
    registry.delete()
    assert not Source.objects.exists()


# Lectures (services)


def test_person_citations_include_those_of_its_events(registry, jean, marie, birth, union):
    direct = Citation.objects.create(source=registry, person=jean)
    on_birth = Citation.objects.create(source=registry, event=birth)
    # Ni les citations d'une autre personne, ni celles des unions.
    Citation.objects.create(source=registry, person=marie)
    Citation.objects.create(source=registry, union=union)
    marriage = Event.objects.create(kind=Event.Kind.MARRIAGE, union=union)
    Citation.objects.create(source=registry, event=marriage)

    assert person_citations(jean) == [direct, on_birth]


def test_union_citations_include_those_of_its_events(registry, jean, union, birth):
    direct = Citation.objects.create(source=registry, union=union)
    marriage = Event.objects.create(kind=Event.Kind.MARRIAGE, union=union)
    on_marriage = Citation.objects.create(source=registry, event=marriage)
    Citation.objects.create(source=registry, person=jean)
    Citation.objects.create(source=registry, event=birth)

    assert union_citations(union) == [direct, on_marriage]


def test_person_citations_take_one_query(registry, jean, birth, django_assert_num_queries):
    Citation.objects.create(source=registry, person=jean, page="p. 1")
    for page in ("acte 12", "acte 13", "acte 14"):
        Citation.objects.create(source=registry, event=birth, page=page)
    jean = Person.objects.get(pk=jean.pk)

    with django_assert_num_queries(1):
        labels = [str(citation) for citation in person_citations(jean)]

    assert len(labels) == 4


def test_union_citations_take_one_query(registry, union, django_assert_num_queries):
    marriage = Event.objects.create(kind=Event.Kind.MARRIAGE, union=union, date="1925")
    Citation.objects.create(source=registry, union=union)
    Citation.objects.create(source=registry, event=marriage)
    union = Union.objects.select_related("partner1", "partner2").get(pk=union.pk)

    with django_assert_num_queries(1):
        labels = [str(citation) for citation in union_citations(union)]

    assert len(labels) == 2
