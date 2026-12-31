"""Liens des documents avec les personnes, et preuves (#21)."""

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError

from apps.documents import services
from apps.documents.models import Document, DocumentPerson, Evidence
from apps.genealogy.models import Citation, Event, Person, Source, Union

pytestmark = pytest.mark.django_db

Role = DocumentPerson.Role


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def make_document(title="Acte de mariage", content=b"%PDF-1.7\n", **fields):
    return Document.objects.create(title=title, file=SimpleUploadedFile("acte", content), **fields)


@pytest.fixture
def family():
    jean = Person.objects.create(given_names="Jean", surname="Dupont")
    marie = Person.objects.create(given_names="Marie", surname="Martin")
    union = Union.objects.create(partner1=jean, partner2=marie)
    wedding = Event.objects.create(kind=Event.Kind.MARRIAGE, union=union, date="1901")
    birth = Event.objects.create(kind=Event.Kind.BIRTH, person=jean, date="1875")
    return jean, marie, union, wedding, birth


def roles(document):
    return {(link.person.given_names, link.role) for link in services.document_persons(document)}


def test_one_document_proves_several_events(family):
    jean, marie, union, wedding, birth = family
    document = make_document()

    first = services.add_evidence(document, event=wedding, page=2)
    second = services.add_evidence(document, event=birth, page=3, confidence=2)

    # La source, créée d'après le titre à la première preuve, sert aux suivantes.
    source = Source.objects.get()
    assert source.title == "Acte de mariage"
    assert document.source == source
    assert first.citation.source == second.citation.source == source
    assert (first.citation.event, first.page) == (wedding, 2)
    assert second.citation.confidence == 2
    assert services.document_evidences(document) == [first, second]
    # Jean figure déjà sur le document quand sa naissance est prouvée.
    assert roles(document) == {("Jean", Role.SPOUSE), ("Marie", Role.SPOUSE)}


def test_person_event_adds_its_subject_as_mentioned(family):
    jean, *_, birth = family
    document = make_document()

    services.add_evidence(document, event=birth)

    assert roles(document) == {("Jean", Role.MENTIONED)}


def test_existing_citation_of_the_same_source_is_reused(family):
    *_, wedding, _ = family
    source = Source.objects.create(title="Registre fictif")
    imported = Citation.objects.create(source=source, event=wedding, page="f. 12")
    document = make_document(source=source)

    evidence = services.add_evidence(document, event=wedding, page=1)

    assert evidence.citation == imported
    assert Citation.objects.count() == 1


def test_attach_citation_gives_the_document_its_source(family):
    *_, wedding, birth = family
    citation = Citation.objects.create(
        source=Source.objects.create(title="Registre fictif"), event=wedding
    )
    document = make_document()

    services.attach_citation(document, citation, page=4)

    assert document.source == citation.source
    # Une citation d'une autre source se rattache aussi, en gardant la sienne.
    other = Citation.objects.create(source=Source.objects.create(title="Autre"), event=birth)
    services.attach_citation(document, other)
    assert other.source != document.source


def test_refused_evidence_saves_nothing(family):
    *_, wedding, _ = family
    photo = make_document("Photo", content=b"\x89PNG\r\n\x1a\n")

    with pytest.raises(ValidationError, match="Seul un PDF"):
        services.add_evidence(photo, event=wedding, page=1)
    with pytest.raises(ValueError, match="un seul sujet"):
        services.add_evidence(photo)

    photo.refresh_from_db()
    assert photo.source is None
    assert not Source.objects.exists()
    assert not Citation.objects.exists()


def test_proved_pdf_stays_a_pdf(family):
    *_, wedding, _ = family
    document = make_document()
    services.add_evidence(document, event=wedding, page=1)

    document.file = SimpleUploadedFile("photo.png", b"\x89PNG\r\n\x1a\n")
    with pytest.raises(ValidationError, match="rester un PDF"):
        document.full_clean()


def test_deleting_keeps_citations_and_sources(family):
    *_, wedding, _ = family
    document = make_document()
    services.add_evidence(document, event=wedding)

    document.delete()

    assert Citation.objects.count() == 1
    assert Source.objects.count() == 1
    assert not Evidence.objects.exists()
    assert not DocumentPerson.objects.exists()


def test_removing_a_proof_keeps_a_citation_completed_since(family):
    *_, wedding, _ = family
    evidence = services.add_evidence(make_document(), event=wedding)
    evidence.citation.page = "f. 12"
    evidence.citation.save()

    services.remove_evidence(evidence)

    assert Citation.objects.get().page == "f. 12"
    assert not Evidence.objects.exists()


def test_same_person_with_two_roles_and_document_without_person(family):
    jean, *_ = family
    undated = make_document("Z non daté")
    dated = make_document("Recensement", date="1900-1909")
    for role in (Role.SUBJECT, Role.WITNESS):
        DocumentPerson.objects.create(document=dated, person=jean, role=role)
    DocumentPerson.objects.create(document=undated, person=jean)

    found = services.person_documents(jean)

    assert [(item.document, item.roles) for item in found] == [
        (dated, (Role.SUBJECT, Role.WITNESS)),
        (undated, (Role.MENTIONED,)),
    ]
    assert services.document_persons(make_document("Seul")) == []
    with pytest.raises(IntegrityError):
        DocumentPerson.objects.create(document=dated, person=jean, role=Role.SUBJECT)


def test_illustrated_events_and_unions(family):
    *_, union, wedding, _ = family
    photo = make_document("Photo", content=b"\x89PNG\r\n\x1a\n")

    photo.events.add(wedding)
    photo.unions.add(union)

    assert list(wedding.documents.all()) == list(union.documents.all()) == [photo]
    assert not Citation.objects.exists()


@pytest.mark.parametrize("count", [1, 3])
def test_reads_use_a_fixed_number_of_queries(count, family, django_assert_num_queries):
    jean, marie, union, wedding, birth = family
    document = make_document()
    for subject in [{"event": wedding}, {"event": birth}, {"union": union}][:count]:
        services.add_evidence(document, **subject)

    with django_assert_num_queries(1):
        [str(e.citation.event or e.citation.union) for e in services.document_evidences(document)]
    with django_assert_num_queries(1):
        [str(link) for link in services.document_persons(document)]
    with django_assert_num_queries(1):
        services.person_documents(jean)
