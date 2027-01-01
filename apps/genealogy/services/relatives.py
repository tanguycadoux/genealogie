"""Les proches directs d'une personne : parents, enfants, conjoints, frères et sœurs."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from django.db.models import Q

from apps.genealogy.models import Filiation, Person, Union
from apps.genealogy.services.common import filiations_as_partner, known_partners, other_partner


@dataclass(frozen=True)
class ParentLink:
    """Un parent connu d'une personne, et l'union par laquelle il l'est."""

    parent: Person
    union: Union
    kind: Filiation.Kind  # type de la filiation de l'enfant vers cette union


@dataclass(frozen=True)
class ChildLink:
    """Un enfant d'une personne, l'union dont il est issu et l'autre parent."""

    child: Person
    union: Union
    kind: Filiation.Kind
    other_parent: Person | None  # None : autre parent inconnu


@dataclass(frozen=True)
class PartnerLink:
    """Une union d'une personne et le partenaire qu'elle y a."""

    partner: Person | None  # None : partenaire inconnu
    union: Union


class SiblingKind(StrEnum):
    """Nature d'un lien de fratrie."""

    FULL = "full"  # germain : mêmes deux parents, par filiation biologique
    HALF = "half"  # demi : un seul parent biologique en commun
    # Le lien passe par une filiation dont on sait qu'elle n'est pas biologique
    # (adoptive, d'accueil, autre) : frère ou sœur adoptif, d'accueil…
    ADOPTIVE = "adoptive"
    # Le lien ne passe que par des filiations de nature inconnue : on ne peut
    # dire ni s'il est biologique, ni s'il est adoptif.
    UNCERTAIN = "uncertain"


@dataclass(frozen=True)
class SiblingLink:
    """Un frère ou une sœur d'une personne."""

    sibling: Person
    kind: SiblingKind
    shared_parents: tuple[Person, ...]  # parents connus en commun, tous liens confondus
    shared_unions: tuple[Union, ...]  # unions dont tous deux sont issus


def parents(person: Person) -> list[ParentLink]:
    """Parents connus de ``person``, union par union (une requête).

    Un enfant adopté a par exemple deux parents biologiques et deux parents
    adoptifs, distingués par ``kind``. Un parent inconnu n'apparaît pas.
    """
    filiations = Filiation.objects.filter(child=person).select_related(
        "union__partner1", "union__partner2"
    )
    return [
        ParentLink(parent=parent, union=f.union, kind=Filiation.Kind(f.kind))
        for f in filiations
        for parent in known_partners(f.union)
    ]


def children(person: Person) -> list[ChildLink]:
    """Enfants de ``person``, avec l'union dont ils sont issus (une requête)."""
    filiations = Filiation.objects.filter(filiations_as_partner([person.pk])).select_related(
        "child", "union__partner1", "union__partner2"
    )
    return [
        ChildLink(
            child=f.child,
            union=f.union,
            kind=Filiation.Kind(f.kind),
            other_parent=other_partner(f.union, person.pk),
        )
        for f in filiations
    ]


def partners(person: Person) -> list[PartnerLink]:
    """Unions de ``person`` et partenaire dans chacune (une requête).

    Une union au partenaire inconnu est rendue avec ``partner=None`` : elle peut
    avoir des enfants.
    """
    unions = Union.objects.filter(Q(partner1=person) | Q(partner2=person)).select_related(
        "partner1", "partner2"
    )
    return [PartnerLink(partner=other_partner(u, person.pk), union=u) for u in unions]


def unions_of(people: Iterable[Person]) -> list[Union]:
    """Toutes les unions où l'une de ``people`` est partenaire, partenaires chargés (une
    requête, quel que soit le nombre de personnes). Chaque union n'apparaît qu'une fois."""
    ids = [p.pk for p in people]
    if not ids:
        return []
    return list(
        Union.objects.filter(Q(partner1_id__in=ids) | Q(partner2_id__in=ids)).select_related(
            "partner1", "partner2"
        )
    )


_KNOWN_NON_BIOLOGICAL = frozenset(
    {Filiation.Kind.ADOPTED, Filiation.Kind.FOSTER, Filiation.Kind.OTHER}
)


