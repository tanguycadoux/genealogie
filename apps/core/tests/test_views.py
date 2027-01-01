"""Tests des pages : ce qu'elles ajoutent aux services (recherche, fiche, erreurs)."""

import re

import pytest
from django.urls import reverse

from apps.core.views import SEARCH_LIMIT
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


def search(client, query):
    return client.get(reverse("core:home"), {"q": query})


# Accueil et recherche


def test_home_page_shows_the_search_form_without_results(client, django_assert_num_queries):
    with django_assert_num_queries(0):
        response = client.get(reverse("core:home"))

    html = response.content.decode()
    assert response.status_code == 200
    assert 'name="q"' in html
    assert "Résultats" not in html


def test_search_ignores_accents_and_case(client):
    eloise = Person.objects.create(given_names="Éloïse", surname="Le Goël")
    Event.objects.create(
        person=eloise, kind=Event.Kind.BIRTH, date="1850", place=Place.objects.create(name="Brest")
    )
    Person.objects.create(given_names="Louise", surname="Martin")

    response = search(client, "eloise le goel")

    html = response.content.decode()
    assert reverse("core:person", args=[eloise.pk]) in html
    assert "Éloïse LE GOËL" in html
    assert "(1850 –)" in html
    assert "Brest" in html
    assert "Louise" not in html
    assert "1 personne trouvée." in html


def test_search_without_result(client):
    Person.objects.create(given_names="Jean")

    html = search(client, "dupont").content.decode()

    assert "Aucune personne ne correspond à « dupont »." in html


def test_search_keeps_the_query_in_the_form(client):
    html = search(client, "  jean <b> ").content.decode()

    assert 'value="jean &lt;b&gt;"' in html


def test_search_is_limited_and_says_so(client, django_assert_num_queries):
    Person.objects.bulk_create(Person(given_names="Jean") for _ in range(SEARCH_LIMIT + 1))

    with django_assert_num_queries(2):
        html = search(client, "jean").content.decode()

    assert len(re.findall(r'href="/personnes/\d+/"', html)) == SEARCH_LIMIT
    assert f"Les {SEARCH_LIMIT} premières personnes trouvées" in html


# Fiche personne


@pytest.fixture
def family():
    """Une famille fictive : Paul, ses parents, sa sœur, son épouse, son fils, une source."""
    jean = Person.objects.create(given_names="Jean", surname="Kerivel", sex="M")
    marie = Person.objects.create(given_names="Marie", surname="Le Goff", sex="F")
    paul = Person.objects.create(given_names="Paul", surname="Kerivel", sex="M", notes="Marin.")
    anne = Person.objects.create(given_names="Anne", surname="Kerivel", sex="F")
    rose = Person.objects.create(given_names="Rose", surname="Tanguy", sex="F")
    louis = Person.objects.create(given_names="Louis", surname="Kerivel", sex="M")
    parents = Union.objects.create(partner1=jean, partner2=marie)
    Filiation.objects.create(child=paul, union=parents)
    Filiation.objects.create(child=anne, union=parents)
    couple = Union.objects.create(partner1=paul, partner2=rose, kind=Union.Kind.MARRIAGE)
    Filiation.objects.create(child=louis, union=couple, kind=Filiation.Kind.ADOPTED)
    brest = Place.objects.create(name="Brest", parent=Place.objects.create(name="Finistère"))
    birth = Event.objects.create(person=paul, kind=Event.Kind.BIRTH, date="1/3/1850", place=brest)
    EventParticipant.objects.create(event=birth, person=jean, role="informant")
    Event.objects.create(person=paul, kind=Event.Kind.DEATH, date="v. 1920")
    marriage = Event.objects.create(union=couple, kind=Event.Kind.MARRIAGE, date="12/05/1875")
    source = Source.objects.create(
        title="État civil de Brest", call_number="3 E 12", url="https://example.org/acte"
    )
    Citation.objects.create(source=source, event=birth, page="acte 12", confidence=3)
    Citation.objects.create(source=source, event=marriage)
    return {"paul": paul, "jean": jean, "marie": marie, "anne": anne, "rose": rose, "louis": louis}


