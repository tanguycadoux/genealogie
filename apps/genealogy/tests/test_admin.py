"""Tests de la saisie par l'administration : pages, recherche, dates, erreurs et requêtes."""

import pytest
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.html import escape

from apps.genealogy.models import (
    Citation,
    Event,
    EventParticipant,
    Filiation,
    Person,
    Place,
    Source,
    Union,
)

pytestmark = pytest.mark.django_db

MODELS = ["person", "union", "place", "event", "source", "citation"]


def url(model, view, *args):
    return reverse(f"admin:genealogy_{model}_{view}", args=args)


def inline(prefix, total=0, initial=0):
    """Données du formulaire de gestion d'un groupe de lignes en ligne."""
    return {
        f"{prefix}-TOTAL_FORMS": str(total),
        f"{prefix}-INITIAL_FORMS": str(initial),
        f"{prefix}-MIN_NUM_FORMS": "0",
        f"{prefix}-MAX_NUM_FORMS": "1000",
    }


def person_data(**fields):
    """Formulaire de personne, sans ligne en ligne sauf celles données en plus."""
    return {
        "surname": "",
        "given_names": "",
        "sex": Person.Sex.UNKNOWN,
        "notes": "",
        "gedcom_id": "",
        **inline("events"),
        **inline("filiations"),
        **inline("citations"),
        **fields,
    }


def event_data(**fields):
    return {
        "kind": Event.Kind.BIRTH,
        "description": "",
        "date": "",
        "place": "",
        "person": "",
        "union": "",
        "notes": "",
        **inline("participants"),
        **inline("citations"),
        **fields,
    }


def union_data(**fields):
    return {
        "partner1": "",
        "partner2": "",
        "kind": Union.Kind.UNKNOWN,
        "notes": "",
        "gedcom_id": "",
        **inline("filiations"),
        **inline("events"),
        **inline("citations"),
        **fields,
    }


def errors_of(response):
    """Toutes les erreurs affichées : formulaire principal et lignes en ligne."""
    messages = list(response.context["adminform"].form.non_field_errors())
    for field_errors in response.context["adminform"].form.errors.values():
        messages.extend(field_errors)
    for formset in response.context["inline_admin_formsets"]:
        messages.extend(formset.formset.non_form_errors())
        for form_errors in formset.formset.errors:
            for field_errors in form_errors.values():
                messages.extend(field_errors)
    return messages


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
def brest():
    france = Place.objects.create(name="France", kind=Place.Kind.COUNTRY)
    finistere = Place.objects.create(name="Finistère", kind=Place.Kind.DEPARTMENT, parent=france)
    return Place.objects.create(name="Brest", kind=Place.Kind.MUNICIPALITY, parent=finistere)


@pytest.fixture
def registry():
    return Source.objects.create(title="État civil de Brest", call_number="3 E 12/4")


@pytest.fixture
def tree(jean, marie, union, brest, registry):
    """Un petit arbre où chaque modèle a au moins un objet."""
    pierre = Person.objects.create(given_names="Pierre", surname="Dupont")
    Filiation.objects.create(child=pierre, union=union)
    birth = Event.objects.create(kind=Event.Kind.BIRTH, person=pierre, date="v. 1850", place=brest)
    Event.objects.create(kind=Event.Kind.MARRIAGE, union=union, date="12/03/1848")
    EventParticipant.objects.create(event=birth, person=jean, role=EventParticipant.Role.INFORMANT)
    citation = Citation.objects.create(source=registry, event=birth, page="acte 12")
    return {
        "person": pierre,
        "union": union,
        "place": brest,
        "event": birth,
        "source": registry,
        "citation": citation,
    }


# Pages


@pytest.mark.parametrize("model", MODELS)
def test_changelist_page(admin_client, tree, model):
    assert admin_client.get(url(model, "changelist")).status_code == 200


@pytest.mark.parametrize("model", MODELS)
def test_add_page(admin_client, model):
    assert admin_client.get(url(model, "add")).status_code == 200


@pytest.mark.parametrize("model", MODELS)
def test_change_page(admin_client, tree, model):
    assert admin_client.get(url(model, "change", tree[model].pk)).status_code == 200


def test_site_title(admin_client):
    response = admin_client.get(reverse("admin:index"))

    assert "Généalogie — administration" in response.content.decode()


