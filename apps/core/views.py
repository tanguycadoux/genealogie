"""Pages HTML : accueil (recherche de personnes), fiche personne et pages des affichages.

Les pages lisent l'arbre par les services du domaine (`apps.genealogy.services`) ; elles
ne lisent un modèle directement que pour un objet seul (une personne par sa clé) ou une
liste simple (la recherche par le nom).
"""

from dataclasses import dataclass

from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from apps.genealogy import services
from apps.genealogy.models import Person

# Nombre de résultats affichés par la recherche ; au-delà, on invite à préciser.
SEARCH_LIMIT = 50
# Longueur maximale prise en compte dans le texte cherché.
QUERY_MAX_LENGTH = 200
# Degrés proposés par le graphe en réseau (l'API en accepte de 0 à 10 ; 0, la personne
# seule, n'a pas d'intérêt pour un graphe).
NETWORK_MIN_DEGREES = 1
NETWORK_MAX_DEGREES = 10


def home(request):
    """Accueil : recherche de personnes par le nom (``?q=``), sans tenir compte des accents
    ni de la casse. Deux requêtes SQL pour une recherche, quel que soit le nombre de
    résultats ; aucune sans recherche."""
    query = request.GET.get("q", "")[:QUERY_MAX_LENGTH].strip()
    results, more = [], False
    if query:
        found = list(Person.objects.search(query).with_main_events()[: SEARCH_LIMIT + 1])
        results, more = found[:SEARCH_LIMIT], len(found) > SEARCH_LIMIT
    return render(
        request,
        "core/home.html",
        {"query": query, "results": results, "more": more, "search_limit": SEARCH_LIMIT},
    )


@dataclass(frozen=True)
class Display:
    """Lien vers un affichage centré sur une personne (graphe, arbre, frise, carte)."""

    label: str
    icon: str  # nom d'une icône Material Symbols Rounded
    url: str


def displays(person: Person) -> list[Display]:
    """Affichages centrés sur ``person``, montrés dans la zone « Affichages » de sa fiche.

    Point d'extension : chaque affichage ajoute ici son lien quand sa page existe (le
    graphe en réseau avec #42, puis l'arbre, la frise et la carte). Tant que la liste est
    vide, la fiche ne montre pas la zone : aucun lien mort.
    """
    return [
        Display("Réseau", "hub", reverse("core:network_person", args=[person.pk])),
    ]


def person(request, person_id):
    """Fiche d'une personne : identité, événements, parents, fratrie, unions et enfants,
    sources. Nombre de requêtes SQL fixe (voir :func:`services.person_profile`)."""
    subject = get_object_or_404(Person, pk=person_id)
    return render(
        request,
        "core/person.html",
        {"profile": services.person_profile(subject), "displays": displays(subject)},
    )


def _network_degrees(value: str) -> int | None:
    """Degrés demandés par ``?degres=`` ; None (défaut de l'API) s'ils sont absents ou
    invalides : la page s'affiche quand même."""
    try:
        degrees = int(value)
    except ValueError:
        return None
    return degrees if NETWORK_MIN_DEGREES <= degrees <= NETWORK_MAX_DEGREES else None


def _url_template(name: str) -> str:
    """URL d'une page par personne, avec ``{id}`` à la place de l'identifiant :
    « /personnes/{id}/ »."""
    sentinel = 987654321
    return reverse(name, args=[sentinel]).replace(str(sentinel), "{id}")


def network(request, person_id=None):
    """Graphe en réseau, centré sur une personne (``/reseau/<id>/?degres=N``) ou réseau
    entier (``/reseau/``).

    La page ne fournit que le cadre et le point de montage (attributs ``data-*`` : URL de
    l'API et des pages, personne, degrés) ; le graphe est dessiné par le module
    ``static/js/reseau/``, qui ne lit que l'API. Deux requêtes SQL (la personne centrale
    et ses événements principaux, pour ses dates), aucune pour le réseau entier.
    """
    subject = None
    if person_id is not None:
        subject = get_object_or_404(Person.objects.with_main_events(), pk=person_id)
    mount = {
        "api": reverse("api-v1:network"),
        "search": reverse("api-v1:search"),
        "person": subject.pk if subject else "",
        "degrees": _network_degrees(request.GET.get("degres", "")) or "",
        "min_degrees": NETWORK_MIN_DEGREES,
        "max_degrees": NETWORK_MAX_DEGREES,
        # Gabarits d'URL : le module remplace {id} par l'identifiant d'une personne.
        "person_url": _url_template("core:person"),
        "page_url": _url_template("core:network_person"),
        "whole_url": reverse("core:network"),
        "positions": reverse("api-v1:save_network_positions"),
        "position_url": _url_template("api-v1:release_network_position"),
    }
    return render(request, "core/network.html", {"subject": subject, "mount": mount})