def test_person_page_shows_the_whole_record(client, family):
    paul = family["paul"]

    response = client.get(reverse("core:person", args=[paul.pk]))

    html = response.content.decode()
    assert response.status_code == 200
    assert "<title>Paul KERIVEL · Généalogie</title>" in html
    assert "1850 – v. 1920" in html
    assert "Masculin" in html
    assert "Marin." in html
    # Événements en ordre chronologique, dates en français, lieu complet.
    assert html.index("1er mars 1850") < html.index("vers 1920")
    assert "Brest, Finistère" in html
    assert "Déclarant" in html
    # Union, son mariage, l'enfant et sa filiation.
    assert "Mariage avec" in html
    assert "12 mai 1875" in html
    assert "filiation adoptive" in html
    assert "Sœur :" in html
    # Sources, avec le lien externe en nouvel onglet.
    assert "acte 12" in html
    assert "Preuve directe" in html
    assert "cote 3 E 12" in html
    assert 'href="https://example.org/acte" target="_blank"' in html
    # Chaque personne citée est un lien vers sa fiche.
    for name in ("jean", "marie", "anne", "rose", "louis"):
        assert f'href="{reverse("core:person", args=[family[name].pk])}"' in html


def test_person_page_without_relatives(client):
    alone = Person.objects.create(given_names="Seul")

    html = client.get(reverse("core:person", args=[alone.pk])).content.decode()

    assert "Aucun parent connu." in html
    assert "Aucune union connue." in html
    assert "Aucun événement connu." in html
    assert "Aucune source citée." in html
    assert "Frères et sœurs" not in html
    # Le lien vers le graphe en réseau centré sur la personne.
    assert "Affichages" in html
    assert f'href="/reseau/{alone.pk}/"' in html
    assert f'href="/arbre/{alone.pk}/"' in html
    assert f'href="/frise/{alone.pk}/"' in html
    assert f'href="/carte/{alone.pk}/"' in html


def test_unknown_person_is_a_404(client):
    response = client.get(reverse("core:person", args=[999]))

    assert response.status_code == 404
    assert "Page introuvable" in response.content.decode()


@pytest.mark.parametrize("width", [1, 3])
def test_person_page_query_count_is_fixed(client, family, django_assert_num_queries, width):
    paul = family["paul"]
    couple = Union.objects.get(partner1=paul)
    for i in range(width):
        child = Person.objects.create(given_names=f"Enfant {i}")
        Filiation.objects.create(child=child, union=couple)
        Event.objects.create(person=child, kind=Event.Kind.BIRTH, date=f"{1876 + i}")
        event = Event.objects.create(person=paul, kind=Event.Kind.RESIDENCE, date=f"{1880 + i}")
        Citation.objects.create(source=Source.objects.first(), event=event)
        sibling = Person.objects.create(given_names=f"Frère {i}")
        Filiation.objects.create(child=sibling, union=Union.objects.get(partner1=family["jean"]))

    # La personne, puis les neuf requêtes de services.person_profile.
    with django_assert_num_queries(1 + 9 + 2):
        response = client.get(reverse("core:person", args=[paul.pk]))

    assert response.status_code == 200


# Graphe en réseau : la page ne fournit que le cadre et le point de montage du module JS.


def mount_attributes(html: str, mount: str = "data-reseau") -> dict[str, str]:
    """Attributs data-* du point de montage ([data-reseau], [data-arbre]…)."""
    start = html.index(mount)
    tag = html[start : html.index(">", start)]
    return dict(re.findall(r'data-([a-z-]+)="([^"]*)"', tag))


