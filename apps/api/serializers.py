"""Conversion des objets du domaine vers les schémas du contrat (:mod:`apps.api.schemas`).

Aucune requête ici : les objets arrivent chargés par les services (événements principaux
préchargés). Les fonctions sont pures, ce qui permet de les tester sans vue.
"""

from apps.api import schemas
from apps.genealogy.dates import GenealogicalDate
from apps.genealogy.models import Event, Filiation, Person, Place, Union
from apps.genealogy.services import CenteredTree, EventMap, Kinship, Network, Timeline
from apps.layouts.models import NetworkPosition
from apps.layouts.services import SaveResult


def date(value: GenealogicalDate | None) -> schemas.Date | None:
    if value is None:
        return None
    return schemas.Date(
        text=value.format(),
        gedcom=value.to_gedcom(),
        interpreted=value.is_interpreted,
        qualifier=value.qualifier.value,
        precision=value.precision.value if value.precision else None,
        min=value.min_date.isoformat() if value.min_date else None,
        max=value.max_date.isoformat() if value.max_date else None,
        sort=value.sort_key,
    )


def event_fields(value: Event) -> dict:
    """Champs du résumé d'un événement : type, date et lieu (réduit à son nom)."""
    place = value.place
    return {
        "kind": value.kind,
        "date": date(value.date or None),
        "place": schemas.Place(id=place.pk, name=place.name) if place else None,
    }


def event(value: Event | None) -> schemas.EventSummary | None:
    if value is None:
        return None
    return schemas.EventSummary(**event_fields(value))


def detailed_event_fields(value: Event) -> dict:
    """Champs d'un événement de la frise ou de la carte : résumé, identifiant, précision."""
    return {**event_fields(value), "id": value.pk, "description": value.description}


def person_fields(person: Person) -> dict:
    """Champs du résumé d'une personne : naissance (ou baptême), décès (ou inhumation)."""
    return {
        "id": person.pk,
        "surname": person.surname,
        "given_names": person.given_names,
        "display_name": str(person),
        "sex": person.sex,
        "birth": event(person.birth or person.baptism),
        "death": event(person.death or person.burial),
    }


def person(value: Person) -> schemas.PersonSummary:
    return schemas.PersonSummary(**person_fields(value))


def union_fields(value: Union) -> dict:
    return {
        "id": value.pk,
        "partners": (value.partner1_id, value.partner2_id),
        "kind": value.kind,
        "marriage": event(value.marriage),
    }


def union(value: Union) -> schemas.Union:
    return schemas.Union(**union_fields(value))


def filiation(value: Filiation) -> schemas.Filiation:
    return schemas.Filiation(child=value.child_id, union=value.union_id, kind=value.kind)


def tree(
    value: CenteredTree,
    ancestors: int,
    descendants: int,
    siblings: bool = False,
    known: tuple[int, int] | None = None,
) -> schemas.Tree:
    """L'arbre centré, avec la convention des générations du contrat : positives vers les
    ascendants, négatives vers les descendants (voir :class:`schemas.TreePerson`)."""
    generations: dict[int, set[int]] = {}
    implex: set[int] = set()
    for sign, side in ((1, value.ancestors), (-1, value.descendants)):
        for pk, node in side.nodes.items():
            generations.setdefault(pk, set()).update(sign * g for g in node.generations)
            if node.is_implex:
                implex.add(pk)
    for pk in value.siblings:
        generations.setdefault(pk, set()).add(0)

    persons = [
        schemas.TreePerson(
            **person_fields(p),
            generations=sorted(generations.get(pk, ())),
            sibling=value.siblings.get(pk),
            implex=pk in implex,
        )
        for pk, p in sorted(value.people.items())
    ]
    return schemas.Tree(
        root=value.root.pk,
        ancestors=ancestors,
        descendants=descendants,
        siblings=siblings,
        depth=depth(known),
        persons=persons,
        unions=[union(u) for _, u in sorted(value.unions.items())],
        filiations=[
            filiation(f) for f in sorted(value.filiations, key=lambda f: (f.union_id, f.child_id))
        ],
    )


def depth(known: tuple[int, int] | None) -> schemas.Depth | None:
    """Générations connues (ascendants, descendants) ; None si elles n'ont pas été demandées."""
    if known is None:
        return None
    return schemas.Depth(ancestors=known[0], descendants=known[1])


def _span(events: list[Event]) -> schemas.TimeSpan:
    """Plus petite et plus grande borne connues des dates de ``events``, et nombre
    d'événements sans date utilisable (absente ou non interprétée)."""
    bounds = []
    undated = 0
    for e in events:
        value = e.date or None
        if value is None or not value.is_interpreted:
            undated += 1
            continue
        bounds += [d for d in (value.min_date, value.max_date) if d is not None]
    return schemas.TimeSpan(
        start=min(bounds).isoformat() if bounds else None,
        end=max(bounds).isoformat() if bounds else None,
        undated=undated,
    )


