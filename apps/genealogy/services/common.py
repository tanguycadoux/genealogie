"""Ce que plusieurs services partagent : partenaires d'une union, chargement des
événements principaux et des lieux."""

from __future__ import annotations

from collections.abc import Iterable

from django.db.models import Prefetch, Q, prefetch_related_objects

from apps.genealogy.models import Citation, Event, Person, Place, Union, main_events_prefetch


def other_partner(union: Union, person_id: int) -> Person | None:
    return union.partner2 if union.partner1_id == person_id else union.partner1


def known_partners(union: Union) -> list[Person]:
    return [p for p in (union.partner1, union.partner2) if p is not None]


def filiations_as_partner(person_ids: Iterable[int]) -> Q:
    ids = list(person_ids)
    return Q(union__partner1_id__in=ids) | Q(union__partner2_id__in=ids)


def known_partner_ids(union: Union) -> list[int]:
    """Clés des partenaires connus, sans charger les personnes."""
    return [pk for pk in (union.partner1_id, union.partner2_id) if pk is not None]


def check_generations(generations: int | None) -> None:
    if generations is not None and generations < 0:
        raise ValueError("Le nombre de générations doit être positif ou nul.")


def load_main_events(people: Iterable[Person] = (), unions: Iterable[Union] = ()) -> None:
    """Précharge, sur des objets déjà en mémoire, les événements principaux des personnes
    (naissance, baptême, décès, inhumation) et le mariage des unions, avec leur lieu.

    Une requête par liste non vide : :attr:`Person.birth`, :attr:`Union.marriage`… ne font
    ensuite plus de requête. Utile après :func:`ancestors`, :func:`descendants`…, dont les
    personnes et les unions viennent de jointures.
    """
    people, unions = list(people), list(unions)
    if people:
        prefetch_related_objects(people, main_events_prefetch(Event.MAIN_PERSON_KINDS))
    if unions:
        prefetch_related_objects(unions, main_events_prefetch(Event.MAIN_UNION_KINDS))


def load_vital_events(people: Iterable[Person]) -> None:
    """Comme :func:`load_main_events` pour des personnes, avec en plus les citations de
    chaque événement et leur source (``event.citations.all()``). Trois requêtes, quel que
    soit le nombre de personnes."""
    citations = Prefetch(
        "citations", queryset=Citation.objects.select_related("source").order_by("pk")
    )
    events = (
        Event.objects.filter(kind__in=Event.MAIN_PERSON_KINDS)
        .select_related("place__parent__parent__parent")
        .prefetch_related(citations)
    )
    prefetch_related_objects(list(people), Prefetch("events", events, to_attr="_main_events"))


def load_place_hierarchies(loaded: Iterable[Place]) -> dict[int, Place]:
    """Tous les lieux de ``loaded`` et tous leurs lieux englobants, par clé, reliés entre
    eux : ``place.parent`` et ``place.hierarchy()`` ne font plus de requête.

    ``loaded`` vient d'un ``select_related`` sur quatre niveaux ; une requête de plus par
    tranche de quatre niveaux au-delà (aucune dans le cas courant : commune, département,
    région, pays). Une hiérarchie circulaire (données incohérentes) ne boucle pas.
    """
    places: dict[int, Place] = {}
    parent = Place._meta.get_field("parent")

    def collect(place: Place | None) -> None:
        while place is not None and place.pk not in places:
            places[place.pk] = place
            if not parent.is_cached(place):
                return
            place = place.parent

    for place in loaded:
        collect(place)
    missing = {p.parent_id for p in places.values() if p.parent_id and p.parent_id not in places}
    while missing:
        for place in Place.objects.filter(pk__in=missing).select_related("parent__parent__parent"):
            collect(place)
        missing = {
            p.parent_id for p in places.values() if p.parent_id and p.parent_id not in places
        }
    for place in places.values():
        if place.parent_id in places:
            place.parent = places[place.parent_id]
    return places