def test_network_page_centered_on_a_person(client, django_assert_num_queries):
    paul = Person.objects.create(given_names="Paul", surname="Kerivel")
    Event.objects.create(person=paul, kind=Event.Kind.BIRTH, date="1850")

    # La personne, puis ses événements principaux (avec leur lieu).
    with django_assert_num_queries(2):
        response = client.get(reverse("core:network_person", args=[paul.pk]))

    html = response.content.decode()
    assert response.status_code == 200
    assert "<title>Réseau · Paul KERIVEL · Généalogie</title>" in html
    assert 'data-role="dates">1850 –</p>' in html
    assert f'href="/personnes/{paul.pk}/"' in html
    assert '<script type="module" src="/static/js/reseau/main.js"></script>' in html
    assert "<noscript>" in html
    # Le panneau de la personne sélectionnée, rempli par le module : caché au départ, et
    # son lien vers une fiche ne mène nulle part de mort (l'accueil, en attendant).
    assert re.search(r'<aside id="reseau-panneau"[^>]*data-role="panel" hidden', html)
    assert 'data-role="scope"' in html
    assert 'data-role="reset"' in html
    attributes = mount_attributes(html)
    assert attributes == {
        "api": "/api/v1/reseau",
        "search": "/api/v1/personnes",
        "person": str(paul.pk),
        "degrees": "",
        "all-degrees": "200",
        "person-url": "/personnes/{id}/",
        "page-url": "/reseau/{id}/",
        "whole-url": "/reseau/",
        "positions": "/api/v1/reseau/positions",
        "positions-limit": "5000",
        "kinship": "/api/v1/parente/{id}/{other}",
        "person-api": "/api/v1/personnes/{id}",
        "csrf": attributes["csrf"],
    }
    # Jeton CSRF des écritures (positions) : dans la page, et le cookie est posé.
    assert len(attributes["csrf"]) == 64
    assert "csrftoken" in response.cookies


def test_whole_network_page(client, django_assert_num_queries):
    with django_assert_num_queries(0):
        response = client.get(reverse("core:network"))

    html = response.content.decode()
    assert response.status_code == 200
    assert "<title>Réseau entier · Généalogie</title>" in html
    assert mount_attributes(html)["person"] == ""
    # Lien de navigation de l'en-tête vers le réseau entier : c'est la page courante.
    assert html.count('aria-current="page"') == 1
    assert re.search(r'<a href="/reseau/"[^>]*aria-current="page"', html)


@pytest.mark.parametrize(
    ("degres", "expected"),
    [("1", "1"), ("200", "200"), ("0", ""), ("201", ""), ("abc", ""), ("", "")],
)
def test_network_page_passes_valid_degrees_to_the_module(client, degres, expected):
    paul = Person.objects.create(given_names="Paul")

    response = client.get(reverse("core:network_person", args=[paul.pk]), {"degres": degres})

    assert response.status_code == 200
    assert mount_attributes(response.content.decode())["degrees"] == expected


def test_network_page_of_an_unknown_person_is_a_404(client):
    response = client.get(reverse("core:network_person", args=[999]))

    assert response.status_code == 404
    assert "Page introuvable" in response.content.decode()


# Arbre classique : comme le réseau, la page ne fournit que le cadre et le point de montage.


def tree_attributes(html: str) -> dict[str, str]:
    return mount_attributes(html, "data-arbre")


def test_tree_page_centered_on_a_person(client, django_assert_num_queries):
    paul = Person.objects.create(given_names="Paul", surname="Kerivel")
    Event.objects.create(person=paul, kind=Event.Kind.BIRTH, date="1850")

    # La personne, puis ses événements principaux (avec leur lieu).
    with django_assert_num_queries(2):
        response = client.get(reverse("core:tree_person", args=[paul.pk]))

    html = response.content.decode()
    assert response.status_code == 200
    assert "<title>Arbre · Paul KERIVEL · Généalogie</title>" in html
    assert 'data-role="dates">1850 –</p>' in html
    assert f'href="/personnes/{paul.pk}/"' in html
    assert '<script type="module" src="/static/js/arbre/main.js"></script>' in html
    assert "<noscript>" in html
    # Le panneau, rempli par le module : caché au départ, liens jamais morts.
    assert re.search(r'<aside id="arbre-panneau"[^>]*data-role="panel" hidden', html)
    assert re.search(r'data-role="panel-network"><a href="/reseau/"', html)
    assert tree_attributes(html) == {
        "api": "/api/v1/arbre/{id}",
        "search": "/api/v1/personnes",
        "person": str(paul.pk),
        "ancestors": "",
        "descendants": "",
        "siblings": "oui",
        "view": "arbre",
        "generations": "",
        "radius": "generation",
        "all-generations": "100",
        "person-url": "/personnes/{id}/",
        "page-url": "/arbre/{id}/",
        "empty-url": "/arbre/",
        "network-url": "/reseau/{id}/",
        "timeline-url": "/frise/{id}/",
        "map-url": "/carte/{id}/",
        "kinship": "/api/v1/parente/{id}/{other}",
        "person-api": "/api/v1/personnes/{id}",
    }
    # Toutes les pages de l'arbre mettent en avant le lien « Arbre » de l'en-tête, mais
    # seule /arbre/ est la page courante.
    assert 'aria-current="page"' not in html


