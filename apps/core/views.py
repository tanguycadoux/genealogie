"""Pages HTML : accueil (recherche de personnes), fiche personne, page d'un document et pages
des affichages.

Les pages lisent l'arbre par les services du domaine (`apps.genealogy.services`) ; elles
ne lisent un modèle directement que pour un objet seul (une personne par sa clé) ou une
liste simple (la recherche par le nom).
"""

from dataclasses import dataclass
from datetime import date

from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils.http import urlencode
from django.utils.text import slugify
from django.views.decorators.clickjacking import xframe_options_sameorigin

from apps.core import person_filters, person_table
from apps.documents import services as document_services
from apps.documents import thumbnails
from apps.documents.files import CONTENT_TYPES, thumbnail_name
from apps.documents.models import Document, DocumentPerson
from apps.genealogy import limits, services
from apps.genealogy.models import Event, Person
from apps.layouts.services import MAX_BATCH

# Nombre de résultats affichés par la recherche ; au-delà, on invite à préciser.
SEARCH_LIMIT = 50
# Longueur maximale prise en compte dans le texte cherché.
QUERY_MAX_LENGTH = 200
# Réglages des affichages : les maximums et les valeurs par défaut sont ceux de
# apps.genealogy.limits, que l'API applique aussi. Seuls les minimums sont propres aux pages.
# Degrés du graphe en réseau : 0, la personne seule, n'a pas d'intérêt pour un graphe.
MIN_DEGREES = 1
# Générations de l'arbre, de la frise et de la carte.
MIN_GENERATIONS = 0
# Valeurs de ``?fratrie=`` : la fratrie de la personne centrale est montrée par défaut.
TREE_SIBLINGS = {"oui": True, "non": False}
#: Vues de la page de l'arbre (``?vue=``) : la première par défaut.
TREE_VIEWS = ("arbre", "eventail")
#: Rayons de l'éventail (``?rayon=``) : le premier par défaut.
FAN_RADII = ("generation", "naissance")
#: Anneaux de l'éventail (``?generations=``), au moins.
FAN_MIN_GENERATIONS = 1
# Valeurs de ``?conjoints=`` : les conjoints sont montrés par défaut.
TIMELINE_PARTNERS = {"oui": True, "non": False}
# Valeurs de ``?branche=`` ; absente : les deux branches.
MAP_BRANCHES = ("ascendants", "descendants")
# Fond de carte : les tuiles d'OpenStreetMap, seule ressource que le navigateur demande
# à l'extérieur (voir docs/architecture.md, « Le fond de carte »).
MAP_TILES_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
# Numéro de page maximal accepté par ``?page=`` sur la page d'un document.
DOCUMENT_MAX_PAGE = 100_000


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
    graphe en réseau avec #42, puis l'arbre, la frise et la carte avec #18). Tant que la liste est
    vide, la fiche ne montre pas la zone : aucun lien mort.
    """
    return [
        Display("Réseau", "hub", reverse("core:network_person", args=[person.pk])),
        Display("Arbre", "account_tree", reverse("core:tree_person", args=[person.pk])),
        Display("Frise", "timeline", reverse("core:timeline_person", args=[person.pk])),
        Display("Carte", "map", reverse("core:map_person", args=[person.pk])),
    ]


def person_list(request):
    """Tableau de toutes les personnes (#82) : naissance, décès, sources à l'appui et
    nombre de documents, pour repérer ce qui manque.

    Recherche (``?q=``), tri (``?tri=`` et ``?ordre=desc``), filtres d'ensemble
    (``?incomplet=1``, ``?sans_preuve=1``) et filtres par colonne (voir
    :mod:`apps.core.person_filters`) sont dans l'adresse et appliqués ici. Nombre de
    requêtes SQL fixe.
    """
    query = request.GET.get("q", "")[:QUERY_MAX_LENGTH].strip()
    people = Person.objects.search(query) if query else Person.objects.all()
    people = list(people)
    services.load_vital_events(people)
    rows = person_table.build_rows(people, date.today())
    total = Person.objects.count() if query else len(rows)
    places = person_table.place_names(rows)

    incomplete = request.GET.get("incomplet") == "1"
    unproven = request.GET.get("sans_preuve") == "1"
    columns = person_filters.read_filters(request.GET)
    rows = [
        row
        for row in rows
        if (not incomplete or row.is_incomplete)
        and (not unproven or row.is_unproven)
        and columns.matches(row)
    ]
    sort = request.GET.get("tri", "")
    if sort not in person_table.SORT_KEYS:
        sort = "nom"
    descending = request.GET.get("ordre") == "desc"
    rows = person_table.sort_rows(rows, sort, descending)

    # En-têtes : un clic sur l'intitulé trie par la colonne, un second inverse l'ordre ; le
    # bouton voisin ouvre les filtres de la colonne.
    headers = []
    for key, label in person_table.COLUMNS:
        params = request.GET.copy()
        params["tri"] = key
        params.pop("ordre", None)
        if key == sort and not descending:
            params["ordre"] = "desc"
        cleared = request.GET.copy()
        for name in person_filters.PARAMETERS[key]:
            cleared.pop(name, None)
        headers.append(
            {
                "key": key,
                "label": label,
                "url": f"?{params.urlencode()}",
                "order": ("descending" if descending else "ascending") if key == sort else "",
                "filtered": any(
                    request.GET.get(name, "").strip() for name in person_filters.PARAMETERS[key]
                ),
                "clear_url": f"?{cleared.urlencode()}",
            }
        )
    filtered = bool(query or incomplete or unproven or any(h["filtered"] for h in headers))
    reset = {name: request.GET[name] for name in ("tri", "ordre") if name in request.GET}
    return render(
        request,
        "core/people.html",
        {
            "query": query,
            "incomplete": incomplete,
            "unproven": unproven,
            "filtered": filtered,
            "reset_url": f"{reverse('core:people')}{'?' if reset else ''}{urlencode(reset)}",
            "values": request.GET,
            "errors": columns.errors,
            "places": places,
            "choices": {
                "sexes": person_filters.SEXES,
                "states": person_filters.STATES,
                "death_states": (*person_filters.STATES, person_filters.ALIVE_STATE),
                "proofs": person_filters.PROOFS,
                "confidences": person_filters.CONFIDENCES,
                "documents": person_filters.DOCUMENTS,
            },
            "sort": sort,
            "descending": descending,
            "headers": headers,
            "rows": rows,
            "total": total,
        },
    )


def _role_labels(roles) -> str:
    return ", ".join(DocumentPerson.Role(role).label for role in roles)


def person(request, person_id):
    """Fiche d'une personne : identité, événements, parents, fratrie, unions et enfants,
    documents, sources. Nombre de requêtes SQL fixe (voir :func:`services.person_profile`,
    plus deux pour les documents)."""
    subject = get_object_or_404(Person, pk=person_id)
    profile = services.person_profile(subject)
    documents = [
        (entry.document, _role_labels(entry.roles))
        for entry in document_services.person_documents(subject)
    ]
    found = document_services.citation_documents(profile.citations)
    citations = [(citation, found.get(citation.pk)) for citation in profile.citations]
    return render(
        request,
        "core/person.html",
        {
            "profile": profile,
            "displays": displays(subject),
            "documents": documents,
            "citations": citations,
        },
    )


@dataclass(frozen=True)
class Fact:
    """Ce qu'un document prouve ou illustre : un événement, une union ou une personne."""

    event: Event | None
    persons: list[Person]  # le sujet, ou les partenaires connus de l'union
    is_union: bool
    page: int | None = None
    confidence: str = ""


def _fact(*, event=None, union=None, person=None, **details) -> Fact:
    if event is not None:
        union, person = event.union, event.person
    persons = [union.partner1, union.partner2] if union is not None else [person]
    return Fact(event, [p for p in persons if p is not None], union is not None, **details)


def _shows_source(document) -> bool:
    """La source du document dit-elle plus que son titre ?"""
    source = document.source
    return source is not None and bool(
        source.title != document.title or source.repository or source.call_number or source.url
    )


def document_page(request, document_id):
    """Page d'un document : visionneuse (image zoomable ou PDF intégré, ouvert à la page
    ``?page=``), métadonnées, transcription, personnes liées, ce qu'il prouve et illustre.
    Nombre de requêtes SQL fixe."""
    document = get_object_or_404(Document.objects.select_related("source"), pk=document_id)

    people: dict[int, tuple[Person, list[str]]] = {}
    for link in document_services.document_persons(document):
        people.setdefault(link.person_id, (link.person, []))[1].append(link.role)
    services.load_main_events(person for person, _ in people.values())

    proofs = []
    evidences = document_services.document_evidences(document)
    for evidence in evidences:
        citation = evidence.citation
        proofs.append(
            _fact(
                event=citation.event,
                union=citation.union,
                person=citation.person,
                page=evidence.page,
                confidence=(
                    "" if citation.confidence is None else citation.get_confidence_display()
                ),
            )
        )
    events, unions = document_services.document_illustrations(document)
    illustrations = [_fact(event=e) for e in events] + [_fact(union=u) for u in unions]

    file_url = reverse("core:document_file", args=[document.pk])
    page = None
    if document.is_pdf:
        page = _bounded_int(request.GET.get("page", ""), 1, DOCUMENT_MAX_PAGE)
    return render(
        request,
        "core/document.html",
        {
            "document": document,
            "file_url": file_url,
            "viewer_url": f"{file_url}#page={page}" if page else file_url,
            "page": page,
            "has_file": bool(document.file) and document.file.storage.exists(document.file.name),
            "people": [(person, _role_labels(roles)) for person, roles in people.values()],
            "proofs": proofs,
            "has_details": bool(document.description or _shows_source(document)),
            "unlinked": document_services.unlinked_citations(document, evidences),
            "illustrations": illustrations,
        },
    )


def _bounded_int(value: str, low: int, high: int) -> int | None:
    """Entier d'un paramètre de la page (``?degres=``, ``?ascendants=``…) ; None (défaut de
    l'API) s'il est absent, invalide ou hors de ``low``..``high`` : la page s'affiche
    quand même."""
    try:
        number = int(value)
    except ValueError:
        return None
    return number if low <= number <= high else None


def _setting(request, name: str, low: int, high: int) -> int | str:
    """Réglage d'un affichage lu dans l'adresse, pour un attribut ``data-*`` ; vide s'il est
    absent, invalide ou hors bornes."""
    value = _bounded_int(request.GET.get(name, ""), low, high)
    return "" if value is None else value


def _generations(request, name: str) -> int | str:
    return _setting(request, name, MIN_GENERATIONS, limits.MAX_GENERATIONS)


def _url_template(name: str) -> str:
    """URL d'une page par personne, avec ``{id}`` à la place de l'identifiant :
    « /personnes/{id}/ »."""
    sentinel = 987654321
    return reverse(name, args=[sentinel]).replace(str(sentinel), "{id}")


def _kinship_url_template() -> str:
    """URL de l'API du lien de parenté, avec ``{id}`` et ``{other}``."""
    first, second = 987654321, 123456789
    url = reverse("api-v1:kinship", args=[first, second])
    return url.replace(str(first), "{id}").replace(str(second), "{other}")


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
        "degrees": _setting(request, "degres", MIN_DEGREES, limits.MAX_DEGREES),
        "min_degrees": MIN_DEGREES,
        "max_degrees": limits.MAX_DEGREES,
        # Sans réglage, tout est demandé : le plus que l'API accepte.
        "all_degrees": limits.MAX_DEGREES,
        # Gabarits d'URL : le module remplace {id} par l'identifiant d'une personne.
        "person_url": _url_template("core:person"),
        "page_url": _url_template("core:network_person"),
        "whole_url": reverse("core:network"),
        "positions": reverse("api-v1:save_network_positions"),
        "positions_limit": MAX_BATCH,
        "kinship": _kinship_url_template(),
        "person_api": _url_template("api-v1:person"),
    }
    return render(request, "core/network.html", {"subject": subject, "mount": mount})


