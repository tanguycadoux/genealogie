"""Validation HTML des pages principales avec le Nu Html Checker, en local.

Installer le validateur : `python manage.py install_validator`. Sans lui, ces
tests sont ignorés, sauf si `REQUIRE_HTML_VALIDATOR=1` (cas de la CI) : ils
échouent alors, pour ne jamais passer en silence.

Pour valider une nouvelle page, ajouter une ligne à PAGES.

La documentation interactive de l'API (`/api/v1/docs`) n'est pas dans PAGES : c'est la page
Swagger UI fournie par django-ninja, dont le balisage n'est pas à nous.

Les pages de l'administration de Django ne sont pas dans PAGES : le balisage propre à
Django y produit des messages que le projet ne maîtrise pas. Une page de l'administration
qui contient un gabarit à nous est validée à part, en écartant ces seuls messages connus
(DJANGO_ADMIN_MESSAGES) : tout autre message fait échouer le test.
"""

import os

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.core.html_validation import (
    JAVA_ARCHIVES,
    VNU_ARCHIVE,
    ValidatorNotFound,
    find_vnu,
    validate_html,
)
from apps.core.views import SEARCH_LIMIT
from apps.documents import services
from apps.documents.models import Document, DocumentPerson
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

# Pages validées : (nom d'URL, arguments de l'URL, paramètres GET). Elles sont
# servies sur la petite famille fictive de la fixture `family` : la fiche est
# celle de Paul (clé `PAUL`), qui a des parents, une sœur, une union, un enfant,
# des événements avec lieu et participant, et des sources ; `SEUL` n'a ni proche, ni
# événement, ni source (rubriques vides). Plus de `SEARCH_LIMIT` homonymes font
# afficher une recherche limitée.
PAUL = 1
SEUL = 1000
# Documents (fictifs) : un PDF qui prouve la naissance de Paul, et une image sans lien.
PDF = 1
IMAGE = 2
PAGES = [
    pytest.param("core:home", {}, {}, id="accueil"),
    pytest.param("core:home", {}, {"q": "kerivel"}, id="accueil-resultats"),
    pytest.param("core:home", {}, {"q": "homonyme"}, id="accueil-resultats-limites"),
    pytest.param("core:home", {}, {"q": "personne"}, id="accueil-sans-resultat"),
    pytest.param("core:people", {}, {}, id="personnes"),
    pytest.param("core:people", {}, {"tri": "naissance", "ordre": "desc"}, id="personnes-triees"),
    pytest.param("core:people", {}, {"q": "absent"}, id="personnes-aucune"),
    pytest.param(
        "core:people",
        {},
        {"n_du": "1840", "pn_type": "avec", "d_le": "jamais"},
        id="personnes-filtrees",
    ),
    pytest.param("core:person", {"person_id": PAUL}, {}, id="fiche"),
    pytest.param("core:person", {"person_id": SEUL}, {}, id="fiche-sans-proches"),
    pytest.param("core:document", {"document_id": PDF}, {"page": "1"}, id="document-pdf"),
    pytest.param("core:document", {"document_id": IMAGE}, {}, id="document-image-sans-lien"),
    pytest.param("core:network", {}, {}, id="reseau-entier"),
    pytest.param("core:network_person", {"person_id": PAUL}, {"degres": "3"}, id="reseau"),
    pytest.param("core:network_person", {"person_id": SEUL}, {}, id="reseau-sans-dates"),
    pytest.param("core:tree", {}, {}, id="arbre-sans-personne"),
    pytest.param(
        "core:tree_person",
        {"person_id": PAUL},
        {"ascendants": "2", "descendants": "0", "fratrie": "non"},
        id="arbre",
    ),
    pytest.param(
        "core:tree_person",
        {"person_id": PAUL},
        {"vue": "eventail", "rayon": "naissance"},
        id="arbre-eventail",
    ),
    pytest.param("core:tree_person", {"person_id": SEUL}, {}, id="arbre-sans-dates"),
    pytest.param("core:timeline", {}, {}, id="frise-sans-personne"),
    pytest.param(
        "core:timeline_person",
        {"person_id": PAUL},
        {"ascendants": "2", "descendants": "1", "conjoints": "non"},
        id="frise",
    ),
    pytest.param("core:timeline_person", {"person_id": SEUL}, {}, id="frise-sans-dates"),
    pytest.param("core:map", {}, {}, id="carte-entiere"),
    pytest.param(
        "core:map_person",
        {"person_id": PAUL},
        {"branche": "ascendants", "generations": "2"},
        id="carte",
    ),
    pytest.param("core:migrations", {}, {}, id="migrations"),
    pytest.param("core:migrations_person", {"person_id": PAUL}, {}, id="migrations-personne"),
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


@pytest.fixture
def family(settings, tmp_path):
    """Petite famille fictive, pour que les pages montrent toutes leurs rubriques."""
    settings.MEDIA_ROOT = tmp_path
    paul = Person.objects.create(pk=PAUL, given_names="Paul", surname="Kerivel", sex="M")
    jean = Person.objects.create(given_names="Jean", surname="Kerivel", sex="M")
    anne = Person.objects.create(given_names="Anne", surname="Kerivel", sex="F")
    rose = Person.objects.create(given_names="Rose", surname="Le Goff", sex="F")
    louis = Person.objects.create(given_names="Louis", surname="Kerivel", sex="M")
    parents = Union.objects.create(partner1=jean, partner2=None)
    Filiation.objects.create(child=paul, union=parents)
    Filiation.objects.create(child=anne, union=parents)
    couple = Union.objects.create(partner1=paul, partner2=rose, kind=Union.Kind.MARRIAGE)
    Filiation.objects.create(child=louis, union=couple, kind=Filiation.Kind.ADOPTED)
    brest = Place.objects.create(name="Brest", parent=Place.objects.create(name="Finistère"))
    birth = Event.objects.create(person=paul, kind=Event.Kind.BIRTH, date="1/3/1850", place=brest)
    EventParticipant.objects.create(event=birth, person=jean, role="informant")
    Event.objects.create(union=couple, kind=Event.Kind.MARRIAGE, date="1875", notes="Note.")
    source = Source.objects.create(title="État civil", url="https://example.org/acte")
    Citation.objects.create(source=source, event=birth, page="acte 12", text="Extrait.")
    Citation.objects.create(source=source, union=couple, confidence=2)
    pdf = Document.objects.create(
        pk=PDF,
        title="Acte de naissance",
        file=SimpleUploadedFile("acte", b"%PDF-1.7\n"),
        description="Description.",
        transcription="Transcription.",
    )
    services.add_evidence(pdf, event=birth, page=1, confidence=2)
    pdf.unions.add(couple)
    Document.objects.create(
        pk=IMAGE, title="Portrait", file=SimpleUploadedFile("photo", b"\x89PNG\r\n\x1a\n")
    )
    Person.objects.create(pk=SEUL, given_names="Seul")
    Person.objects.bulk_create(
        Person(given_names=f"Homonyme {i}", surname="Le Goff") for i in range(SEARCH_LIMIT + 1)
    )


@pytest.mark.django_db
@pytest.mark.parametrize(("url_name", "kwargs", "query"), PAGES)
def test_page_is_valid_html(client, vnu, family, url_name, kwargs, query):
    url = reverse(url_name, kwargs=kwargs)
    response = client.get(url, query)

    assert response.status_code == 200
    assert_valid(response.content.decode(), vnu, f"{url_name} ({url}, {query})")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "url_name",
    [
        "core:person",
        "core:network_person",
        "core:tree_person",
        "core:timeline_person",
        "core:map_person",
        "core:migrations_person",
    ],
)
def test_not_found_page_is_valid_html(client, vnu, url_name):
    url = reverse(url_name, kwargs={"person_id": 999})
    response = client.get(url)

    assert response.status_code == 404
    assert_valid(response.content.decode(), vnu, f"page introuvable ({url})")