def test_tree_page_without_a_person(client, django_assert_num_queries):
    with django_assert_num_queries(0):
        response = client.get(reverse("core:tree"))

    html = response.content.decode()
    assert response.status_code == 200
    assert "<title>Arbre · Généalogie</title>" in html
    assert tree_attributes(html)["person"] == ""
    # Sans personne, le repli sans JavaScript ne propose aucune fiche.
    assert "Ouvrir la fiche</a>" not in html.partition("<noscript>")[2].partition("</noscript>")[0]
    assert html.count('aria-current="page"') == 1
    assert re.search(r'<a href="/arbre/"[^>]*aria-current="page"', html)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        (
            {"ascendants": "0", "descendants": "10", "fratrie": "non"},
            {"ancestors": "0", "descendants": "10", "siblings": "non"},
        ),
        # Valeurs invalides : ignorées (tout est montré, fratrie comprise).
        (
            {"ascendants": "101", "descendants": "-1", "fratrie": "peut-être"},
            {"ancestors": "", "descendants": "", "siblings": "oui"},
        ),
        ({"ascendants": "abc", "descendants": "2.5"}, {"ancestors": "", "descendants": ""}),
        # Éventail des ancêtres.
        ({"vue": "eventail", "generations": "6"}, {"view": "eventail", "generations": "6"}),
        ({"vue": "autre", "generations": "0"}, {"view": "arbre", "generations": ""}),
        ({"rayon": "naissance"}, {"radius": "naissance"}),
        ({"rayon": "autre"}, {"radius": "generation"}),
    ],
)
def test_tree_page_passes_valid_settings_to_the_module(client, query, expected):
    paul = Person.objects.create(given_names="Paul")

    response = client.get(reverse("core:tree_person", args=[paul.pk]), query)

    assert response.status_code == 200
    attributes = tree_attributes(response.content.decode())
    assert {key: attributes[key] for key in expected} == expected


def tree_menu(html: str) -> dict[str, tuple[str, bool]]:
    """Vue → (adresse, mise en avant) des liens du menu « Arbre » de l'en-tête."""
    links = re.findall(r'<a href="([^"]*)" data-tree-view="(\w+)"([^>]*)>', html)
    return {
        view: (href, "data-active" in re.sub(r'class="[^"]*"', "", rest))
        for href, view, rest in links
    }


@pytest.mark.parametrize(("query", "active"), [({}, "arbre"), ({"vue": "eventail"}, "eventail")])
def test_tree_menu_keeps_the_person_and_marks_the_view(client, query, active):
    paul = Person.objects.create(given_names="Paul")

    html = client.get(reverse("core:tree_person", args=[paul.pk]), query).content.decode()

    assert tree_menu(html) == {
        "arbre": (f"/arbre/{paul.pk}/", active == "arbre"),
        "eventail": (f"/arbre/{paul.pk}/?vue=eventail", active == "eventail"),
    }


def test_tree_menu_elsewhere_leads_to_the_person_search(client):
    html = client.get(reverse("core:home")).content.decode()

    assert tree_menu(html) == {
        "arbre": ("/arbre/", False),
        "eventail": ("/arbre/?vue=eventail", False),
    }


def test_tree_page_of_an_unknown_person_is_a_404(client):
    response = client.get(reverse("core:tree_person", args=[999]))

    assert response.status_code == 404
    assert "Page introuvable" in response.content.decode()


# Frise : le cadre et le point de montage (le dessin se vérifie à l'écran).