def tree(request, person_id=None):
    """Arbre classique centré sur une personne (``/arbre/<id>/?ascendants=N&descendants=N
    &fratrie=oui|non``), ou choix de la personne (``/arbre/``). ``?vue=eventail`` montre
    l'éventail des ancêtres, avec ``?generations=N`` (toutes par défaut) et
    ``?rayon=generation|naissance``.

    Comme pour le réseau, la page ne fournit que le cadre et le point de montage
    (attributs ``data-*`` : URL de l'API et des pages, personne, réglages) ; l'arbre est
    dessiné par le module ``static/js/arbre/``, qui ne lit que l'API. Un réglage absent ou
    invalide est ignoré (défaut de l'API ; fratrie montrée). Deux requêtes SQL (la
    personne centrale et ses événements principaux), aucune sans personne.
    """
    subject = None
    if person_id is not None:
        subject = get_object_or_404(Person.objects.with_main_events(), pk=person_id)
    siblings = TREE_SIBLINGS.get(request.GET.get("fratrie", ""), True)
    view = request.GET.get("vue", "")
    radius = request.GET.get("rayon", "")
    mount = {
        "radius": radius if radius in FAN_RADII else FAN_RADII[0],
        "view": view if view in TREE_VIEWS else TREE_VIEWS[0],
        "generations": _setting(
            request, "generations", FAN_MIN_GENERATIONS, limits.MAX_GENERATIONS
        ),
        # Sans réglage, tout est demandé : le plus que l'API accepte.
        "all_generations": limits.MAX_GENERATIONS,
        "api": _url_template("api-v1:tree"),
        "search": reverse("api-v1:search"),
        "person": subject.pk if subject else "",
        "ancestors": _generations(request, "ascendants"),
        "descendants": _generations(request, "descendants"),
        "siblings": "oui" if siblings else "non",
        "min_generations": MIN_GENERATIONS,
        "max_generations": limits.MAX_GENERATIONS,
        # Gabarits d'URL : le module remplace {id} par l'identifiant d'une personne.
        "person_url": _url_template("core:person"),
        "page_url": _url_template("core:tree_person"),
        "empty_url": reverse("core:tree"),
        "network_url": _url_template("core:network_person"),
        "timeline_url": _url_template("core:timeline_person"),
        "map_url": _url_template("core:map_person"),
        "kinship": _kinship_url_template(),
        "person_api": _url_template("api-v1:person"),
    }
    return render(request, "core/tree.html", {"subject": subject, "mount": mount})