def test_person_list_shows_readable_dates(admin_client, tree, jean):
    Event.objects.create(kind=Event.Kind.BAPTISM, person=jean, date="1820")
    Event.objects.create(kind=Event.Kind.DEATH, person=jean, date="entre 1880 et 1885")

    content = admin_client.get(url("person", "changelist")).content.decode()

    assert "vers 1850" in content  # naissance de Pierre
    assert "bapt. 1820" in content  # pas de naissance : le baptême
    assert "entre 1880 et 1885" in content


def test_person_page_links_to_unions(admin_client, tree, jean):
    content = admin_client.get(url("person", "change", jean.pk)).content.decode()

    assert url("union", "change", tree["union"].pk) in content
    assert f"{url('union', 'add')}?partner1={jean.pk}" in content


# Recherche et autocomplétion


def search(admin_client, model, query):
    response = admin_client.get(url(model, "changelist"), {"q": query})
    assert response.status_code == 200
    return list(response.context["cl"].result_list)


def test_search_person(admin_client, tree, jean, marie):
    assert search(admin_client, "person", "jean dupont") == [jean]
    assert search(admin_client, "person", "martin") == [marie]


def test_search_person_by_gedcom_id(admin_client, jean):
    jean.gedcom_id = "@I12@"
    jean.save()

    assert search(admin_client, "person", "@I12@") == [jean]


def test_search_union_by_partner(admin_client, tree):
    assert search(admin_client, "union", "Martin") == [tree["union"]]
    assert search(admin_client, "union", "Durand") == []


def test_search_place_with_parent(admin_client, tree):
    assert search(admin_client, "place", "Brest Finistère") == [tree["place"]]


def test_search_event_by_subject(admin_client, tree):
    assert search(admin_client, "event", "Pierre") == [tree["event"]]


def test_search_source(admin_client, tree):
    assert search(admin_client, "source", "3 E 12") == [tree["source"]]


def test_search_citation(admin_client, tree):
    assert search(admin_client, "citation", "acte 12") == [tree["citation"]]


@pytest.mark.parametrize(
    ("model_name", "field_name", "term"),
    [
        ("event", "person", "Dupont"),
        ("event", "union", "Martin"),
        ("event", "place", "Brest"),
        ("citation", "event", "Pierre"),
        ("citation", "source", "Brest"),
        ("place", "parent", "Finis"),
    ],
)
def test_autocomplete(admin_client, tree, model_name, field_name, term):
    response = admin_client.get(
        reverse("admin:autocomplete"),
        {
            "app_label": "genealogy",
            "model_name": model_name,
            "field_name": field_name,
            "term": term,
        },
    )

    assert response.status_code == 200
    assert response.json()["results"]


# Dates


def test_french_date_is_saved(admin_client, jean):
    response = admin_client.post(url("event", "add"), event_data(person=jean.pk, date="v. 1850"))

    assert response.status_code == 302
    event = Event.objects.get()
    assert event.date.to_gedcom() == "ABT 1850"
    assert (event.date_min, event.date_max) == (event.date.min_date, event.date.max_date)


def test_date_is_shown_in_french(admin_client, tree):
    content = admin_client.get(url("event", "change", tree["event"].pk)).content.decode()

    assert 'value="vers 1850"' in content
    assert "ABT 1850" not in content


def test_date_help_text_gives_examples(admin_client):
    content = admin_client.get(url("event", "add")).content.decode()

    assert "avant 1900" in content
    assert "12/03/1901" in content


def test_invalid_date_is_a_form_error(admin_client, jean):
    response = admin_client.post(url("event", "add"), event_data(person=jean.pk, date="31/02/1901"))

    assert response.status_code == 200
    assert response.context["adminform"].form.errors["date"]
    assert not Event.objects.exists()


def test_person_added_with_inline_birth(admin_client):
    """Sur la page d'ajout, la personne n'existe pas encore : sa naissance est acceptée."""
    data = person_data(
        surname="Le Gall",
        **inline("events", total=1),
        **{"events-0-kind": Event.Kind.BIRTH, "events-0-date": "12/03/1901"},
    )

    response = admin_client.post(url("person", "add"), data)

    assert response.status_code == 302, errors_of(response)
    person = Person.objects.get(surname="Le Gall")
    assert person.birth.date.to_gedcom() == "12 MAR 1901"