def test_timeline_page_centered_on_a_person(client, django_assert_num_queries):
    paul = Person.objects.create(given_names="Paul", surname="Kerivel")
    Event.objects.create(person=paul, kind=Event.Kind.BIRTH, date="1850")

    with django_assert_num_queries(2):
        response = client.get(reverse("core:timeline_person", args=[paul.pk]))

    html = response.content.decode()
    assert response.status_code == 200
    assert "<title>Frise · Paul KERIVEL · Généalogie</title>" in html
    assert '<script type="module" src="/static/js/frise/main.js"></script>' in html
    assert "<noscript>" in html
    assert re.search(r'<aside id="frise-panneau"[^>]*data-role="panel" hidden', html)
    assert mount_attributes(html, "data-frise") == {
        "api": "/api/v1/frise/{id}",
        "search": "/api/v1/personnes",
        "person": str(paul.pk),
        "ancestors": "",
        "descendants": "",
        "all-generations": "100",
        "partners": "oui",
        "person-url": "/personnes/{id}/",
        "page-url": "/frise/{id}/",
        "empty-url": "/frise/",
        "tree-url": "/arbre/{id}/",
        "network-url": "/reseau/{id}/",
        "map-url": "/carte/{id}/",
        "kinship": "/api/v1/parente/{id}/{other}",
        "person-api": "/api/v1/personnes/{id}",
    }


@pytest.mark.parametrize(
    ("page", "mount", "attribute", "api", "parameter"),
    [
        ("core:tree_person", "data-arbre", "all-generations", "api-v1:tree", "ascendants"),
        ("core:tree_person", "data-arbre", "all-generations", "api-v1:tree", "descendants"),
        (
            "core:timeline_person",
            "data-frise",
            "all-generations",
            "api-v1:timeline",
            "ascendants",
        ),
        ("core:map_person", "data-carte", "path-event-limit", "api-v1:event_map", "limite"),
        (
            "core:map_person",
            "data-carte",
            "all-generations",
            "api-v1:event_map",
            "generations",
        ),
        ("core:network_person", "data-reseau", "all-degrees", "api-v1:network", "degres"),
    ],
)
def test_limits_given_to_the_module_are_accepted_by_the_api(
    client, page, mount, attribute, api, parameter
):
    """Le module JavaScript demande ces valeurs telles quelles : l'API les accepte (#134)."""
    person = Person.objects.create(surname="KERIVEL")
    html = client.get(reverse(page, args=[person.pk])).content.decode()
    value = mount_attributes(html, mount)[attribute]
    params = {parameter: value}
    if api in ("api-v1:event_map", "api-v1:network"):
        url = reverse(api)
        if parameter != "limite":
            params["personne"] = person.pk
    else:
        url = reverse(api, args=[person.pk])

    assert client.get(url, params).status_code == 200


def test_timeline_page_without_a_person(client, django_assert_num_queries):
    with django_assert_num_queries(0):
        response = client.get(reverse("core:timeline"))

    html = response.content.decode()
    assert mount_attributes(html, "data-frise")["person"] == ""
    assert re.search(r'<a href="/frise/"[^>]*aria-current="page"', html)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        (
            {"ascendants": "10", "descendants": "0", "conjoints": "non"},
            {"ancestors": "10", "descendants": "0", "partners": "non"},
        ),
        (
            {"ascendants": "101", "descendants": "-1", "conjoints": "?"},
            {"ancestors": "", "descendants": "", "partners": "oui"},
        ),
    ],
)
def test_timeline_page_passes_valid_settings_to_the_module(client, query, expected):
    paul = Person.objects.create(given_names="Paul")

    response = client.get(reverse("core:timeline_person", args=[paul.pk]), query)

    attributes = mount_attributes(response.content.decode(), "data-frise")
    assert {key: attributes[key] for key in expected} == expected


def test_timeline_page_of_an_unknown_person_is_a_404(client):
    assert client.get(reverse("core:timeline_person", args=[999])).status_code == 404


# Carte : le cadre et le point de montage (le dessin se vérifie à l'écran).