def timeline(request, person_id=None):
    """Frise verticale centrée sur une personne, le temps de haut en bas (``/frise/<id>/
    ?ascendants=N&descendants=N&conjoints=oui|non``), ou choix de la personne (``/frise/``).

    Comme pour l'arbre, la page ne fournit que le cadre et le point de montage ; la frise
    est dessinée par le module ``static/js/frise/``, qui ne lit que l'API. Un réglage
    absent ou invalide est ignoré. Deux requêtes SQL, aucune sans personne.
    """
    subject = None
    if person_id is not None:
        subject = get_object_or_404(Person.objects.with_main_events(), pk=person_id)
    partners = TIMELINE_PARTNERS.get(request.GET.get("conjoints", ""), True)
    mount = {
        "api": _url_template("api-v1:timeline"),
        "search": reverse("api-v1:search"),
        "person": subject.pk if subject else "",
        "ancestors": _generations(request, "ascendants"),
        "descendants": _generations(request, "descendants"),
        "partners": "oui" if partners else "non",
        # Sans réglage, tout est demandé : le plus que l'API accepte.
        "all_generations": limits.MAX_GENERATIONS,
        "min_generations": MIN_GENERATIONS,
        "max_generations": limits.MAX_GENERATIONS,
        # Gabarits d'URL : le module remplace {id} par l'identifiant d'une personne.
        "person_url": _url_template("core:person"),
        "page_url": _url_template("core:timeline_person"),
        "empty_url": reverse("core:timeline"),
        "tree_url": _url_template("core:tree_person"),
        "network_url": _url_template("core:network_person"),
        "map_url": _url_template("core:map_person"),
        "kinship": _kinship_url_template(),
        "person_api": _url_template("api-v1:person"),
    }
    return render(request, "core/timeline.html", {"subject": subject, "mount": mount})


