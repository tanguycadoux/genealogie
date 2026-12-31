"""Tests du tableau des personnes (#82) : manques, preuves, tri, filtres et requêtes."""

from datetime import date

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.core import person_table
from apps.documents import services as document_services
from apps.documents.models import Document, DocumentPerson
from apps.genealogy import services
from apps.genealogy.models import Citation, Event, Person, Place, Source

pytestmark = pytest.mark.django_db

TODAY = date(2026, 6, 1)


def rows():
    people = list(Person.objects.all())
    services.load_vital_events(people)
    return {row.person.given_names: row for row in person_table.build_rows(people, TODAY)}


def person(name, **events):
    created = Person.objects.create(given_names=name)
    for kind, values in events.items():
        Event.objects.create(person=created, kind=kind, **values)
    return created


def names(response):
    return [row.person.given_names for row in response.context["rows"]]


def test_baptism_and_burial_stand_in_for_missing_birth_and_death():
    brest = Place.objects.create(name="Brest")
    person("Jean", baptism={"date": "1800", "place": brest}, burial={"date": "1870"})

    row = rows()["Jean"]

    assert (row.birth.substitute, row.death.substitute) == ("bapt.", "inh.")
    assert not row.birth.is_incomplete
    assert row.death.is_incomplete  # pas de lieu


def test_an_empty_event_gives_way_to_its_substitute():
    person("Jean", death={}, burial={"date": "1870"})

    assert rows()["Jean"].death.substitute == "inh."


@pytest.mark.parametrize(
    ("born", "alive"), [("1927", True), ("1926", False), ("avant 1990", False), ("", False)]
)
def test_death_is_not_missing_for_someone_possibly_alive(born, alive):
    person("Jean", birth={"date": born})

    row = rows()["Jean"]

    assert row.death.alive is alive
    assert row.death.is_incomplete is not alive
    assert row.death.is_unproven is not alive


