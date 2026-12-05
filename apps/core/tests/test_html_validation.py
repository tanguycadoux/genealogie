"""Validation HTML des pages principales avec le Nu Html Checker, en local.

Installer le validateur : `python manage.py install_validator`. Sans lui, ces
tests sont ignorés, sauf si `REQUIRE_HTML_VALIDATOR=1` (cas de la CI) : ils
échouent alors, pour ne jamais passer en silence.

Pour valider une nouvelle page, ajouter une ligne à PAGES.

Les pages de l'administration de Django ne sont pas dans PAGES : le balisage propre à
Django y produit des messages que le projet ne maîtrise pas. Une page de l'administration
qui contient un gabarit à nous est validée à part, en écartant ces seuls messages connus
(DJANGO_ADMIN_MESSAGES) : tout autre message fait échouer le test.
"""

import os

import pytest
from django.urls import reverse

from apps.core.html_validation import ValidatorNotFound, find_vnu, validate_html
from apps.genealogy.models import Place

# Pages validées : (nom d'URL, arguments de l'URL).
PAGES = [
    pytest.param("core:home", {}, id="accueil"),
]

# Débuts des messages connus du balisage de l'administration de Django, écartés pour ses
# pages : tableaux de la barre latérale (lignes d'une colonne de moins que l'en-tête) et
# option vide des listes à autocomplétion.
DJANGO_ADMIN_MESSAGES = (
    "A table row was 2 columns wide, which is less than the column count",
    "Element “option” without attribute “label” must not be empty.",
)


@pytest.fixture(scope="module")
def vnu():
    try:
        return find_vnu()
    except ValidatorNotFound as exc:
        if os.environ.get("REQUIRE_HTML_VALIDATOR") == "1":
            pytest.fail(f"REQUIRE_HTML_VALIDATOR=1 mais {exc}", pytrace=False)
        pytest.skip(str(exc))


def assert_valid(html, vnu, label, ignored=()):
    messages = [m for m in validate_html(html, vnu) if not m.message.startswith(ignored)]
    if messages:
        details = "\n".join(str(message) for message in messages)
        pytest.fail(
            f"{label} : {len(messages)} problème(s) signalé(s) par le validateur HTML :\n{details}",
            pytrace=False,
        )


@pytest.mark.django_db
@pytest.mark.parametrize(("url_name", "kwargs"), PAGES)
def test_page_is_valid_html(client, vnu, url_name, kwargs):
    url = reverse(url_name, kwargs=kwargs)
    response = client.get(url)

    assert response.status_code == 200
    assert_valid(response.content.decode(), vnu, f"{url_name} ({url})")


@pytest.mark.django_db
def test_place_change_form_is_valid_html(admin_client, vnu):
    """Fiche d'un lieu dans l'administration, avec le bouton « Géocoder » ajouté par le
    gabarit d'apps.geocoding (styles et formulaire) : seuls les messages connus de Django
    sont tolérés."""
    place = Place.objects.create(name="Brest")
    url = reverse("admin:genealogy_place_change", args=[place.pk])
    response = admin_client.get(url)

    assert response.status_code == 200
    html = response.content.decode()
    assert "Géocoder</button>" in html
    assert_valid(html, vnu, f"fiche d'un lieu ({url})", ignored=DJANGO_ADMIN_MESSAGES)


def test_validator_reports_errors(vnu):
    """Garde-fou : le filtrage des messages ne doit pas masquer une vraie erreur."""
    broken = '<!DOCTYPE html><html lang="fr"><head><title>t</title></head><body><p><div></body>'

    messages = validate_html(broken, vnu)

    assert any("div" in message.message for message in messages)
    assert all(message.line for message in messages)