def test_invalid_inline_date_is_a_form_error(admin_client):
    data = person_data(
        surname="Le Gall",
        **inline("events", total=1),
        **{"events-0-kind": Event.Kind.BIRTH, "events-0-date": "vers l'an mil"},
    )

    response = admin_client.post(url("person", "add"), data)

    assert response.status_code == 200
    assert any("Date illisible" in message for message in errors_of(response))
    assert not Person.objects.exists()


def test_person_event_inline_only_offers_person_kinds(admin_client, jean):
    response = admin_client.get(url("person", "change", jean.pk))
    formset = response.context["inline_admin_formsets"][0].formset
    kinds = {value for value, _ in formset.empty_form.fields["kind"].choices}

    assert Event.Kind.BIRTH in kinds
    assert Event.Kind.MARRIAGE not in kinds


def test_marriage_refused_in_person_events(admin_client):
    """Un mariage saisi sous une personne serait refusé par la base : c'est une erreur
    de formulaire, pas une erreur 500."""
    data = person_data(
        surname="Le Gall",
        **inline("events", total=1),
        **{"events-0-kind": Event.Kind.MARRIAGE, "events-0-date": "1901"},
    )

    response = admin_client.post(url("person", "add"), data)

    assert response.status_code == 200
    assert errors_of(response)
    assert not Person.objects.exists()


# Erreurs des clean() et des contraintes


def test_union_partners_must_differ(admin_client, jean):
    response = admin_client.post(
        url("union", "add"), union_data(partner1=jean.pk, partner2=jean.pk)
    )

    assert response.status_code == 200
    assert "Une personne ne peut pas être sa propre partenaire." in errors_of(response)


def test_event_subject_is_person_or_union(admin_client, jean, union):
    data = event_data(kind=Event.Kind.RESIDENCE, person=jean.pk, union=union.pk)

    response = admin_client.post(url("event", "add"), data)

    assert response.status_code == 200
    assert any("soit une personne, soit une union" in m for m in errors_of(response))


def test_marriage_needs_a_union(admin_client, jean):
    response = admin_client.post(
        url("event", "add"), event_data(kind=Event.Kind.MARRIAGE, person=jean.pk)
    )

    assert response.status_code == 200
    assert "Ce type d'événement concerne une union." in errors_of(response)


def test_child_cannot_be_partner_from_person_page(admin_client, jean, union):
    """L'erreur de Filiation.clean, rattachée au champ caché « enfant », reste visible."""
    data = person_data(
        surname=jean.surname,
        given_names=jean.given_names,
        sex=jean.sex,
        **inline("filiations", total=1),
        **{"filiations-0-union": union.pk, "filiations-0-kind": Filiation.Kind.BIOLOGICAL},
    )

    response = admin_client.post(url("person", "change", jean.pk), data)

    assert response.status_code == 200
    message = "Un enfant ne peut pas être partenaire de l'union dont il est issu."
    assert message in errors_of(response)
    assert escape(message) in response.content.decode()
    assert not Filiation.objects.exists()


def test_child_cannot_be_partner_from_union_page(admin_client, jean, union):
    data = union_data(
        partner1=jean.pk,
        partner2=union.partner2_id,
        **inline("filiations", total=1),
        **{"filiations-0-child": jean.pk, "filiations-0-kind": Filiation.Kind.BIOLOGICAL},
    )

    response = admin_client.post(url("union", "change", union.pk), data)

    assert response.status_code == 200
    assert "Un enfant ne peut pas être partenaire de l'union dont il est issu." in errors_of(
        response
    )


def test_new_partner_checked_against_new_child(admin_client, jean, marie):
    """Le clean() d'une filiation voit les partenaires tels que saisis, pas ceux en base."""
    union = Union.objects.create(partner1=marie)
    data = union_data(
        partner1=marie.pk,
        partner2=jean.pk,
        **inline("filiations", total=1),
        **{"filiations-0-child": jean.pk, "filiations-0-kind": Filiation.Kind.BIOLOGICAL},
    )

    response = admin_client.post(url("union", "change", union.pk), data)

    assert response.status_code == 200
    assert not Filiation.objects.exists()


