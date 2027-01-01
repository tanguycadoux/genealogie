"""La fiche d'une personne, et les citations qui appuient une personne ou une union."""

from __future__ import annotations

from dataclasses import dataclass, field

from django.db.models import Prefetch, Q

from apps.genealogy.models import Citation, Event, EventParticipant, Filiation, Person, Union
from apps.genealogy.services.common import load_main_events, load_place_hierarchies, other_partner
from apps.genealogy.services.relatives import SiblingLink, siblings


def person_citations(person: Person) -> list[Citation]:
    """Les citations qui appuient une personne : celles qui la concernent directement et
    celles des événements dont elle est le sujet (naissance, décès…), par ordre de saisie.

    Les citations de ses unions (mariage…) n'en font pas partie : voir
    :func:`union_citations`. Source, événement et lieu de l'événement sont chargés dans la
    même requête : ``str(citation)`` n'en fait pas d'autre.
    """
    citations = list(
        Citation.objects.filter(Q(person=person) | Q(event__person=person)).select_related(
            "source", "event__place"
        )
    )
    for citation in citations:
        # Le sujet est la personne déjà en mémoire : inutile de la recharger.
        if citation.event_id:
            citation.event.person = person
        else:
            citation.person = person
    return citations


def union_citations(union: Union) -> list[Citation]:
    """Les citations qui appuient une union : celles qui la concernent directement et
    celles de ses événements (mariage, divorce…), par ordre de saisie.

    Comme :func:`person_citations`, en une requête.
    """
    citations = list(
        Citation.objects.filter(Q(union=union) | Q(event__union=union)).select_related(
            "source", "event__place"
        )
    )
    for citation in citations:
        if citation.event_id:
            citation.event.union = union
        else:
            citation.union = union
    return citations


@dataclass(frozen=True)
class ParentUnion:
    """Une union dont la personne est issue, et la nature de sa filiation vers elle.

    ``parents`` : les deux partenaires de l'union, dans l'ordre (``None`` : inconnu)."""

    union: Union
    kind: Filiation.Kind
    parents: tuple[Person | None, Person | None]


@dataclass
class UnionDetail:
    """Une union de la personne, vue depuis elle.

    - ``partner`` : l'autre partenaire (``None`` : inconnu) ;
    - ``events`` : les événements de l'union (mariage, divorce…), en ordre chronologique ;
    - ``children`` : les filiations des enfants issus de l'union (enfant chargé), du plus
      ancien au plus jeune (naissance ou baptême ; sans date connue, en dernier).
    """

    union: Union
    partner: Person | None
    events: list[Event] = field(default_factory=list)
    children: list[Filiation] = field(default_factory=list)


@dataclass
class PersonProfile:
    """Tout ce que montre la fiche d'une personne.

    - ``events`` : ses événements, en ordre chronologique (ceux dont la date est absente ou
      non interprétée en dernier). Pour ceux-ci et ceux des unions : lieu avec sa
      hiérarchie (``str(place)`` sans requête) et participants (avec leur personne) chargés ;
    - ``origins`` : les unions dont elle est issue, avec ses parents ;
    - ``siblings`` : sa fratrie (voir :func:`siblings`), de l'aîné au cadet ;
    - ``unions`` : ses unions, dans l'ordre de leur premier événement daté ;
    - ``citations`` : les citations qui l'appuient, elle, ses événements, ses unions et leurs
      événements (source chargée ; sujet désignant les objets ci-dessus), par ordre de saisie.

    La personne, ses unions et les personnes citées (parents, fratrie, partenaires,
    enfants, participants) ont leurs événements principaux préchargés : :attr:`Person.birth`,
    :attr:`Union.marriage`… ne font pas de requête.
    """

    person: Person
    events: list[Event] = field(default_factory=list)
    origins: list[ParentUnion] = field(default_factory=list)
    siblings: list[SiblingLink] = field(default_factory=list)
    unions: list[UnionDetail] = field(default_factory=list)
    citations: list[Citation] = field(default_factory=list)


