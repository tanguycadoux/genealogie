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

Les écritures (positions du graphe en réseau) passent en plus par :data:`WRITE_AUTH` :
la protection CSRF de Django (jeton du cookie ``csrftoken`` renvoyé dans l'en-tête
``X-CSRFToken``), puis :data:`AUTH`. Ouverte ou non, l'API ne se laisse donc pas modifier
par une autre page ouverte dans le navigateur.
"""

from typing import Literal

from django.http import HttpRequest
from ninja import NinjaAPI, Query
from ninja.errors import HttpError, ValidationError
from ninja.renderers import JSONRenderer
from ninja.utils import check_csrf

from apps.api import schemas, serializers
from apps.genealogy import limits, services
from apps.genealogy.models import Person
from apps.layouts import services as layouts

# Accès (voir la docstring du module) : None = ouvert à tous.
AUTH = None
DOCS_ACCESS = None


class CsrfProtected:
    """Accès des écritures : jeton CSRF exigé (403 en JSON sinon), puis ``auth``.

    django-ninja ne vérifie le jeton qu'avec une authentification par cookie ; l'API
    étant ouverte, on le vérifie ici, comme le ferait un formulaire Django.
    """

    def __init__(self, auth=None):
        self.auth = auth

    def __call__(self, request: HttpRequest):
        if check_csrf(request) is not None:
            raise HttpError(
                403,
                "Jeton CSRF absent ou invalide : rechargez la page, puis réessayez.",
            )
        return self.auth(request) if self.auth is not None else True


#: Accès des écritures : CSRF, puis le même accès que le reste de l'API.
WRITE_AUTH = CsrfProtected(AUTH)

# Les bornes que les pages partagent (degrés, générations…) sont dans apps.genealogy.limits ;
# celles-ci ne servent qu'à l'API.

#: Générations d'ascendants par défaut de la frise : aucune (compatible avec les
#: premiers clients, qui ne connaissaient que la descendance).
DEFAULT_TIMELINE_ANCESTORS = 0

#: Événements avec un lieu examinés par défaut par la carte (au plus : MAX_MAP_EVENTS).
DEFAULT_MAP_LIMIT = 5000

#: Personnes par défaut et au plus du graphe en réseau.
DEFAULT_NETWORK_LIMIT = 5000
MAX_NETWORK_LIMIT = 10000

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
        "Le contrat JSON lu par les affichages (réseau, arbre, frise, carte). Graphe normalisé : "
        "personnes, unions et filiations en listes à plat, reliées par leurs identifiants."
    ),
    urls_namespace="api-v1",
    auth=AUTH,
    docs_decorator=DOCS_ACCESS,
    renderer=UTF8JSONRenderer(),
)

# Erreurs : toujours du JSON, en français.

ERRORS = {404: schemas.Error, 422: schemas.ValidationErrors}
WRITE_ERRORS = {403: schemas.Error, 422: schemas.ValidationErrors}

_MESSAGES = {
    "missing": "est obligatoire.",
    "int_parsing": "doit être un nombre entier.",
    "int_from_float": "doit être un nombre entier.",
    "greater_than_equal": "doit être supérieur ou égal à {ge}.",
    "less_than_equal": "doit être inférieur ou égal à {le}.",
    "string_too_short": "doit contenir au moins {min_length} caractère(s).",
    "string_too_long": "doit contenir au plus {max_length} caractères.",
    "bool_parsing": "doit valoir true ou false.",
    "literal_error": "doit valoir {expected}.",
    "requires_person": "n'est possible qu'avec « personne ».",
    "float_parsing": "doit être un nombre.",
    "finite_number": "doit être un nombre fini.",
    "bool_type": "doit valoir true ou false.",
    "int_type": "doit être un nombre entier.",
    "float_type": "doit être un nombre.",
    "list_type": "doit être une liste.",
    "model_attributes_type": "doit être un objet.",
    "dict_type": "doit être un objet.",
    "too_long": "doit contenir au plus {max_length} élément(s).",
    "json_invalid": "n'est pas du JSON valide.",
}


def _expected(ctx: dict) -> dict:
    """« 'a' or 'b' » (Pydantic) devient « « a » ou « b » »."""
    if "expected" in ctx:
        values = [v.strip().strip("'") for v in ctx["expected"].replace(" or ", ", ").split(",")]
        ctx = {**ctx, "expected": " ou ".join(f"« {v} »" for v in values)}
    return ctx


def _location(loc: tuple) -> str:
    """Nom du paramètre en erreur : « degres » dans la requête ; dans le corps, le chemin
    du champ, « positions[3].x »."""
    if not loc:
        return ""
    if loc[0] != "body":
        return str(loc[-1])
    name = ""
    # Sans le nom du paramètre de la fonction (loc[1]).
    for part in loc[2:]:
        name += f"[{part}]" if isinstance(part, int) else f".{part}" if name else str(part)
    return name or "corps"


def _parameter_error(error: dict) -> dict:
    name = _location(tuple(error.get("loc") or ()))
    template = _MESSAGES.get(error.get("type", ""))
    message = (
        template.format(**_expected(error.get("ctx", {}))) if template else error.get("msg", "")
    )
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


#: Paramètre ``profondeur`` des affichages : les pages le demandent pour borner leurs
#: curseurs, même quand ils ne montrent qu'une partie de la famille.
DEPTH = Query(
    False,
    description="Donne aussi dans ``depth`` le nombre de générations (ou de degrés) connues, "
    "au-delà même de ce qui est demandé : quelques requêtes de plus.",
)


# Points d'accès


@api.get(
    "/reseau",
    response={200: schemas.Network, **ERRORS},
    summary="Graphe en réseau : voisinage d'une personne ou toute la base",
    tags=["reseau"],
)
def network(
    request: HttpRequest,
    personne: int | None = Query(
        None,
        description="Identifiant de la personne centrale. Sans elle, toute la base (dans la "
        "limite de ``limite`` personnes).",
    ),
    degres: int | None = Query(
        None,
        ge=0,
        le=limits.MAX_DEGREES,
        description=f"Avec ``personne`` : nombre de degrés autour d'elle, un degré étant un "
        f"saut vers un parent, un enfant ou un conjoint ({limits.DEFAULT_DEGREES} par "
        f"défaut ; 0 : la personne seule).",
    ),
    limite: int = Query(
        DEFAULT_NETWORK_LIMIT,
        ge=1,
        le=MAX_NETWORK_LIMIT,
        description="Nombre de personnes au plus, les plus proches d'abord (pour toute la "
        "base : par id) ; au-delà, ``truncated`` est vrai.",
    ),
    profondeur: bool = DEPTH,
):
    """Les personnes à ``degres`` degrés au plus de la personne centrale, ou toute la
    base, avec les unions et les filiations qui les relient (listes à plat).

    Degré : un saut d'une personne à son parent (partenaire connu d'une union dont elle est
    issue, quelle que soit la nature de la filiation), à son enfant ou à son conjoint
    (autre partenaire d'une de ses unions). ``degree`` donne pour chacun le plus petit
    nombre de sauts : 1 pour les parents, enfants et conjoints ; 2 pour les grands-parents,
    petits-enfants, frères et sœurs, beaux-parents… Une personne atteinte par plusieurs
    chemins (implexe) n'apparaît qu'une fois.

    Un lien n'est donné que si ses deux bouts sont dans le réseau : une union, si tous ses
    partenaires connus y sont. ``expandable`` signale les personnes qui ont d'autres
    proches, hors du réseau.

    Nombre de requêtes SQL fixe sans ``personne``, borné par degré avec elle ; jamais
    proportionnel au nombre de personnes.
    """
    if personne is None:
        if degres is not None:
            raise ValidationError([{"loc": ("query", "degres"), "type": "requires_person"}])
        value = services.network(limit=limite)
        return serializers.network(value, None, limite, layouts.network_positions(value.people))

    person = _get_person(personne)
    if degres is None:
        degres = limits.DEFAULT_DEGREES
    value = services.network(person, degres, limit=limite)
    known = None
    if profondeur:
        # Rien hors du réseau : tout est là, il n'y a rien de plus à parcourir.
        if value.expandable or value.truncated:
            known = services.known_degrees(person)
        else:
            known = max(value.degrees.values())
    positions = layouts.network_positions(value.people)
    return serializers.network(value, degres, limite, positions, known)


@api.put(
    "/reseau/positions",
    response={200: schemas.PositionsSaved, **WRITE_ERRORS},
    auth=WRITE_AUTH,
    summary="Graphe en réseau : enregistrer des positions",
    tags=["reseau"],
)
def save_network_positions(request: HttpRequest, payload: schemas.PositionsUpdate):
    """Enregistre la place de personnes dans le graphe en réseau (un seul plan pour tout
    le réseau), créée ou remplacée. Les identifiants inconnus sont ignorés (``unknown``).

    Jeton CSRF exigé (en-tête ``X-CSRFToken``). Trois requêtes SQL au plus, quel que soit
    le nombre de positions.
    """
    placements = [layouts.Placement(person_id=p.person, x=p.x, y=p.y) for p in payload.positions]
    return serializers.positions_saved(layouts.save_network_positions(placements))


@api.delete(
    "/reseau/positions",
    response={200: schemas.PositionsDeleted, **WRITE_ERRORS},
    auth=WRITE_AUTH,
    summary="Graphe en réseau : réinitialiser la disposition",
    tags=["reseau"],
)
def reset_network_positions(request: HttpRequest):
    """Oublie toutes les positions enregistrées : le graphe repart des années de
    naissance.
    Jeton CSRF exigé."""
    return {"deleted": layouts.reset_network_positions()}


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
        limits.DEFAULT_GENERATIONS,
        ge=0,
        le=limits.MAX_GENERATIONS,
        description="Générations d'ascendants (0 : aucun).",
    ),
    descendants: int = Query(
        limits.DEFAULT_GENERATIONS,
        ge=0,
        le=limits.MAX_GENERATIONS,
        description="Générations de descendants (0 : aucun).",
    ),
    fratrie: bool = Query(
        False,
        description="Inclure les frères et sœurs de la personne centrale (germains, demi-, "
        "adoptifs ou incertains), avec leurs filiations : trois requêtes de plus.",
    ),
    profondeur: bool = DEPTH,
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
    known = services.known_generations(person) if profondeur else None
    return serializers.tree(centered, ascendants, descendants, fratrie, known)


@api.get(
    "/frise/{person_id}",
    response={200: schemas.Timeline, **ERRORS},
    summary="Frise : ascendance, descendance et événements datés",
    tags=["frise"],
)
def timeline(
    request: HttpRequest,
    person_id: int,
    ascendants: int = Query(
        DEFAULT_TIMELINE_ANCESTORS,
        ge=0,
        le=limits.MAX_GENERATIONS,
        description="Générations d'ascendants (0 : aucun, par défaut).",
    ),
    descendants: int = Query(
        limits.DEFAULT_GENERATIONS,
        ge=0,
        le=limits.MAX_GENERATIONS,
        description="Générations de descendants (0 : l'ancêtre seul, avec ses conjoints).",
    ),
    conjoints: bool = Query(
        True,
        description="Inclure les événements des conjoints hors lignée. Les conjoints "
        "figurent toujours dans ``persons`` (résumé, naissance et décès), car les unions les "
        "désignent ; avec ``false``, leur liste ``events`` est vide.",
    ),
    profondeur: bool = DEPTH,
):
    """La personne choisie, ses ascendants sur ``ascendants`` générations et ses descendants
    sur ``descendants`` générations, avec **tous** leurs événements (dates complètes :
    bornes, précision, clé de tri) et ceux de leurs unions, en ordre chronologique.

    Chaque personne se rattache à ses parents par ``filiations`` et ``unions``, comme dans
    l'arbre ; ``generations`` suit la même convention (positives vers les ascendants,
    négatives vers les descendants). Début et fin de vie : ``birth`` (naissance, ou à
    défaut baptême) et ``death`` (décès, ou à défaut inhumation) de chaque personne ; leur
    ``kind`` dit lequel. Les dates non interprétées sont présentes
    (``interpreted=false``) ; ``span`` donne l'étendue des dates, pour l'axe.

    Nombre de requêtes SQL borné par génération, pas par personne ni par événement.
    """
    person = _get_person(person_id)
    value = services.person_timeline(
        person, descendants, ancestors_generations=ascendants, with_partner_events=conjoints
    )
    known = services.known_generations(person) if profondeur else None
    return serializers.timeline(value, ascendants, descendants, conjoints, known)


@api.get(
    "/carte",
    response={200: schemas.Map, **ERRORS},
    summary="Carte : lieux localisés et événements",
    tags=["carte"],
)
def event_map(
    request: HttpRequest,
    personne: int | None = Query(
        None,
        description="Identifiant de la personne de départ. Sans elle, toute la base (dans la "
        "limite de ``limite`` événements).",
    ),
    branche: Literal["ascendants", "descendants"] | None = Query(
        None,
        description="Avec ``personne`` : ses ascendants ou ses descendants ; les deux si absent.",
    ),
    generations: int | None = Query(
        None,
        ge=0,
        le=limits.MAX_GENERATIONS,
        description=f"Avec ``personne`` : générations parcourues dans la branche "
        f"({limits.DEFAULT_GENERATIONS} par défaut ; 0 : la personne seule).",
    ),
    limite: int = Query(
        DEFAULT_MAP_LIMIT,
        ge=1,
        le=limits.MAX_MAP_EVENTS,
        description="Nombre d'événements avec un lieu examinés au plus, dans l'ordre "
        "chronologique ; au-delà, ``summary.truncated`` est vrai.",
    ),
    profondeur: bool = DEPTH,
):
    """Les lieux localisés et les événements qui s'y rattachent, avec les personnes et les
    unions qu'ils concernent (listes à plat, chacune une seule fois).

    Un événement dont le lieu n'a pas de coordonnées est placé sur le lieu englobant le
    plus proche qui en a (``located_at``, ``approximate``). Un événement sans lieu, ou dont
    aucun lieu englobant n'a de coordonnées, n'est pas sur la carte, mais ``summary`` le
    compte.

    Avec ``personne``, les événements de sa lignée : ceux dont le sujet est une personne de
    la branche, ou une union dont l'un des partenaires en est (mariage avec un conjoint).

    Les événements sont en ordre chronologique : le parcours d'une personne est la suite
    des ``located_at`` de ses événements et de ceux de ses unions.

    Nombre de requêtes SQL fixe sans ``personne``, borné par génération avec elle ; jamais
    proportionnel au nombre de personnes, d'événements ou de lieux.
    """
    if personne is None:
        misplaced = [
            name
            for name, value in (("branche", branche), ("generations", generations))
            if value is not None
        ]
        if misplaced:
            raise ValidationError(
                [{"loc": ("query", name), "type": "requires_person"} for name in misplaced]
            )
        value = services.event_map(limit=limite)
        return serializers.event_map(value, None, limite)

    person = _get_person(personne)
    if generations is None:
        generations = limits.DEFAULT_GENERATIONS
    value = services.event_map(
        person,
        ancestors_generations=generations if branche != "descendants" else 0,
        descendants_generations=generations if branche != "ascendants" else 0,
        limit=limite,
    )
    branch = {"ascendants": "ancestors", "descendants": "descendants"}.get(branche)
    known = None
    if profondeur:
        up, down = services.known_generations(person)
        known = {"ascendants": up, "descendants": down}.get(branche, max(up, down))
    applied = schemas.MapFilter(
        person=person.pk, branch=branch, generations=generations, depth=known
    )
    return serializers.event_map(value, applied, limite)


@api.get(
    "/parente/{person_id}/{other_id}",
    response={200: schemas.Kinship, **ERRORS},
    summary="Chemin de parenté entre deux personnes",
    tags=["personnes"],
)
def kinship(request: HttpRequest, person_id: int, other_id: int):
    """Comment la première personne est liée à la seconde : le nom du lien en français, et
    le chemin (personnes, unions, filiations).

    Les ancêtres communs (biologiques, de nature inconnue ou adoptifs) passent avant
    l'alliance ; des conjoints aussi parents ont les deux liens. L'accueil et les autres
    filiations ne comptent que dans un lien par alliance.

    Sept requêtes SQL au plus pour le chemin, quelle que soit sa longueur.
    """
    value = services.kinship_between(_get_person(person_id), _get_person(other_id))
    return serializers.kinship(value)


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
        description="Mots cherchés dans le nom et les prénoms, sans tenir compte des accents "
        "ni de la casse (« jean dup » trouve Jean DUPONT, « eloise » trouve Éloïse) ; chaque "
        "mot doit être trouvé.",
    ),
    limite: int = Query(
        DEFAULT_SEARCH_LIMIT,
        ge=1,
        le=MAX_SEARCH_LIMIT,
        description="Nombre de résultats au plus.",
    ),
):
    """Personnes dont les prénoms et le nom contiennent chacun des mots de ``q``, sans
    tenir compte des accents ni de la casse, triées par nom puis prénoms. Deux requêtes
    SQL, quel que soit le nombre de résultats ; aucune si ``q`` n'a aucun mot (aucun
    résultat)."""
    found = list(Person.objects.search(q).with_main_events()[: limite + 1])
    return {
        "results": [serializers.person(p) for p in found[:limite]],
        "more": len(found) > limite,
    }