def test_subject_cannot_be_participant(admin_client, tree):
    event = tree["event"]
    data = event_data(
        kind=event.kind,
        date="vers 1850",
        person=event.person_id,
        **inline("participants", total=2, initial=1),
        **{
            "participants-0-id": event.participants.get().pk,
            "participants-0-event": event.pk,
            "participants-0-person": tree["union"].partner1_id,
            "participants-0-role": EventParticipant.Role.INFORMANT,
            "participants-1-person": event.person_id,
            "participants-1-role": EventParticipant.Role.WITNESS,
        },
        **inline("citations", total=1, initial=1),
        **{
            "citations-0-id": tree["citation"].pk,
            "citations-0-event": event.pk,
            "citations-0-source": tree["source"].pk,
            "citations-0-page": "acte 12",
        },
    )

    response = admin_client.post(url("event", "change", event.pk), data)

    assert response.status_code == 200
    assert "Le sujet de l'événement ne peut pas en être participant." in errors_of(response)


# Suppressions refusées (PROTECT)


def test_delete_cited_source_is_refused(admin_client, tree):
    source = tree["source"]

    page = admin_client.get(url("source", "delete", source.pk))
    response = admin_client.post(url("source", "delete", source.pk), {"post": "yes"})

    assert page.status_code == 200
    assert "objets liés et protégés" in page.content.decode()
    assert response.status_code == 200
    assert "objets liés et protégés" in response.content.decode()
    assert Source.objects.filter(pk=source.pk).exists()


def test_bulk_delete_cited_source_is_refused(admin_client, tree):
    source = tree["source"]
    data = {"action": "delete_selected", ACTION_CHECKBOX_NAME: [source.pk], "post": "yes"}

    response = admin_client.post(url("source", "changelist"), data)

    assert response.status_code == 200
    assert "objets liés et protégés" in response.content.decode()
    assert Source.objects.filter(pk=source.pk).exists()


def test_delete_place_containing_places_is_refused(admin_client, tree):
    finistere = tree["place"].parent

    response = admin_client.post(url("place", "delete", finistere.pk), {"post": "yes"})

    assert response.status_code == 200
    assert "objets liés et protégés" in response.content.decode()
    assert Place.objects.filter(pk=finistere.pk).exists()


def test_delete_uncited_source(admin_client, registry):
    response = admin_client.post(url("source", "delete", registry.pk), {"post": "yes"})

    assert response.status_code == 302
    assert not Source.objects.exists()


# Nombre de requêtes des listes


def add_families(count):
    """Ajoute ``count`` familles complètes : chaque ligne des listes a ses objets liés."""
    france = Place.objects.get_or_create(name="France", parent=None)[0]
    start = Union.objects.count()
    for i in range(start, start + count):
        department = Place.objects.create(name=f"Département {i}", parent=france)
        town = Place.objects.create(name=f"Commune {i}", parent=department)
        father = Person.objects.create(surname=f"Nom{i}", given_names="Père")
        mother = Person.objects.create(surname=f"Nom{i}", given_names="Mère")
        child = Person.objects.create(surname=f"Nom{i}", given_names="Enfant")
        union = Union.objects.create(partner1=father, partner2=mother)
        Filiation.objects.create(child=child, union=union)
        source = Source.objects.create(title=f"Registre {i}")
        for person in (father, mother, child):
            birth = Event.objects.create(
                kind=Event.Kind.BIRTH, person=person, date="v. 1850", place=town
            )
            Event.objects.create(kind=Event.Kind.DEATH, person=person, date="1900", place=town)
            Citation.objects.create(source=source, event=birth)
            Citation.objects.create(source=source, person=person)
        marriage = Event.objects.create(kind=Event.Kind.MARRIAGE, union=union, place=town)
        Citation.objects.create(source=source, event=marriage)
        Citation.objects.create(source=source, union=union)


def count_queries(client, address):
    with CaptureQueriesContext(connection) as context:
        assert client.get(address).status_code == 200
    return len(context)


@pytest.mark.parametrize("model", MODELS)
def test_changelist_queries_do_not_grow(admin_client, model):
    add_families(2)
    few = count_queries(admin_client, url(model, "changelist"))
    add_families(8)
    many = count_queries(admin_client, url(model, "changelist"))

    assert many == few


@pytest.mark.parametrize(
    ("model_name", "field_name"),
    [
        ("event", "person"),
        ("event", "union"),
        ("event", "place"),
        ("citation", "event"),
        ("citation", "source"),
    ],
)
def test_autocomplete_queries_do_not_grow(admin_client, model_name, field_name):
    query = f"?app_label=genealogy&model_name={model_name}&field_name={field_name}"
    address = reverse("admin:autocomplete") + query
    add_families(2)
    few = count_queries(admin_client, address)
    add_families(8)
    many = count_queries(admin_client, address)

    assert many == few