def _map_context(request, person_id, api_page: str, whole_page: str):
    """Contexte commun aux deux pages de la carte (lieux et migrations) : la personne
    centrale et le point de montage. Réglages invalides ignorés ; sans réglage,
    toutes les générations sont demandées ; deux requêtes SQL,
    aucune sans personne."""
    subject = None
    if person_id is not None:
        subject = get_object_or_404(Person.objects.with_main_events(), pk=person_id)
    branch = request.GET.get("branche", "")
    mount = {
        "api": reverse("api-v1:event_map"),
        "search": reverse("api-v1:search"),
        "person": subject.pk if subject else "",
        "branch": branch if branch in MAP_BRANCHES else "",
        "generations": _generations(request, "generations"),
        "min_generations": MIN_GENERATIONS,
        "max_generations": limits.MAX_GENERATIONS,
        "all_generations": limits.MAX_GENERATIONS,
        "tiles": MAP_TILES_URL,
        # Gabarits d'URL : le module remplace {id} par l'identifiant d'une personne.
        "person_url": _url_template("core:person"),
        "page_url": _url_template(api_page),
        "whole_url": reverse(whole_page),
    }
    return {"subject": subject, "mount": mount}


def event_map(request, person_id=None):
    """Carte des lieux : toute la base (``/carte/``) ou la lignée d'une personne
    (``/carte/<id>/?branche=ascendants|descendants&generations=N``).

    Comme pour les autres affichages, la page ne fournit que le cadre et le point de
    montage ; la carte est dessinée par le module ``static/js/carte/``, qui ne lit que
    l'API.
    """
    context = _map_context(request, person_id, "core:map_person", "core:map")
    # Le chemin de parenté cherche les lieux de toute la base : le plus que l'API accepte.
    context["mount"]["path_event_limit"] = limits.MAX_MAP_EVENTS
    context["mount"]["kinship"] = _kinship_url_template()
    context["mount"]["person_api"] = _url_template("api-v1:person")
    return render(request, "core/map.html", context)