def test_map_page_centered_on_a_person(client, django_assert_num_queries):
    paul = Person.objects.create(given_names="Paul", surname="Kerivel")

    with django_assert_num_queries(2):
        response = client.get(reverse("core:map_person", args=[paul.pk]))

    html = response.content.decode()
    assert response.status_code == 200
    assert "<title>Carte · Paul KERIVEL · Généalogie</title>" in html
    assert '<script type="module" src="/static/js/carte/main.js"></script>' in html
    assert "<noscript>" in html
    assert mount_attributes(html, "data-carte") == {
        "api": "/api/v1/carte",
        "search": "/api/v1/personnes",
        "person": str(paul.pk),
        "person-name": "Paul KERIVEL",
        "branch": "",
        "generations": "",
        "all-generations": "100",
        "tiles": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "person-url": "/personnes/{id}/",
        "page-url": "/carte/{id}/",
        "whole-url": "/carte/",
        "path-event-limit": "10000",
        "kinship": "/api/v1/parente/{id}/{other}",
        "person-api": "/api/v1/personnes/{id}",
    }


def test_whole_map_page(client, django_assert_num_queries):
    with django_assert_num_queries(0):
        response = client.get(reverse("core:map"))

    html = response.content.decode()
    assert mount_attributes(html, "data-carte")["person"] == ""
    assert re.search(r'<a href="/carte/"[^>]*aria-current="page"', html)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        (
            {"branche": "descendants", "generations": "0"},
            {"branch": "descendants", "generations": "0"},
        ),
        ({"branche": "cousins", "generations": "101"}, {"branch": "", "generations": ""}),
    ],
)
def test_map_page_passes_valid_settings_to_the_module(client, query, expected):
    paul = Person.objects.create(given_names="Paul")

    response = client.get(reverse("core:map_person", args=[paul.pk]), query)

    attributes = mount_attributes(response.content.decode(), "data-carte")
    assert {key: attributes[key] for key in expected} == expected


def test_map_page_of_an_unknown_person_is_a_404(client):
    assert client.get(reverse("core:map_person", args=[999])).status_code == 404


# Migrations (#19) : même point de montage que la carte des lieux, et le menu « Cartes ».


def test_migrations_page_centered_on_a_person(client, django_assert_num_queries):
    paul = Person.objects.create(given_names="Paul", surname="Kerivel")

    with django_assert_num_queries(2):
        response = client.get(reverse("core:migrations_person", args=[paul.pk]))

    html = response.content.decode()
    assert response.status_code == 200
    assert "<title>Migrations · Paul KERIVEL · Généalogie</title>" in html
    assert '<script type="module" src="/static/js/carte/migrations.js"></script>' in html
    attributes = mount_attributes(html, "data-carte")
    assert attributes["person"] == str(paul.pk)
    assert attributes["page-url"] == "/carte/migrations/{id}/"
    assert attributes["whole-url"] == "/carte/migrations/"


def test_whole_migrations_page_is_in_the_maps_menu(client, django_assert_num_queries):
    with django_assert_num_queries(0):
        response = client.get(reverse("core:migrations"))

    html = response.content.decode()
    assert re.search(r'<a href="/carte/migrations/"[^>]*aria-current="page"', html)
    assert not re.search(r'<a href="/carte/"[^>]*aria-current="page"', html)
    assert "<details" in html
    assert '<a href="/carte/"' in html


def test_migrations_page_of_an_unknown_person_is_a_404(client):
    assert client.get(reverse("core:migrations_person", args=[999])).status_code == 404


def test_tree_page_offers_the_kinship_tool(client, family):
    html = client.get(reverse("core:tree_person", args=[family["paul"].pk])).content.decode()

    for role in ("kinship-open", "panel-kinship", "kinship", "kinship-missing"):
        assert f'data-role="{role}"' in html


def test_person_page_highlights_nothing_in_the_navigation(client):
    # « person » est un morceau de « network_person » ou « tree_person » : les liens de la
    # navigation comparent des noms d'URL entiers.
    paul = Person.objects.create(given_names="Paul")

    html = client.get(reverse("core:person", args=[paul.pk])).content.decode()

    navigation = re.search(r"<nav .*?</nav>", html, re.S)[0]
    # Restent les variantes « data-active: » du menu « Arbre », inactives ici.
    assert not re.search(r"(?<!:)\bbg-secondary-container\b", navigation)
