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
PREFIXES = ("person_links", "evidences")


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


def make_document(content=PDF, *persons, **fields):
    fields = {"title": "Acte de mariage"} | fields
    document = Document.objects.create(file=SimpleUploadedFile("acte", content), **fields)
    for person in persons:
        DocumentPerson.objects.create(document=document, person=person)
    return document


def proofs(client, document, checked=(), new=(), **fields):
    """Envoie la page « preuves » ; ``checked`` : clés des lignes cochées."""
    data = {f"check-{key}": "on" for key in checked} | fields
    data |= {"new-TOTAL_FORMS": len(new), "new-INITIAL_FORMS": 0}
    for index, row in enumerate(new):
        data |= {f"new-{index}-{name}": value for name, value in row.items()}
    url = reverse("admin:documents_document_proofs", args=[document.pk])
    return client.post(url, data)


def add(client, content=PDF, **inlines):
    data = payload(**inlines) | {"file": SimpleUploadedFile("acte", content), "_save": ""}
    return client.post(reverse("admin:documents_document_add"), data)


def change(client, document, **inlines):
    url = reverse("admin:documents_document_change", args=[document.pk])
    data = payload(**inlines) | ({"source": document.source_id} if document.source_id else {})
    return client.post(url, data)


def test_refused_file_is_explained(admin_client):
    response = add(admin_client, b"GIF89a")

    assert "Format refusé" in response.content.decode()


def test_edit_the_page_then_remove_the_proof(admin_client, family):
    *_, wedding = family
    document = make_document()
    evidence = services.add_evidence(document, event=wedding, page=2)
    row = {"id": evidence.pk, "document": document.pk, "page": "5"}

    assert change(admin_client, document, evidences=[row]).status_code == 302
    evidence.refresh_from_db()
    assert evidence.page == 5

    assert change(admin_client, document, evidences=[row | {"DELETE": "on"}]).status_code == 302
    assert not Evidence.objects.exists()
    assert not Citation.objects.exists()


def test_removing_a_proof_keeps_a_citation_that_says_more(family):
    *_, wedding = family
    source = Source.objects.create(title="Registre fictif")
    citation = Citation.objects.create(source=source, event=wedding)
    document = make_document()

    services.remove_evidence(services.attach_citation(document, citation))

    assert Citation.objects.get() == citation


def test_add_the_participants_in_one_click(admin_client, family):
    jean, marie, paul, wedding = family
    document = make_document()
    services.add_evidence(document, event=wedding)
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
    document = make_document()
    services.add_evidence(document, event=wedding)
    link = reverse("admin:documents_document_change", args=[document.pk])

    for name, pk in [("person", jean.pk), ("event", wedding.pk)]:
        response = admin_client.get(reverse(f"admin:genealogy_{name}_change", args=[pk]))
        assert link in response.content.decode()
    for name in ["person", "event"]:
        assert admin_client.get(reverse(f"admin:genealogy_{name}_add")).status_code == 200


def test_a_new_document_leads_to_its_proofs(admin_client, family):
    jean, *_ = family

    response = add(admin_client, person_links=[{"person": jean.pk, "role": "subject"}])

    document = Document.objects.get()
    url = reverse("admin:documents_document_proofs", args=[document.pk])
    assert response.url == url
    page = admin_client.get(url).content.decode()
    assert "Mariage, 1901" in page
    assert "Créer un événement qui manque" in page
    assert (
        "aucune personne"
        in admin_client.get(
            reverse("admin:documents_document_proofs", args=[make_document().pk])
        ).content.decode()
    )


