"""La galerie des documents de la fiche, et la page d'un document (#24)."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.documents import services
from apps.documents.models import Document, DocumentPerson
from apps.genealogy.models import Event, Person, Union

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def make_document(title="Acte de mariage", content=b"%PDF-1.7\n", **fields):
    return Document.objects.create(title=title, file=SimpleUploadedFile("acte", content), **fields)


@pytest.fixture
def couple():
    jean = Person.objects.create(given_names="Jean", surname="Dupont")
    marie = Person.objects.create(given_names="Marie", surname="Martin")
    union = Union.objects.create(partner1=jean, partner2=marie)
    wedding = Event.objects.create(kind=Event.Kind.MARRIAGE, union=union, date="1901")
    return jean, marie, union, wedding


def get(client, name, pk, **query):
    response = client.get(reverse(name, args=[pk]), query)
    assert response.status_code == 200
    return response.content.decode()


def test_person_page_shows_documents_and_links_sources_to_the_page(client, couple):
    jean, *_, wedding = couple
    document = make_document(date="1901")
    services.add_evidence(document, event=wedding, page=3)

    html = get(client, "core:person", jean.pk)

    url = reverse("core:document", args=[document.pk])
    assert reverse("core:document_thumbnail", args=[document.pk]) in html
    assert "Conjoint" in html
    assert f'href="{url}?page=3#visionneuse"' in html
    assert f'href="{url}fichier/#page=3"' in html


def test_document_page_shows_viewer_people_and_proofs(client, couple):
    jean, marie, _, wedding = couple
    document = make_document(transcription="Ce jour fictif.")
    services.add_evidence(document, event=wedding, page=2)

    html = get(client, "core:document", document.pk, page=2)

    file_url = reverse("core:document_file", args=[document.pk])
    assert f'<iframe src="{file_url}#page=2"' in html
    assert "Ce jour fictif." in html
    for person in (jean, marie):
        assert reverse("core:person", args=[person.pk]) in html
    assert "Mariage" in html
    assert reverse("admin:documents_document_change", args=[document.pk]) in html
    assert 'href="?page=2#visionneuse"' in html


@pytest.mark.parametrize("page", ["0", "-1", "deux"])
def test_document_page_ignores_an_invalid_page(client, page):
    document = make_document()

    html = get(client, "core:document", document.pk, page=page)

    assert "#page=" not in html


def test_image_document_has_a_zoomable_viewer(client):
    document = make_document(content=b"\x89PNG\r\n\x1a\n")

    html = get(client, "core:document", document.pk, page=2)

    assert 'data-role="stage"' in html
    assert "js/document/main.js" in html
    assert "<iframe" not in html
    assert "#page=" not in html


def test_document_page_says_when_the_file_is_missing(client):
    document = make_document()
    document.file.storage.delete(document.file.name)

    html = get(client, "core:document", document.pk)

    assert "introuvable" in html
    assert "<iframe" not in html


def test_unknown_document_is_a_404(client):
    assert client.get(reverse("core:document", args=[999])).status_code == 404


@pytest.mark.parametrize("count", [1, 5])
def test_document_page_query_count_is_fixed(client, couple, django_assert_num_queries, count):
    jean, *_, wedding = couple
    document = make_document()
    services.add_evidence(document, event=wedding)
    document.events.add(wedding)
    for i in range(count):
        person = Person.objects.create(given_names=f"Témoin {i}")
        DocumentPerson.objects.create(document=document, person=person)
        birth = Event.objects.create(kind=Event.Kind.BIRTH, person=person)
        services.add_evidence(document, event=birth)

    # document, personnes, leurs dates, preuves, événements et unions illustrés,
    # citations non reliées
    with django_assert_num_queries(7):
        get(client, "core:document", document.pk)