@pytest.mark.django_db
def test_unknown_document_page_is_valid_html(client, vnu):
    url = reverse("core:document", args=[999])
    response = client.get(url)

    assert response.status_code == 404
    assert_valid(response.content.decode(), vnu, f"page introuvable ({url})")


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


def test_admin_document_page_is_valid_html(admin_client, family, vnu, settings, tmp_path):
    """La saisie d'un document a un gabarit à nous (aperçu et participants)."""
    settings.MEDIA_ROOT = tmp_path
    wedding = Event.objects.filter(union__isnull=False).first()
    EventParticipant.objects.create(event=wedding, person_id=SEUL, role="witness")
    document = Document.objects.create(title="Acte", file=SimpleUploadedFile("a", b"%PDF-1.7\n"))
    services.add_evidence(document, event=wedding, page=1)
    url = reverse("admin:documents_document_change", args=[document.pk])

    html = admin_client.get(url).content.decode()

    assert "Ajouter les participants" in html
    assert_valid(html, vnu, "saisie d'un document", ignored=DJANGO_ADMIN_MESSAGES)

    Citation.objects.create(source=Source.objects.create(title="Ancien"), person_id=PAUL)
    DocumentPerson.objects.create(document=document, person_id=PAUL)
    pages = {
        "preuves d'un document": admin_client.get(
            reverse("admin:documents_document_proofs", args=[document.pk])
        ),
        "fusion de sources": admin_client.post(
            reverse("admin:genealogy_source_changelist"),
            {
                "action": "merge_selected",
                "_selected_action": list(Source.objects.values_list("pk", flat=True)),
            },
        ),
    }
    for label, response in pages.items():
        assert_valid(response.content.decode(), vnu, label, ignored=DJANGO_ADMIN_MESSAGES)


def test_validator_reports_errors(vnu):
    """Garde-fou : le filtrage des messages ne doit pas masquer une vraie erreur."""
    broken = '<!DOCTYPE html><html lang="fr"><head><title>t</title></head><body><p><div></body>'

    messages = validate_html(broken, vnu)

    assert any("div" in message.message for message in messages)
    assert all(message.line for message in messages)


@pytest.mark.parametrize("archive", [VNU_ARCHIVE, *JAVA_ARCHIVES.values()], ids=lambda a: a.url)
def test_validator_is_not_downloaded_from_a_moving_address(archive):
    """Sous « latest », le contenu change à chaque version et l'empreinte ne correspond plus."""
    assert "latest" not in archive.url