def test_check_several_events_and_create_the_missing_ones(admin_client, family):
    jean, marie, paul, wedding = family
    birth = Event.objects.create(kind="birth", person=jean, date="1875")
    document = make_document(PDF, jean, marie)

    response = proofs(
        admin_client,
        document,
        checked=[f"event-{wedding.pk}", f"event-{birth.pk}"],
        new=[
            {"subject": f"person-{marie.pk}", "kind": "birth", "date": "1880", "page": "2"},
            {
                "subject": f"person-{jean.pk}",
                "kind": "occupation",
                "description": "Laboureur",
                "confidence": "2",
            },
        ],
        **{
            f"page-event-{wedding.pk}": "1",
            f"confidence-event-{wedding.pk}": "2",
            f"confidence-event-{birth.pk}": "3",
        },
    )

    assert response.status_code == 302
    created = Event.objects.get(kind="birth", person=marie)
    assert str(created.date) == "1880"
    found = {(e.citation.event, e.page) for e in Evidence.objects.all()}
    job = Event.objects.get(kind="occupation")
    assert job.description == "Laboureur"
    assert found == {(wedding, 1), (birth, None), (created, 2), (job, None)}
    confidences = {c.event: c.confidence for c in Citation.objects.all()}
    assert confidences == {wedding: 2, birth: 3, created: None, job: 2}
    assert Source.objects.get().title == "Acte de mariage"
    page = admin_client.get(response.url.replace("/change/", "/preuves/")).content.decode()
    assert "déjà prouvé par ce document, page 1" in page


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ({"kind": "birth"}, "Choisir l&#x27;événement et la personne"),
        ({"subject": "person", "kind": "marriage"}, "Ce type d&#x27;événement concerne une union"),
        ({"subject": "person", "kind": "birth"}, "Cet événement est déjà saisi"),
    ],
)
def test_refused_new_event_saves_nothing(admin_client, family, row, message):
    jean, *_, wedding = family
    Event.objects.create(kind="birth", person=jean)
    document = make_document(PDF, jean)
    if "subject" in row:
        row = row | {"subject": f"person-{jean.pk}"}

    response = proofs(admin_client, document, checked=[f"event-{wedding.pk}"], new=[row])

    assert response.status_code == 200
    assert message in response.content.decode()
    assert not Evidence.objects.exists()
    assert Event.objects.count() == 2


def imported(event, title, **fields):
    source = Source.objects.create(title=title)
    return Citation.objects.create(source=source, event=event, **fields)


def test_same_act_attaches_the_file_to_the_existing_citation(admin_client, family):
    jean, *_ = family
    death = Event.objects.create(kind="death", person=jean)
    old = imported(death, "Décès Fictif Jean", page="f. 3")
    document = make_document(PDF, jean)
    key = f"event-{death.pk}"

    unanswered = proofs(admin_client, document, checked=[key])
    assert "Dire si c&#x27;est le même acte." in unanswered.content.decode()

    proofs(admin_client, document, checked=[key], **{f"same-{key}": old.pk})

    document.refresh_from_db()
    assert Evidence.objects.get().citation == old
    assert document.source is None
    assert Citation.objects.count() == Source.objects.count() == 1
    # Retirer la preuve garde ce qui existait avant le fichier.
    services.remove_evidence(Evidence.objects.get())
    assert Citation.objects.get() == old


def test_a_new_proof_does_not_cite_the_source_of_an_attached_act(admin_client, family):
    jean, marie, *_ = family
    first = Event.objects.create(kind="birth", person=jean)
    second = Event.objects.create(kind="birth", person=marie)
    old = imported(first, "Naissance Fictif Jean")
    document = make_document(PDF, jean, marie, title="Naissances 1900-1909")
    keys = [f"event-{first.pk}", f"event-{second.pk}"]

    proofs(admin_client, document, checked=keys, **{f"same-{keys[0]}": old.pk})

    assert Citation.objects.get(event=first) == old
    assert Citation.objects.get(event=second).source.title == "Naissances 1900-1909"


def test_another_act_adds_a_second_proof_and_two_sources_can_both_be_attached(admin_client, family):
    jean, marie, *_, wedding = family
    birth = Event.objects.create(kind="birth", person=jean)
    first, second = imported(wedding, "Mariage fictif"), imported(birth, "Naissance fictive")
    document = make_document(PDF, jean, marie)
    keys = [f"event-{wedding.pk}", f"event-{birth.pk}"]

    proofs(
        admin_client,
        document,
        checked=keys,
        **{f"same-{keys[0]}": first.pk, f"same-{keys[1]}": "new"},
    )

    assert Citation.objects.filter(event=birth).count() == 2
    assert Citation.objects.get(evidence__isnull=True) == second

    other = make_document(PDF, jean)
    third = imported(wedding, "Contrat fictif")
    proofs(
        admin_client,
        other,
        checked=keys,
        **{f"same-{keys[0]}": third.pk, f"same-{keys[1]}": second.pk},
    )
    other.refresh_from_db()
    assert other.source is None
    assert {e.citation for e in other.evidences.all()} == {second, third}