def person_profile(person: Person) -> PersonProfile:
    """La fiche de ``person`` (voir :class:`PersonProfile`).

    Neuf requêtes au plus : filiations de la personne, fratrie (deux), unions, enfants,
    événements, participants, citations, événements principaux des personnes citées ;
    une de plus par tranche de quatre niveaux de lieux au-delà des quatre premiers. Le
    nombre ne dépend ni du nombre d'événements, ni de celui des unions, des enfants ou des
    citations.
    """
    profile = PersonProfile(person=person)
    related: dict[int, Person] = {}

    def keep(other: Person | None) -> Person | None:
        return None if other is None else related.setdefault(other.pk, other)

    own = Filiation.objects.filter(child=person).select_related(
        "union__partner1", "union__partner2"
    )
    for f in own:
        profile.origins.append(
            ParentUnion(
                union=f.union,
                kind=Filiation.Kind(f.kind),
                parents=(keep(f.union.partner1), keep(f.union.partner2)),
            )
        )
    for link in siblings(person):
        keep(link.sibling)
        profile.siblings.append(link)

    unions = {
        u.pk: UnionDetail(union=u, partner=keep(other_partner(u, person.pk)))
        for u in Union.objects.filter(Q(partner1=person) | Q(partner2=person)).select_related(
            "partner1", "partner2"
        )
    }
    if unions:
        for f in Filiation.objects.filter(union_id__in=list(unions)).select_related("child"):
            f.child = keep(f.child)
            f.union = unions[f.union_id].union
            unions[f.union_id].children.append(f)

    events = list(
        Event.objects.filter(Q(person=person) | Q(union_id__in=list(unions)))
        .select_related("place__parent__parent__parent")
        .prefetch_related(
            Prefetch("participants", queryset=EventParticipant.objects.select_related("person"))
        )
    )
    places = load_place_hierarchies(e.place for e in events if e.place is not None)
    for event in events:
        if event.place_id:
            event.place = places[event.place_id]
        for participant in event.participants.all():
            participant.person = keep(participant.person)
        if event.person_id:
            event.person = person
            profile.events.append(event)
        else:
            event.union = unions[event.union_id].union
            unions[event.union_id].events.append(event)

    # Événements principaux de la personne et de ses unions, tirés de ceux déjà chargés
    # (même ordre que main_events_prefetch) : person.birth… ne font pas de requête.
    person._main_events = [e for e in profile.events if e.kind in Event.MAIN_PERSON_KINDS]
    for detail in unions.values():
        detail.union._main_events = [e for e in detail.events if e.kind in Event.MAIN_UNION_KINDS]

    profile.citations = _profile_citations(person, profile.events, unions)

    load_main_events(related.values())
    for detail in unions.values():
        detail.children.sort(key=lambda f: _birth_order(f.child))
    profile.siblings.sort(key=lambda link: _birth_order(link.sibling))
    profile.unions = sorted(unions.values(), key=_union_order)
    return profile


def _profile_citations(
    person: Person, events: list[Event], unions: dict[int, UnionDetail]
) -> list[Citation]:
    """Citations de la personne, de ses événements, de ses unions et de leurs événements,
    en une requête ; leur sujet désigne les objets déjà chargés."""
    union_ids = list(unions)
    events_by_id = {e.pk: e for e in events}
    events_by_id.update({e.pk: e for d in unions.values() for e in d.events})
    citations = list(
        Citation.objects.filter(
            Q(person=person)
            | Q(event__person=person)
            | Q(union_id__in=union_ids)
            | Q(event__union_id__in=union_ids)
        ).select_related("source")
    )
    for citation in citations:
        if citation.event_id:
            citation.event = events_by_id[citation.event_id]
        elif citation.person_id:
            citation.person = person
        else:
            citation.union = unions[citation.union_id].union
    return citations


def _birth_order(person: Person) -> tuple:
    """Clé de tri par naissance (ou baptême) : les dates inconnues en dernier."""
    event = person.birth or person.baptism
    sort = event.date_sort if event is not None else None
    return (sort is None, sort or 0, person.pk)


def _union_order(detail: UnionDetail) -> tuple:
    """Clé de tri d'une union : son premier événement daté, les autres en dernier."""
    sort = next((e.date_sort for e in detail.events if e.date_sort is not None), None)
    return (sort is None, sort or 0, detail.union.pk)
