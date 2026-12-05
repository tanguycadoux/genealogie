"""Conversion des objets du domaine vers les schémas du contrat (:mod:`apps.api.schemas`).

Aucune requête ici : les objets arrivent chargés par les services (événements principaux
préchargés). Les fonctions sont pures, ce qui permet de les tester sans vue.
"""

from apps.api import schemas
from apps.genealogy.dates import GenealogicalDate
from apps.genealogy.models import Event, Filiation, Person, Union
from apps.genealogy.services import CenteredTree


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


def event(value: Event | None) -> schemas.EventSummary | None:
    if value is None:
        return None
    place = value.place
    return schemas.EventSummary(
        kind=value.kind,
        date=date(value.date or None),
        place=schemas.Place(id=place.pk, name=place.name) if place else None,
    )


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


def union(value: Union) -> schemas.Union:
    return schemas.Union(
        id=value.pk,
        partners=(value.partner1_id, value.partner2_id),
        kind=value.kind,
        marriage=event(value.marriage),
    )


def filiation(value: Filiation) -> schemas.Filiation:
    return schemas.Filiation(child=value.child_id, union=value.union_id, kind=value.kind)


def tree(
    value: CenteredTree, ancestors: int, descendants: int, siblings: bool = False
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
        persons=persons,
        unions=[union(u) for _, u in sorted(value.unions.items())],
        filiations=[
            filiation(f) for f in sorted(value.filiations, key=lambda f: (f.union_id, f.child_id))
        ],
    )
