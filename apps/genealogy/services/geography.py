"""La carte : les événements localisés, leurs lieux et leurs personnes."""

from __future__ import annotations

from dataclasses import dataclass, field

from django.db.models import Prefetch, Q

from apps.genealogy.models import Event, EventParticipant, Filiation, Person, Place, Union
from apps.genealogy.services.common import (
    check_generations,
    known_partners,
    load_main_events,
    load_place_hierarchies,
)
from apps.genealogy.services.lineage import ancestors, descendants


@dataclass
class EventMap:
    """Les événements placés sur la carte, avec leurs lieux, personnes et unions.

    - ``events`` : les événements localisables, en ordre chronologique (comme
      :class:`Timeline`). Sujet (personne, ou union et ses partenaires), lieu et
      participants (avec leur personne) sont chargés : les lire ne fait pas de requête ;
    - ``located_at`` : pour chaque événement de ``events`` (par clé), le lieu qui le place
      sur la carte : son propre lieu s'il a des coordonnées, sinon le lieu englobant le
      plus proche qui en a (la commune sans coordonnées se rabat sur son département…) ;
    - ``places`` : ces lieux-là, par clé, hiérarchie chargée (``str(place)`` sans requête) ;
    - ``people`` : les personnes référencées (sujets, partenaires connus des unions sujets,
      participants), événements principaux préchargés ;
    - ``unions`` : les unions sujets d'un événement, mariage préchargé ;
    - ``filiations`` : les rattachements des personnes dont la naissance ou le baptême est
      sur la carte, union et partenaires chargés ; les parents connus sont dans ``people`` ;
    - ``without_place`` : événements du périmètre sans lieu (comptés, pas sur la carte) ;
    - ``without_coordinates`` : événements examinés dont ni le lieu ni aucun lieu
      englobant n'a de coordonnées (comptés, pas sur la carte) ;
    - ``truncated`` : vrai si la limite d'événements a été atteinte : les plus récents
      (dans l'ordre chronologique) n'ont pas été examinés.
    """

    events: list[Event] = field(default_factory=list)
    located_at: dict[int, Place] = field(default_factory=dict)
    places: dict[int, Place] = field(default_factory=dict)
    people: dict[int, Person] = field(default_factory=dict)
    unions: dict[int, Union] = field(default_factory=dict)
    filiations: list[Filiation] = field(default_factory=list)
    without_place: int = 0
    without_coordinates: int = 0
    truncated: bool = False


def event_map(
    person: Person | None = None,
    *,
    ancestors_generations: int = 0,
    descendants_generations: int = 0,
    limit: int | None = None,
) -> EventMap:
    """Les événements localisables, pour la carte (voir :class:`EventMap`).

    Sans ``person``, tous les événements de la base. Avec ``person``, ceux de sa lignée :
    la personne, ses ascendants sur ``ancestors_generations`` générations et ses
    descendants sur ``descendants_generations`` ; un événement en fait partie si son sujet
    est une personne de la lignée ou une union dont l'un des partenaires en est (le
    mariage d'un descendant avec son conjoint, par exemple). Les événements personnels des
    conjoints hors lignée n'en font pas partie.

    ``limit`` : nombre d'événements avec un lieu examinés au plus, dans l'ordre
    chronologique (``None`` : tous).

    Requêtes : six au plus (événements, participants, filiations, décompte des événements sans lieu,
    événements principaux des personnes et des unions), plus une par tranche de quatre
    niveaux de lieux au-delà des quatre premiers ; avec ``person``, celles
    d':func:`ancestors` et de :func:`descendants` en plus. Le nombre ne dépend ni du
    nombre de personnes, ni de celui des événements ou des lieux.
    """
    check_generations(ancestors_generations)
    check_generations(descendants_generations)
    if limit is not None and limit < 0:
        raise ValueError("La limite doit être positive ou nulle.")
    scope = Q()
    if person is not None:
        lineage = {person.pk}
        lineage.update(ancestors(person, ancestors_generations).nodes)
        lineage.update(descendants(person, descendants_generations).nodes)
        scope = (
            Q(person_id__in=lineage)
            | Q(union__partner1_id__in=lineage)
            | Q(union__partner2_id__in=lineage)
        )

    result = EventMap(without_place=Event.objects.filter(scope, place__isnull=True).count())
    events = (
        Event.objects.filter(scope, place__isnull=False)
        .select_related(
            "person", "union__partner1", "union__partner2", "place__parent__parent__parent"
        )
        .prefetch_related(
            Prefetch("participants", queryset=EventParticipant.objects.select_related("person"))
        )
    )
    if limit is not None:
        events = list(events[: limit + 1])
        result.truncated = len(events) > limit
        events = events[:limit]
    else:
        events = list(events)

    places = load_place_hierarchies(event.place for event in events)
    for event in events:
        event.place = places[event.place_id]
        located_at = next((p for p in event.place.hierarchy() if p.has_coordinates), None)
        if located_at is None:
            result.without_coordinates += 1
            continue
        result.events.append(event)
        result.located_at[event.pk] = located_at
        result.places.setdefault(located_at.pk, located_at)
        _gather_subjects(event, result.people, result.unions)

    result.filiations = _birth_filiations(result.events, result.people)
    load_main_events(result.people.values(), result.unions.values())
    return result


def _gather_subjects(event: Event, people: dict[int, Person], unions: dict[int, Union]) -> None:
    """Range le sujet de ``event`` et ses participants dans ``people`` et ``unions``, sans
    doublon : un même objet par clé, que l'événement désigne ensuite."""
    if event.person_id:
        event.person = people.setdefault(event.person_id, event.person)
    if event.union_id:
        event.union = unions.setdefault(event.union_id, event.union)
        for partner in known_partners(event.union):
            people.setdefault(partner.pk, partner)
    for participant in event.participants.all():
        participant.person = people.setdefault(participant.person_id, participant.person)


def _birth_filiations(events: list[Event], people: dict[int, Person]) -> list[Filiation]:
    """Les filiations des personnes nées (ou baptisées) sur la carte, en une requête ;
    leurs parents connus sont ajoutés à ``people``."""
    born = {e.person_id for e in events if e.kind in (Event.Kind.BIRTH, Event.Kind.BAPTISM)}
    born.discard(None)
    if not born:
        return []
    filiations = list(
        Filiation.objects.filter(child_id__in=born)
        .select_related("union__partner1", "union__partner2")
        .order_by("child_id", "union_id")
    )
    for filiation in filiations:
        for partner in known_partners(filiation.union):
            people.setdefault(partner.pk, partner)
    return filiations
