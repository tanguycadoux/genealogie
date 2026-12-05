"""Points d'accès de l'API, version 1, montés sous ``/api/v1/`` (voir config/urls.py).

L'API ne lit l'arbre que par :mod:`apps.genealogy.services` ; elle ne lit directement un
modèle que pour un objet seul (une personne par sa clé) ou une liste simple (recherche
par le nom). Les réponses suivent les schémas de :mod:`apps.api.schemas`, documentés en
OpenAPI : ``/api/v1/docs`` (documentation interactive), ``/api/v1/openapi.json``.

Accès : **point unique**, :data:`AUTH` et :data:`DOCS_ACCESS` ci-dessous. L'outil est
personnel et tourne en local : l'API est ouverte. Pour la réserver plus tard aux
personnes connectées (famille), il suffira de les changer, par exemple :

    from django.contrib.admin.views.decorators import staff_member_required
    from ninja.security import django_auth

    AUTH = django_auth  # session Django : 401 en JSON sans connexion
    DOCS_ACCESS = staff_member_required

Tous les points d'accès, présents et à venir, en héritent, documentation comprise.
"""

from django.db.models import Q
from django.http import HttpRequest
from ninja import NinjaAPI, Query
from ninja.errors import HttpError, ValidationError
from ninja.renderers import JSONRenderer

from apps.api import schemas, serializers
from apps.genealogy import services
from apps.genealogy.models import Person

# Accès (voir la docstring du module) : None = ouvert à tous.
AUTH = None
DOCS_ACCESS = None

#: Générations par défaut et au plus, de chaque côté de l'arbre.
DEFAULT_ANCESTORS = 3
DEFAULT_DESCENDANTS = 3
MAX_GENERATIONS = 10

#: Résultats par défaut et au plus d'une recherche de personnes.
DEFAULT_SEARCH_LIMIT = 20
MAX_SEARCH_LIMIT = 100


class UTF8JSONRenderer(JSONRenderer):
    """JSON en UTF-8 (« é » plutôt que « \\u00e9 ») : plus lisible, plus court."""

    json_dumps_params = {"ensure_ascii": False}


api = NinjaAPI(
    title="Généalogie",
    version="1",
    description=(
        "Le contrat JSON lu par les affichages (arbre, frise, carte). Graphe normalisé : "
        "personnes, unions et filiations en listes à plat, reliées par leurs identifiants."
    ),
    urls_namespace="api-v1",
    auth=AUTH,
    docs_decorator=DOCS_ACCESS,
    renderer=UTF8JSONRenderer(),
)

# Erreurs : toujours du JSON, en français.

ERRORS = {404: schemas.Error, 422: schemas.ValidationErrors}

_MESSAGES = {
    "missing": "est obligatoire.",
    "int_parsing": "doit être un nombre entier.",
    "int_from_float": "doit être un nombre entier.",
    "greater_than_equal": "doit être supérieur ou égal à {ge}.",
    "less_than_equal": "doit être inférieur ou égal à {le}.",
    "string_too_short": "doit contenir au moins {min_length} caractère(s).",
    "string_too_long": "doit contenir au plus {max_length} caractères.",
}


def _parameter_error(error: dict) -> dict:
    loc = error.get("loc") or ()
    name = str(loc[-1]) if loc else ""
    template = _MESSAGES.get(error.get("type", ""))
    message = template.format(**error.get("ctx", {})) if template else error.get("msg", "")
    return {"parameter": name, "message": message}


@api.exception_handler(ValidationError)
def validation_error(request: HttpRequest, exc: ValidationError):
    errors = [_parameter_error(e) for e in exc.errors]
    detail = " ".join(f"« {e['parameter']} » {e['message']}" for e in errors)
    return api.create_response(
        request,
        {"detail": f"Paramètres invalides : {detail}", "errors": errors},
        status=422,
    )


def _get_person(person_id: int, people=Person.objects) -> Person:
    person = people.filter(pk=person_id).first()
    if person is None:
        raise HttpError(404, f"Aucune personne n'a l'identifiant {person_id}.")
    return person


# Points d'accès


@api.get(
    "/arbre/{person_id}",
    response={200: schemas.Tree, **ERRORS},
    summary="Arbre centré sur une personne",
    tags=["arbre"],
)
def tree(
    request: HttpRequest,
    person_id: int,
    ascendants: int = Query(
        DEFAULT_ANCESTORS,
        ge=0,
        le=MAX_GENERATIONS,
        description="Générations d'ascendants (0 : aucun).",
    ),
    descendants: int = Query(
        DEFAULT_DESCENDANTS,
        ge=0,
        le=MAX_GENERATIONS,
        description="Générations de descendants (0 : aucun).",
    ),
    fratrie: bool = Query(
        False,
        description="Inclure les frères et sœurs de la personne centrale (germains, demi-, "
        "adoptifs ou incertains), avec leurs filiations : trois requêtes de plus.",
    ),
):
    """La personne, ses ascendants sur ``ascendants`` générations et ses descendants sur
    ``descendants`` générations, avec leurs unions et filiations.

    Partenaires inclus : toutes les unions de chaque personne de la lignée (ascendants,
    personne centrale, descendants), avec l'autre partenaire, même hors lignée (conjoint
    d'un descendant, second conjoint d'un ascendant). Les enfants d'une union hors du
    chemin de la lignée (demi-frères et sœurs d'un ascendant) ne sont pas inclus ; ceux
    de la personne centrale le sont avec ``fratrie=true``.

    Nombre de requêtes SQL borné par génération, pas par personne.
    """
    person = _get_person(person_id)
    centered = services.centered_tree(person, ascendants, descendants, with_siblings=fratrie)
    return serializers.tree(centered, ascendants, descendants, fratrie)


@api.get(
    "/personnes/{person_id}",
    response={200: schemas.PersonSummary, **ERRORS},
    summary="Résumé d'une personne",
    tags=["personnes"],
)
def person(request: HttpRequest, person_id: int):
    """Identité, naissance (ou baptême) et décès (ou inhumation) d'une personne."""
    return serializers.person(_get_person(person_id, Person.objects.with_main_events()))


@api.get(
    "/personnes",
    response={200: schemas.PersonSearch, 422: schemas.ValidationErrors},
    summary="Recherche de personnes par le nom",
    tags=["personnes"],
)
def search(
    request: HttpRequest,
    q: str = Query(
        ...,
        min_length=1,
        max_length=200,
        description="Mots cherchés dans le nom et les prénoms, sans tenir compte de la casse "
        "(« jean dup » trouve Jean DUPONT) ; chaque mot doit être trouvé.",
    ),
    limite: int = Query(
        DEFAULT_SEARCH_LIMIT,
        ge=1,
        le=MAX_SEARCH_LIMIT,
        description="Nombre de résultats au plus.",
    ),
):
    """Personnes dont le nom ou les prénoms contiennent chacun des mots de ``q``, triées
    par nom puis prénoms. Deux requêtes SQL, quel que soit le nombre de résultats ;
    aucune si ``q`` n'a que des espaces (aucun résultat)."""
    words = q.split()
    if not words:
        return {"results": [], "more": False}
    people = Person.objects.with_main_events()
    for word in words:
        people = people.filter(Q(surname__icontains=word) | Q(given_names__icontains=word))
    found = list(people[: limite + 1])
    return {
        "results": [serializers.person(p) for p in found[:limite]],
        "more": len(found) > limite,
    }