def test_proofs_tell_a_document_from_a_source_without_file(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    jean = person("Jean", birth={"date": "1850"}, death={"date": "1900"})
    source = Source.objects.create(title="Arbre importé")
    Citation.objects.create(source=source, event=jean.death)
    document = Document.objects.create(
        title="Acte de naissance", file=SimpleUploadedFile("a", b"%PDF-1.7\n")
    )
    document_services.add_evidence(document, event=jean.birth, page=2, confidence=3)

    row = rows()["Jean"]

    assert row.birth.proofs[0].document.page == 2
    assert row.death.proofs[0].document is None
    assert (row.birth.proof_rank, row.death.proof_rank, row.documents) == (2, 1, 1)
    assert not row.is_unproven


def test_page_shows_proofs_gaps_and_links(client, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    jean = person("Jean", birth={"date": "1850"})
    document = Document.objects.create(title="Acte", file=SimpleUploadedFile("a", b"%PDF-1.7\n"))
    document_services.add_evidence(document, event=jean.birth, page=2)

    html = client.get(reverse("core:people")).content.decode()

    assert f"{reverse('core:document', args=[document.pk])}?page=2#visionneuse" in html
    assert reverse("core:person", args=[jean.pk]) in html
    assert "lieu manquant" in html
    assert "manquant</span>" in html
    assert "aucune" in html


def test_sort_keeps_unknown_values_last_in_both_orders(client):
    person("Ancien", birth={"date": "1800"})
    person("Inconnu")
    person("Récent", birth={"date": "1900"})
    url = reverse("core:people")

    assert names(client.get(url, {"tri": "naissance"})) == ["Ancien", "Récent", "Inconnu"]
    assert names(client.get(url, {"tri": "naissance", "ordre": "desc"})) == [
        "Récent",
        "Ancien",
        "Inconnu",
    ]
    assert client.get(url, {"tri": "n'importe quoi"}).status_code == 200


def test_search_and_filters(client):
    brest = Place.objects.create(name="Brest")
    source = Source.objects.create(title="Registre")
    complete = person(
        "Complète",
        birth={"date": "1800", "place": brest},
        death={"date": "1870", "place": brest},
    )
    for event in complete.events.all():
        Citation.objects.create(source=source, event=event)
    person("Éloïse")
    url = reverse("core:people")

    assert names(client.get(url, {"incomplet": "1"})) == ["Éloïse"]
    assert names(client.get(url, {"sans_preuve": "1"})) == ["Éloïse"]
    assert names(client.get(url, {"q": "eloise"})) == ["Éloïse"]


def test_number_of_queries_does_not_depend_on_the_number_of_people(
    client, django_assert_num_queries, settings, tmp_path
):
    settings.MEDIA_ROOT = tmp_path
    source = Source.objects.create(title="Registre")
    document = Document.objects.create(title="Acte", file=SimpleUploadedFile("a", b"%PDF-1.7\n"))
    for index in range(5):
        created = person(f"P{index}", birth={"date": "1800"}, death={"date": "1870"})
        Citation.objects.create(source=source, event=created.birth)
        DocumentPerson.objects.create(document=document, person=created)

    # Personnes, événements (et lieux), citations, preuves et nombre de documents.
    with django_assert_num_queries(5):
        client.get(reverse("core:people"))


# Filtres par colonne


@pytest.fixture
def filtered(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    brittany = Place.objects.create(name="Finistère")
    brest = Place.objects.create(name="Brest", parent=brittany)
    precise = person("Précise", birth={"date": "12/03/1842", "place": brest})
    person("Vague", birth={"date": "v. 1850"}, death={"date": "1900"})
    person("Jeune", birth={"date": "1990"})
    precise.sex = "F"
    precise.save()
    document = Document.objects.create(title="Acte", file=SimpleUploadedFile("a", b"%PDF-1.7\n"))
    document_services.add_evidence(document, event=precise.birth, page=1, confidence=3)
    Citation.objects.create(
        source=Source.objects.create(title="Registre"),
        event=Person.objects.get(given_names="Vague").death,
    )


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"n_du": "1840", "n_au": "1843"}, ["Précise"]),
        ({"n_du": "1855"}, ["Jeune", "Vague"]),  # « v. 1850 » peut être 1855
        ({"n_le": "1842"}, ["Précise"]),
        ({"n_le": "12/03/1842"}, ["Précise"]),
        ({"n_le": "1850"}, []),  # une date approchée n'est pas exacte
        ({"n_lieu": "finistere"}, ["Précise"]),
        ({"n_etat": "sans_lieu"}, ["Jeune", "Vague"]),
        ({"n_etat": "imprecise"}, ["Jeune", "Vague"]),
        ({"n_etat": "complet"}, ["Précise"]),
        ({"d_etat": "en_vie"}, ["Jeune"]),
        ({"d_etat": "absent"}, ["Précise"]),
        ({"pn_type": "document"}, ["Précise"]),
        ({"pn_type": "aucune"}, ["Jeune", "Vague"]),
        ({"pd_type": "source"}, ["Vague"]),
        ({"pn_confiance": "3"}, ["Précise"]),
        ({"pn_type": "source", "pn_confiance": "3"}, []),
        ({"documents": "sans"}, ["Jeune", "Vague"]),
        ({"sexe": "F"}, ["Précise"]),
        ({"sexe": "autre", "documents": "avec"}, []),
        ({"n_etat": "inconnu"}, ["Jeune", "Précise", "Vague"]),
    ],
)
def test_column_filters(client, filtered, params, expected):
    response = client.get(reverse("core:people"), params)

    assert sorted(names(response)) == expected
    assert response.context["total"] == 3


def test_unreadable_date_is_reported_and_ignored(client, filtered):
    response = client.get(reverse("core:people"), {"n_du": "bientôt"})

    assert len(names(response)) == 3
    assert "Date non comprise" in response.content.decode()


def test_filters_stay_in_the_page_and_can_be_cleared(client, filtered):
    params = {"n_lieu": "brest", "tri": "naissance"}

    response = client.get(reverse("core:people"), params)

    html = response.content.decode()
    assert 'value="brest"' in html
    assert "(filtre actif)" in html
    assert f'href="{reverse("core:people")}?tri=naissance"' in html