def timeline(
    value: Timeline,
    ancestors: int,
    descendants: int,
    partner_events: bool,
    known: tuple[int, int] | None = None,
) -> schemas.Timeline:
    """La frise, avec la convention des générations de l'arbre : 0 pour la personne
    centrale, +1 pour ses parents, −1 pour ses enfants… (voir
    :class:`schemas.TimelinePerson`)."""
    tree = value.tree
    generations: dict[int, set[int]] = {}
    implex: set[int] = set()
    for sign, side in ((1, tree.ancestors), (-1, tree.descendants)):
        for pk, node in side.nodes.items():
            generations.setdefault(pk, set()).update(sign * g for g in node.generations)
            if node.is_implex:
                implex.add(pk)
    persons = [
        schemas.TimelinePerson(
            **person_fields(p),
            generations=sorted(generations.get(pk, ())),
            implex=pk in implex,
            events=[schemas.Event(**detailed_event_fields(e)) for e in value.person_events[pk]],
        )
        for pk, p in sorted(tree.people.items())
    ]
    unions = [
        schemas.TimelineUnion(
            **union_fields(u),
            events=[schemas.Event(**detailed_event_fields(e)) for e in value.union_events[pk]],
        )
        for pk, u in sorted(tree.unions.items())
    ]
    every_event = [
        e
        for events in (*value.person_events.values(), *value.union_events.values())
        for e in events
    ]
    return schemas.Timeline(
        root=tree.root.pk,
        ancestors=ancestors,
        descendants=descendants,
        partner_events=partner_events,
        depth=depth(known),
        span=_span(every_event),
        persons=persons,
        unions=unions,
        filiations=[
            filiation(f) for f in sorted(tree.filiations, key=lambda f: (f.union_id, f.child_id))
        ],
    )


def map_place(value: Place) -> schemas.MapPlace:
    """Un lieu localisé ; sa hiérarchie doit être chargée (voir :func:`services.event_map`)."""
    return schemas.MapPlace(
        id=value.pk,
        name=value.name,
        full_name=str(value),
        kind=value.kind or None,
        latitude=float(value.latitude),
        longitude=float(value.longitude),
        coordinates_source=value.coordinates_source,
    )


def map_event(value: Event, located_at: Place) -> schemas.MapEvent:
    return schemas.MapEvent(
        **detailed_event_fields(value),
        person=value.person_id,
        union=value.union_id,
        participants=[
            schemas.Participant(person=p.person_id, role=p.role, description=p.description)
            for p in value.participants.all()
        ],
        located_at=located_at.pk,
        approximate=located_at.pk != value.place_id,
    )


def event_map(value: EventMap, applied: schemas.MapFilter | None, limit: int) -> schemas.Map:
    events = [map_event(e, value.located_at[e.pk]) for e in value.events]
    return schemas.Map(
        filter=applied,
        places=[map_place(p) for _, p in sorted(value.places.items())],
        events=events,
        persons=[person(p) for _, p in sorted(value.people.items())],
        unions=[union(u) for _, u in sorted(value.unions.items())],
        filiations=[
            schemas.MapFiliation(
                child=f.child_id,
                union=f.union_id,
                kind=f.kind,
                parents=[p for p in (f.union.partner1_id, f.union.partner2_id) if p],
            )
            for f in value.filiations
        ],
        summary=schemas.MapSummary(
            located=len(events),
            approximate=sum(e.approximate for e in events),
            without_place=value.without_place,
            without_coordinates=value.without_coordinates,
            limit=limit,
            truncated=value.truncated,
        ),
    )


def network_position(value: NetworkPosition | None) -> schemas.NetworkPosition | None:
    if value is None:
        return None
    return schemas.NetworkPosition(x=value.x, y=value.y)


def network(
    value: Network,
    degrees: int | None,
    limit: int,
    positions: dict[int, NetworkPosition] | None = None,
    known: int | None = None,
) -> schemas.Network:
    """Le graphe en réseau ; ``degrees`` : ``None`` pour toute la base ; ``positions`` :
    les places enregistrées, par identifiant de personne."""
    positions = positions or {}
    return schemas.Network(
        root=value.root.pk if value.root else None,
        degrees=degrees,
        depth=known,
        limit=limit,
        truncated=value.truncated,
        persons=[
            schemas.NetworkPerson(
                **person_fields(p),
                degree=value.degrees.get(pk),
                expandable=pk in value.expandable,
                position=network_position(positions.get(pk)),
            )
            for pk, p in sorted(value.people.items())
        ],
        unions=[union(u) for _, u in sorted(value.unions.items())],
        filiations=[
            filiation(f) for f in sorted(value.filiations, key=lambda f: (f.union_id, f.child_id))
        ],
    )


def kinship(value: Kinship) -> schemas.Kinship:
    return schemas.Kinship(
        person=value.person.pk,
        other=value.other.pk,
        kind=value.kind,
        sentence=value.sentence,
        links=[
            schemas.KinshipLink(kind=k.kind, label=k.label, ancestors=list(k.ancestors))
            for k in value.links
        ],
        chain=[
            schemas.KinshipStep(persons=[p.pk for p in s.people], relation=s.relation)
            for s in value.chain
        ],
        persons=[person(p) for _, p in sorted(value.people.items())],
        unions=[union(u) for _, u in sorted(value.unions.items())],
        filiations=[
            filiation(f) for f in sorted(value.filiations, key=lambda f: (f.union_id, f.child_id))
        ],
    )


def positions_saved(value: SaveResult) -> schemas.PositionsSaved:
    return schemas.PositionsSaved(saved=value.saved, unknown=value.unknown)