def _known_link(kind: str, own_kinds: set[str]) -> bool:
    """Vrai si l'on connaît la nature d'un chemin de fratrie.

    Le chemin relie une filiation de l'autre enfant (``kind``) à l'une de celles
    de la personne (``own_kinds``) par une union ou un parent commun. Sa nature
    est connue si l'un des deux côtés est sûrement non biologique, ou si aucun
    des deux n'est de nature inconnue.
    """
    unknown = Filiation.Kind.UNKNOWN
    return any(
        kind in _KNOWN_NON_BIOLOGICAL
        or own in _KNOWN_NON_BIOLOGICAL
        or (kind != unknown and own != unknown)
        for own in own_kinds
    )


def siblings(person: Person) -> list[SiblingLink]:
    """Frères et sœurs de ``person`` : germains, demi-, adoptifs ou incertains (deux requêtes).

    Deux personnes sont frères ou sœurs si elles sont issues d'une même union ou
    ont un parent connu en commun. Le lien est :

    - **germain** s'ils sont issus biologiquement de la même union, ou ont
      biologiquement les mêmes deux parents connus (même à travers deux unions) ;
    - **demi** s'ils ont biologiquement un seul parent connu en commun ;
    - **adoptif** sinon, si le lien passe par une filiation qu'on sait non
      biologique (adoptive, d'accueil, autre) ;
    - **incertain** si le lien ne passe que par des filiations de nature
      inconnue d'un côté ou de l'autre : il peut être biologique comme adoptif.

    Les enfants d'un beau-parent, sans parent commun, ne sont pas des frères et
    sœurs.
    """
    own = list(
        Filiation.objects.filter(child=person).select_related("union__partner1", "union__partner2")
    )
    if not own:
        return []

    union_ids = {f.union_id for f in own}
    parent_by_id = {p.pk: p for f in own for p in known_partners(f.union)}
    # Parents et unions par lesquels la personne descend biologiquement.
    bio_parent_ids = {
        p.pk for f in own if f.kind == Filiation.Kind.BIOLOGICAL for p in known_partners(f.union)
    }
    bio_union_ids = {f.union_id for f in own if f.kind == Filiation.Kind.BIOLOGICAL}
    # Natures des filiations de la personne, par union et par parent.
    own_kinds_by_union: dict[int, set[str]] = {}
    own_kinds_by_parent: dict[int, set[str]] = {}
    for f in own:
        own_kinds_by_union.setdefault(f.union_id, set()).add(f.kind)
        for p in known_partners(f.union):
            own_kinds_by_parent.setdefault(p.pk, set()).add(f.kind)

    candidates = (
        Filiation.objects.filter(Q(union_id__in=union_ids) | filiations_as_partner(parent_by_id))
        .exclude(child=person)
        .select_related("child", "union__partner1", "union__partner2")
    )

    found: dict[int, dict] = {}
    for f in candidates:
        entry = found.setdefault(
            f.child_id,
            {
                "person": f.child,
                "parents": {},
                "bio_parents": set(),
                "unions": {},
                "full": False,
                "known": False,  # au moins un chemin de nature connue
            },
        )
        biological = f.kind == Filiation.Kind.BIOLOGICAL
        if f.union_id in union_ids:
            entry["unions"][f.union_id] = f.union
            entry["known"] |= _known_link(f.kind, own_kinds_by_union[f.union_id])
            if biological and f.union_id in bio_union_ids:
                entry["full"] = True
        for parent in known_partners(f.union):
            if parent.pk in parent_by_id:
                entry["parents"][parent.pk] = parent
                entry["known"] |= _known_link(f.kind, own_kinds_by_parent[parent.pk])
                if biological and parent.pk in bio_parent_ids:
                    entry["bio_parents"].add(parent.pk)

    result = []
    for entry in found.values():
        if entry["full"] or len(entry["bio_parents"]) >= 2:
            kind = SiblingKind.FULL
        elif entry["bio_parents"]:
            kind = SiblingKind.HALF
        elif entry["known"]:
            kind = SiblingKind.ADOPTIVE
        else:
            kind = SiblingKind.UNCERTAIN
        result.append(
            SiblingLink(
                sibling=entry["person"],
                kind=kind,
                shared_parents=tuple(entry["parents"].values()),
                shared_unions=tuple(entry["unions"].values()),
            )
        )
    return result
