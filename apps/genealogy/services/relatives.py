"""Les proches directs d'une personne : parents, enfants, conjoints, frères et sœurs."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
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


class _Origins:
    """Les unions et les parents dont une personne est issue, et par quelles filiations."""

    def __init__(self, filiations: Iterable[Filiation]) -> None:
        self.parents: dict[int, Person] = {}
        self.kinds_by_union: dict[int, set[str]] = defaultdict(set)
        self.kinds_by_parent: dict[int, set[str]] = defaultdict(set)
        for f in filiations:
            self.kinds_by_union[f.union_id].add(f.kind)
            for parent in known_partners(f.union):
                self.parents[parent.pk] = parent
                self.kinds_by_parent[parent.pk].add(f.kind)


@dataclass
class _SiblingEvidence:
    """Ce qui relie un frère ou une sœur à la personne, réuni filiation par filiation."""

    sibling: Person
    parents: dict[int, Person] = field(default_factory=dict)
    unions: dict[int, Union] = field(default_factory=dict)
    bio_parents: set[int] = field(default_factory=set)
    same_bio_union: bool = False  # issus biologiquement de la même union
    known: bool = False  # au moins un chemin de nature connue

    def add(self, filiation: Filiation, origins: _Origins) -> None:
        """Ajoute ce que dit une filiation du frère ou de la sœur, par l'union et par
        chacun des parents qu'elle partage avec la personne."""
        union, kind = filiation.union, filiation.kind
        biological = Filiation.Kind.BIOLOGICAL
        if union.pk in origins.kinds_by_union:
            own_kinds = origins.kinds_by_union[union.pk]
            self.unions[union.pk] = union
            self.known |= _known_link(kind, own_kinds)
            self.same_bio_union |= kind == biological and biological in own_kinds
        for parent in known_partners(union):
            if parent.pk not in origins.parents:
                continue
            own_kinds = origins.kinds_by_parent[parent.pk]
            self.parents[parent.pk] = parent
            self.known |= _known_link(kind, own_kinds)
            if kind == biological and biological in own_kinds:
                self.bio_parents.add(parent.pk)

    def link(self) -> SiblingLink:
        if self.same_bio_union or len(self.bio_parents) >= 2:
            kind = SiblingKind.FULL
        elif self.bio_parents:
            kind = SiblingKind.HALF
        elif self.known:
            kind = SiblingKind.ADOPTIVE
        else:
            kind = SiblingKind.UNCERTAIN
        return SiblingLink(
            sibling=self.sibling,
            kind=kind,
            shared_parents=tuple(self.parents.values()),
            shared_unions=tuple(self.unions.values()),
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

    origins = _Origins(own)
    candidates = (
        Filiation.objects.filter(
            Q(union_id__in=origins.kinds_by_union) | filiations_as_partner(origins.parents)
        )
        .exclude(child=person)
        .select_related("child", "union__partner1", "union__partner2")
    )
    found: dict[int, _SiblingEvidence] = {}
    for f in candidates:
        found.setdefault(f.child_id, _SiblingEvidence(f.child)).add(f, origins)
    return [evidence.link() for evidence in found.values()]
