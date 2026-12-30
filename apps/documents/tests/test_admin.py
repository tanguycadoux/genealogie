"""Saisie des documents par l'administration (#22)."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.documents import services
from apps.documents.models import Document, DocumentPerson, Evidence
from apps.genealogy.models import Citation, Event, EventParticipant, Person, Source, Union

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.7\n"
PNG = b"\x89PNG\r\n\x1a\n"
PREFIXES = ("person_links", "evidences", "evidences-2")


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def family():
    jean = Person.objects.create(given_names="Jean", surname="Dupont")
    marie = Person.objects.create(given_names="Marie", surname="Martin")
    paul = Person.objects.create(given_names="Paul", surname="Témoin")
    union = Union.objects.create(partner1=jean, partner2=marie)
    wedding = Event.objects.create(kind=Event.Kind.MARRIAGE, union=union, date="1901")
    EventParticipant.objects.create(event=wedding, person=paul, role="witness")
    return jean, marie, paul, wedding


def payload(**inlines):
    """Données du formulaire ; ``inlines`` : préfixe (``_`` pour ``-``) → lignes."""
    data = {"title": "Acte de mariage", "kind": "civil_record"}
    for prefix in PREFIXES:
        rows = inlines.get(prefix.replace("-", "_"), [])
        initial = sum("id" in row for row in rows)
        data |= {f"{prefix}-TOTAL_FORMS": len(rows), f"{prefix}-INITIAL_FORMS": initial}
        for index, row in enumerate(rows):
            data |= {f"{prefix}-{index}-{name}": value for name, value in row.items()}
    return data


def add(client, content=PDF, **inlines):
    data = payload(**inlines) | {"file": SimpleUploadedFile("acte", content)}
    return client.post(reverse("admin:documents_document_add"), data)


def change(client, document, **inlines):
    url = reverse("admin:documents_document_change", args=[document.pk])
    data = payload(**inlines) | ({"source": document.source_id} if document.source_id else {})
    return client.post(url, data)


def test_upload_with_persons_and_proofs(admin_client, family):
    jean, marie, paul, wedding = family

    response = add(
        admin_client,
        person_links=[{"person": jean.pk, "role": "subject"}],
        evidences_2=[{"event": wedding.pk, "page": "2", "confidence": "3"}],
    )

    assert response.status_code == 302
    document = Document.objects.get()
    assert document.source.title == "Acte de mariage"
    evidence = Evidence.objects.get()
    assert (evidence.citation.event, evidence.page, evidence.citation.confidence) == (
        wedding,
        2,
        3,
    )
    # La personne saisie garde son rôle ; la preuve n'ajoute que l'autre conjoint.
    assert set(document.person_links.values_list("person", "role")) == {
        (jean.pk, "subject"),
        (marie.pk, "spouse"),
    }


@pytest.mark.parametrize(
    ("content", "rows", "message"),
    [
        (PNG, [{"page": "1"}], "Seul un PDF a des pages."),
        (PDF, [{"page": "1"}, {"page": "1"}], "Cette preuve est déjà enregistrée."),
        (PDF, [{"event": "", "page": "1"}], "Choisir un événement, une union ou une personne."),
        (PDF, [{"page": "0"}], "Les pages se comptent à partir de 1."),
    ],
)
def test_refused_proofs_are_explained(admin_client, family, content, rows, message):
    *_, wedding = family

    response = add(admin_client, content, evidences_2=[{"event": wedding.pk} | r for r in rows])

    assert response.status_code == 200
    assert message in response.content.decode()
    assert not Document.objects.exists()
    assert not Source.objects.exists()


def test_refused_file_is_explained(admin_client):
    response = add(admin_client, b"GIF89a")

    assert "Format refusé" in response.content.decode()


def test_edit_the_page_then_remove_the_proof(admin_client, family):
    *_, wedding = family
    add(admin_client, evidences_2=[{"event": wedding.pk, "page": "2"}])
    document = Document.objects.get()
    evidence = Evidence.objects.get()
    row = {"id": evidence.pk, "document": document.pk, "page": "5"}

    assert change(admin_client, document, evidences=[row]).status_code == 302
    evidence.refresh_from_db()
    assert evidence.page == 5

    repeated = [{"event": wedding.pk, "page": "5"}]
    response = change(admin_client, document, evidences=[row], evidences_2=repeated)
    assert "Cette preuve est déjà enregistrée." in response.content.decode()

    assert change(admin_client, document, evidences=[row | {"DELETE": "on"}]).status_code == 302
    assert not Evidence.objects.exists()
    assert not Citation.objects.exists()


def test_removing_a_proof_keeps_a_citation_that_says_more(family):
    *_, wedding = family
    source = Source.objects.create(title="Registre fictif")
    citation = Citation.objects.create(source=source, event=wedding, page="f. 12")
    document = Document.objects.create(title="x", file=SimpleUploadedFile("a", PDF))

    services.remove_evidence(services.attach_citation(document, citation))

    assert Citation.objects.get() == citation


def test_add_the_participants_in_one_click(admin_client, family):
    jean, marie, paul, wedding = family
    add(admin_client, evidences_2=[{"event": wedding.pk}])
    document = Document.objects.get()
    change_url = reverse("admin:documents_document_change", args=[document.pk])
    url = reverse("admin:documents_document_participants", args=[document.pk])
    assert "Ajouter les participants" in admin_client.get(change_url).content.decode()

    admin_client.get(url)
    assert not DocumentPerson.objects.filter(person=paul).exists()
    admin_client.post(url)

    assert DocumentPerson.objects.get(person=paul).role == "witness"
    assert "Ajouter les participants" not in admin_client.get(change_url).content.decode()


def test_the_file_is_linked_through_the_application(admin_client):
    add(admin_client)
    document = Document.objects.get()

    url = reverse("admin:documents_document_change", args=[document.pk])
    html = admin_client.get(url).content.decode()

    assert reverse("core:document_file", args=[document.pk]) in html
    assert document.file.name not in html


def test_search_by_title_or_person(admin_client, family):
    jean, *_ = family
    add(admin_client, person_links=[{"person": jean.pk, "role": "subject"}])
    url = reverse("admin:documents_document_changelist")

    for query, found in [("mariage", 1), ("dupont", 1), ("martin", 0)]:
        assert admin_client.get(url, {"q": query}).context["cl"].result_count == found


def test_person_and_event_pages_list_their_documents(admin_client, family):
    jean, *_, wedding = family
    add(admin_client, evidences_2=[{"event": wedding.pk}])
    document = Document.objects.get()
    link = reverse("admin:documents_document_change", args=[document.pk])

    for name, pk in [("person", jean.pk), ("event", wedding.pk)]:
        response = admin_client.get(reverse(f"admin:genealogy_{name}_change", args=[pk]))
        assert link in response.content.decode()
    for name in ["person", "event"]:
        assert admin_client.get(reverse(f"admin:genealogy_{name}_add")).status_code == 200