def migrations(request, person_id=None):
    """Migrations (#19) : les déplacements de la famille et sa répartition à une année
    donnée (``?annee=``), pour toute la base (``/carte/migrations/``) ou la lignée d'une
    personne (``/carte/migrations/<id>/``, mêmes réglages que la carte des lieux).
    """
    context = _map_context(request, person_id, "core:migrations_person", "core:migrations")
    return render(request, "core/migrations.html", context)


@xframe_options_sameorigin  # la page du document l'affiche dans un cadre
def document_file(request, document_id):
    """Le fichier d'un document.

    C'est le seul chemin vers les fichiers : rien n'est servi depuis MEDIA_ROOT, pour
    qu'une future page de connexion les protège comme le reste.
    """
    document = get_object_or_404(Document, pk=document_id)
    extension = document.file.name.rsplit(".", 1)[-1]
    try:
        content = document.file.open("rb")
    except FileNotFoundError:
        raise Http404("Le fichier de ce document est introuvable.") from None
    return FileResponse(
        content,
        content_type=CONTENT_TYPES.get(extension, "application/octet-stream"),
        filename=f"{slugify(document.title) or 'document'}.{extension}",
    )


# Image montrée à la place d'une vignette qui manque (dans static/).
THUMBNAIL_FALLBACK = "img/document-sans-vignette.svg"


def document_thumbnail(request, document_id):
    """La vignette d'un document, ou une redirection vers l'image de repli (génération
    impossible, ou pas encore faite : ``manage.py generate_thumbnails``)."""
    document = get_object_or_404(Document, pk=document_id)
    try:
        content = document.file.storage.open(thumbnail_name(document.file.name), "rb")
    except FileNotFoundError:
        return redirect(static(THUMBNAIL_FALLBACK))
    return FileResponse(content, content_type=thumbnails.CONTENT_TYPE)