def test_link_a_citation_of_the_same_source_entered_elsewhere(admin_client, client, family):
    jean, marie, paul, wedding = family
    birth = Event.objects.create(kind="birth", person=jean)
    document = make_document(PDF, jean)
    services.add_evidence(document, event=birth)
    typed = Citation.objects.create(source=document.source, event=wedding)
    # Ni une autre source, ni les personnes hors du document, ni ce qui est déjà prouvé.
    imported(wedding, "Autre acte")
    Citation.objects.create(source=document.source, person=paul)
    Citation.objects.create(source=document.source, event=birth)
    assert services.unlinked_citations(document) == [typed]

    link_url = reverse("admin:documents_document_link", args=[document.pk])
    public = client.get(reverse("core:document", args=[document.pk])).content.decode()
    assert "Les relier à ce document" in public
    change_url = reverse("admin:documents_document_change", args=[document.pk])
    assert link_url in admin_client.get(change_url).content.decode()

    admin_client.post(link_url, {"citation": [typed.pk]})

    assert typed.evidence.document == document
    assert services.unlinked_citations(document) == []


REFERENCE = {"repository": "AD fictives", "call_number": "3 E 1", "url": "https://example.org/a"}


def edit(client, document, **fields):
    url = reverse("admin:documents_document_change", args=[document.pk])
    return client.post(url, payload() | {"title": document.title} | fields)


def test_the_reference_typed_on_the_document_makes_its_source(admin_client):
    data = payload() | REFERENCE | {"file": SimpleUploadedFile("acte", PDF)}
    admin_client.post(reverse("admin:documents_document_add"), data)

    document, source = Document.objects.get(), Source.objects.get()
    assert document.source == source
    assert (source.title, source.call_number, source.url) == (
        "Acte de mariage",
        "3 E 1",
        "https://example.org/a",
    )
    page = admin_client.get(reverse("admin:documents_document_change", args=[document.pk]))
    assert 'value="3 E 1"' in page.content.decode()

    # Le titre et la cote corrigés sur le document le sont sur sa source.
    changed = REFERENCE | {"call_number": "3 E 2", "title": "Mariage", "source": source.pk}
    assert edit(admin_client, document, **changed).status_code == 302
    source.refresh_from_db()
    assert (source.title, source.call_number, source.repository) == (
        "Mariage",
        "3 E 2",
        "AD fictives",
    )
    assert Source.objects.count() == 1


def test_a_document_without_reference_has_no_source(admin_client):
    add(admin_client)

    assert not Source.objects.exists()


def test_a_shared_source_keeps_its_title(admin_client):
    source = Source.objects.create(title="Acte de mariage")
    document = make_document(source=source)
    make_document(source=source, title="Autre page")

    edit(admin_client, document, title="Page 1", source=source.pk)

    source.refresh_from_db()
    assert source.title == "Acte de mariage"


def test_choosing_an_existing_source_never_overwrites_it(admin_client):
    old = Source.objects.create(title="Ancienne", **REFERENCE)
    register = Source.objects.create(title="Registre", call_number="9 Z 9")
    document = make_document(source=old)

    refused = edit(admin_client, document, source=register.pk, **REFERENCE | {"call_number": "X"})
    assert "indique déjà « 9 Z 9 »" in refused.content.decode()

    assert edit(admin_client, document, source=register.pk, **REFERENCE).status_code == 302
    register.refresh_from_db()
    document.refresh_from_db()
    assert document.source == register
    assert (register.call_number, register.repository) == ("9 Z 9", "")


def test_merge_sources_by_hand(admin_client, family):
    *_, wedding = family
    keep = imported(wedding, "", page="f. 1").source
    duplicate = imported(wedding, "Mariage fictif").source
    duplicate.notes = "note"
    duplicate.save()
    document = make_document(source=duplicate)
    url = reverse("admin:genealogy_source_changelist")
    data = {"action": "merge_selected", "_selected_action": [keep.pk, duplicate.pk]}

    assert "Source à garder" in admin_client.post(url, data).content.decode()
    assert Source.objects.count() == 2
    admin_client.post(url, data | {"target": keep.pk})

    source = Source.objects.get()
    document.refresh_from_db()
    assert (source, source.title, source.notes) == (keep, "Mariage fictif", "note")
    assert document.source == source
    assert Citation.objects.get().page == "f. 1"
