"""Requêtes de parenté : la porte d'entrée pour lire l'arbre.

Les autres applications (pages, API, import…) passent par ces fonctions au lieu
d'écrire leurs propres requêtes ORM sur les unions et les filiations : si la
façon de stocker les liens familiaux change, seul ce module change (voir
docs/architecture.md).

Les fonctions ne renvoient que des données : objets du modèle et dataclasses
qui les regroupent, jamais de HTML ni de JSON.

Nombre de requêtes SQL :

- :func:`parents`, :func:`children`, :func:`partners` : une requête ;
- :func:`siblings` : deux requêtes ;
- :func:`unions_of` : une requête, quel que soit le nombre de personnes ;
- :func:`ancestors` : une requête par génération parcourue ;
- :func:`descendants` : deux requêtes par génération parcourue ;
- :func:`centered_tree` : celles d'``ancestors`` et de ``descendants``, plus trois ;
- :func:`load_main_events` : une requête par liste non vide ;
- :func:`load_vital_events` : trois requêtes ;
- :func:`person_timeline` : celles de ``centered_tree``, plus deux ;
- :func:`event_map` : cinq sans personne ; avec une personne, celles d'``ancestors`` et de
  ``descendants`` en plus ; une de plus par tranche de quatre niveaux de lieux au-delà
  des quatre premiers (commune, département, région, pays) ;
- :func:`network` : trois par degré parcouru, plus cinq ; cinq pour toute la base ;
- :func:`person_citations`, :func:`union_citations` : une requête ;
- :func:`kinship_between` : sept au plus, quelle que soit la longueur du chemin ;
- :func:`person_profile` : neuf au plus, quel que soit le nombre d'événements, d'unions,
  d'enfants, de frères et sœurs ou de citations (plus une par tranche de quatre niveaux
  de lieux au-delà des quatre premiers).

Rappel du modèle : un enfant est rattaché par une filiation (biologique,
adoptive…) à une union, qui réunit jusqu'à deux partenaires, chacun pouvant être
inconnu (``None``).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum

from django.db.models import Prefetch, Q, prefetch_related_objects

from apps.genealogy import kinship_names
from apps.genealogy.kinship import Graph, Hop, HopType
from apps.genealogy.models import (
    Citation,
    Event,
    EventParticipant,
    Filiation,
    Person,
    Place,
    Union,
    main_events_prefetch,
)

# Liens simples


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


def _other_partner(union: Union, person_id: int) -> Person | None:
    return union.partner2 if union.partner1_id == person_id else union.partner1


def _partners_of(union: Union) -> list[Person]:
    return [p for p in (union.partner1, union.partner2) if p is not None]


def _filiations_as_partner(person_ids: Iterable[int]) -> Q:
    ids = list(person_ids)
    return Q(union__partner1_id__in=ids) | Q(union__partner2_id__in=ids)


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
        for parent in _partners_of(f.union)
    ]


def children(person: Person) -> list[ChildLink]:
    """Enfants de ``person``, avec l'union dont ils sont issus (une requête)."""
    filiations = Filiation.objects.filter(_filiations_as_partner([person.pk])).select_related(
        "child", "union__partner1", "union__partner2"
    )
    return [
        ChildLink(
            child=f.child,
            union=f.union,
            kind=Filiation.Kind(f.kind),
            other_parent=_other_partner(f.union, person.pk),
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
    return [PartnerLink(partner=_other_partner(u, person.pk), union=u) for u in unions]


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
    parent_by_id = {p.pk: p for f in own for p in _partners_of(f.union)}
    # Parents et unions par lesquels la personne descend biologiquement.
    bio_parent_ids = {
        p.pk for f in own if f.kind == Filiation.Kind.BIOLOGICAL for p in _partners_of(f.union)
    }
    bio_union_ids = {f.union_id for f in own if f.kind == Filiation.Kind.BIOLOGICAL}
    # Natures des filiations de la personne, par union et par parent.
    own_kinds_by_union: dict[int, set[str]] = {}
    own_kinds_by_parent: dict[int, set[str]] = {}
    for f in own:
        own_kinds_by_union.setdefault(f.union_id, set()).add(f.kind)
        for p in _partners_of(f.union):
            own_kinds_by_parent.setdefault(p.pk, set()).add(f.kind)

    candidates = (
        Filiation.objects.filter(Q(union_id__in=union_ids) | _filiations_as_partner(parent_by_id))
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
        for parent in _partners_of(f.union):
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


# Ascendants et descendants


@dataclass(frozen=True)
class TreeNode:
    """Une personne de l'arbre et les générations où elle apparaît.

    ``generations`` : distances à la personne centrale (0 pour elle, 1 pour ses
    parents ou ses enfants…), triées. Une personne atteinte par plusieurs
    chemins (implexe) n'apparaît qu'une fois ; ``paths`` compte ces chemins.
    """

    person: Person
    generations: tuple[int, ...]
    paths: int

    @property
    def generation(self) -> int:
        """Génération la plus proche de la personne centrale."""
        return self.generations[0]

    @property
    def is_implex(self) -> bool:
        """Vrai si la personne est atteinte par plusieurs chemins."""
        return self.paths > 1


@dataclass
class FamilyTree:
    """Ascendants ou descendants d'une personne, avec les liens pour dessiner l'arbre.

    - ``nodes`` : les personnes de la lignée, par clé primaire, la personne
      centrale comprise (génération 0), dans l'ordre de découverte ;
    - ``unions`` : les unions qui relient ces personnes (partenaires chargés).
      Pour les descendants, elles portent aussi les conjoints, qui ne sont pas
      dans ``nodes`` (ils ne descendent pas de la personne centrale), et les
      unions sans enfant ; les unions de la dernière génération demandée ne
      sont pas chargées ;
    - ``filiations`` : les liens enfant → union parcourus (enfant et union
      chargés).

    Une filiation qui fermerait un cycle (données incohérentes : une personne
    qui serait son propre ascendant) est écartée de ``filiations``.
    """

    root: Person
    nodes: dict[int, TreeNode] = field(default_factory=dict)
    unions: dict[int, Union] = field(default_factory=dict)
    filiations: list[Filiation] = field(default_factory=list)

    def by_generation(self) -> dict[int, list[Person]]:
        """Personnes par génération ; une personne en implexe figure à chacune des siennes."""
        result: dict[int, list[Person]] = defaultdict(list)
        for node in self.nodes.values():
            for generation in node.generations:
                result[generation].append(node.person)
        return dict(sorted(result.items()))


def ancestors(person: Person, generations: int | None = None) -> FamilyTree:
    """Ascendants de ``person`` sur ``generations`` générations (toutes si ``None``).

    Une requête par génération parcourue. Avec ``generations=0``, seule la
    personne centrale.
    """
    _check_generations(generations)
    people = {person.pk: person}
    unions: dict[int, Union] = {}
    # Arêtes de la lignée : personne → [(filiation, personnes atteintes)].
    edges: dict[int, list[tuple[Filiation, list[int]]]] = defaultdict(list)
    frontier = [person.pk]
    depth = 0
    while frontier and (generations is None or depth < generations):
        filiations = Filiation.objects.filter(child_id__in=frontier).select_related(
            "union__partner1", "union__partner2"
        )
        next_frontier = []
        for f in filiations:
            f.child = people[f.child_id]
            union = unions.setdefault(f.union_id, f.union)
            f.union = union
            reached = []
            for parent in _partners_of(union):
                reached.append(parent.pk)
                if parent.pk not in people:
                    people[parent.pk] = parent
                    next_frontier.append(parent.pk)
            edges[f.child_id].append((f, reached))
        frontier = next_frontier
        depth += 1
    return _build_tree(person, people, unions, edges, generations)


def descendants(person: Person, generations: int | None = None) -> FamilyTree:
    """Descendants de ``person`` sur ``generations`` générations (toutes si ``None``).

    Deux requêtes par génération parcourue (unions, puis filiations). Avec
    ``generations=0``, seule la personne centrale.
    """
    _check_generations(generations)
    people = {person.pk: person}
    unions: dict[int, Union] = {}
    edges: dict[int, list[tuple[Filiation, list[int]]]] = defaultdict(list)
    frontier = [person.pk]
    depth = 0
    while frontier and (generations is None or depth < generations):
        level_unions = Union.objects.filter(
            Q(partner1_id__in=frontier) | Q(partner2_id__in=frontier)
        ).select_related("partner1", "partner2")
        new_union_ids = []
        for union in level_unions:
            if union.pk not in unions:
                unions[union.pk] = union
                new_union_ids.append(union.pk)
        next_frontier = []
        if new_union_ids:
            filiations = Filiation.objects.filter(union_id__in=new_union_ids).select_related(
                "child"
            )
            for f in filiations:
                f.union = unions[f.union_id]
                if f.child_id in people:
                    f.child = people[f.child_id]
                else:
                    people[f.child_id] = f.child
                    next_frontier.append(f.child_id)
                # La filiation part de chaque partenaire de l'union ; seules celles
                # des personnes de la lignée seront suivies.
                for parent in _partners_of(f.union):
                    edges[parent.pk].append((f, [f.child_id]))
        frontier = next_frontier
        depth += 1
    return _build_tree(person, people, unions, edges, generations)


def _check_generations(generations: int | None) -> None:
    if generations is not None and generations < 0:
        raise ValueError("Le nombre de générations doit être positif ou nul.")


def _build_tree(
    root: Person,
    people: dict[int, Person],
    unions: dict[int, Union],
    edges: dict[int, list[tuple[Filiation, list[int]]]],
    generations: int | None,
) -> FamilyTree:
    """Assemble l'arbre : écarte les cycles, puis calcule générations et chemins.

    Tout se fait en mémoire, sur les liens déjà chargés.
    """
    # 1. Parcours en profondeur depuis la racine : une filiation qui ramène à une
    #    personne en cours de parcours fermerait un cycle ; on l'écarte.
    rejected: set[int] = set()
    on_path = {root.pk}
    done: set[int] = set()
    targets = {
        pk: [(f, target) for f, reached in out for target in reached] for pk, out in edges.items()
    }
    stack: list[tuple[int, int]] = [(root.pk, 0)]  # (personne, indice de la cible suivante)
    while stack:
        pk, index = stack.pop()
        out = targets.get(pk, [])
        if index == len(out):
            on_path.discard(pk)
            done.add(pk)
            continue
        stack.append((pk, index + 1))
        filiation, target = out[index]
        if target in on_path:
            rejected.add(filiation.pk)
        elif target not in done:
            on_path.add(target)
            stack.append((target, 0))

    kept = {
        pk: [(f, reached) for f, reached in out if f.pk not in rejected]
        for pk, out in edges.items()
    }

    # 2. Générations et nombre de chemins, niveau par niveau. Le graphe est
    #    désormais sans cycle : il s'épuise en moins de len(people) niveaux.
    paths: dict[int, int] = defaultdict(int)
    levels: dict[int, list[int]] = defaultdict(list)
    level = {root.pk: 1}
    depth = 0
    while level and (generations is None or depth <= generations):
        next_level: dict[int, int] = defaultdict(int)
        for pk, count in level.items():
            levels[pk].append(depth)
            paths[pk] += count
            for _, reached in kept.get(pk, []):
                for target in reached:
                    next_level[target] += count
        level = next_level
        depth += 1

    tree = FamilyTree(root=root)
    for pk, person in people.items():
        if pk in levels:
            tree.nodes[pk] = TreeNode(person=person, generations=tuple(levels[pk]), paths=paths[pk])
    seen: set[int] = set()
    for pk in levels:
        for f, reached in kept.get(pk, []):
            if f.pk not in seen and any(target in levels for target in reached):
                seen.add(f.pk)
                tree.filiations.append(f)
    # Unions qui relient des personnes de l'arbre (un cycle écarté peut en laisser d'isolées).
    linked = {f.union_id for f in tree.filiations}
    tree.unions = {
        pk: union
        for pk, union in unions.items()
        if pk in linked or any(p.pk in levels for p in _partners_of(union))
    }
    return tree


@dataclass
class CenteredTree:
    """Arbre centré sur une personne : ses ascendants, ses descendants et leurs unions.

    - ``ancestors``, ``descendants`` : la lignée de chaque côté (voir :class:`FamilyTree`) ;
      la personne centrale figure dans les deux, à la génération 0 ;
    - ``people`` : toutes les personnes à afficher, par clé primaire : la lignée, puis les
      partenaires hors lignée (voir ``partners``) ;
    - ``partners`` : clés des personnes qui ne sont là que comme partenaire d'une personne
      de la lignée (un conjoint, un second époux…) ;
    - ``unions`` : toutes les unions de toutes les personnes de la lignée (remariages et
      unions sans enfant compris), partenaires chargés ; un partenaire inconnu est vide ;
    - ``filiations`` : les liens enfant → union de la lignée, sans doublon. Les enfants
      d'une union qui n'est pas sur le chemin de la lignée (par exemple ceux d'un second
      mariage d'un ascendant) n'y sont pas, sauf la fratrie demandée ;
    - ``siblings`` : si demandée, la fratrie de la personne centrale (frères et sœurs
      germains, demi-, adoptifs ou incertains, voir :func:`siblings`), par clé primaire,
      avec la nature du lien. Leurs filiations vers les unions qu'ils partagent avec elle
      ou avec l'un de ses parents sont dans ``filiations``, ces unions dans ``unions`` et
      leurs partenaires dans ``people`` (``partners`` s'ils sont hors lignée).

    Les événements principaux des personnes et le mariage des unions sont préchargés.
    """

    root: Person
    ancestors: FamilyTree
    descendants: FamilyTree
    people: dict[int, Person] = field(default_factory=dict)
    partners: set[int] = field(default_factory=set)
    unions: dict[int, Union] = field(default_factory=dict)
    filiations: list[Filiation] = field(default_factory=list)
    siblings: dict[int, SiblingKind] = field(default_factory=dict)


def centered_tree(
    person: Person,
    ancestors_generations: int,
    descendants_generations: int,
    *,
    with_siblings: bool = False,
) -> CenteredTree:
    """Ascendants et descendants de ``person``, avec les unions et partenaires de la lignée.

    Avec ``with_siblings``, ajoute sa fratrie (voir :class:`CenteredTree`).

    Requêtes : celles de :func:`ancestors` (une par génération) et de :func:`descendants`
    (deux par génération), plus une pour les unions de la lignée et deux pour les
    événements principaux ; trois de plus pour la fratrie. Le nombre est borné par
    génération, pas par personne.
    """
    up = ancestors(person, ancestors_generations)
    down = descendants(person, descendants_generations)
    tree = CenteredTree(root=person, ancestors=up, descendants=down)
    for side in (up, down):
        for pk, node in side.nodes.items():
            tree.people.setdefault(pk, node.person)
    lineage = list(tree.people.values())

    # Les unions déjà chargées par le parcours d'abord (mêmes objets), puis toutes celles
    # de la lignée : remariages des ascendants, unions de la dernière génération descendue.
    for union in [*up.unions.values(), *down.unions.values(), *unions_of(lineage)]:
        tree.unions.setdefault(union.pk, union)
    for union in tree.unions.values():
        for partner in _partners_of(union):
            if partner.pk not in tree.people:
                tree.people[partner.pk] = partner
                tree.partners.add(partner.pk)

    seen: set[int] = set()
    for f in [*up.filiations, *down.filiations]:
        if f.pk not in seen:
            seen.add(f.pk)
            tree.filiations.append(f)

    if with_siblings:
        _add_siblings(tree, seen)

    load_main_events(tree.people.values(), tree.unions.values())
    return tree


def _add_siblings(tree: CenteredTree, seen_filiations: set[int]) -> None:
    """Ajoute la fratrie de la personne centrale, ses filiations et unions (trois requêtes).

    Une filiation d'un frère ou d'une sœur (ou de la personne centrale) est gardée si son
    union est l'une de celles dont ils sont tous deux issus, ou si l'un de ses partenaires
    est un parent qu'ils ont en commun : c'est le lien qui fait d'eux des frères et sœurs.
    """
    links = siblings(tree.root)
    if not links:
        return
    shared_parent_ids = {p.pk for link in links for p in link.shared_parents}
    shared_union_ids = {u.pk for link in links for u in link.shared_unions}
    for link in links:
        tree.siblings[link.sibling.pk] = link.kind
        tree.people.setdefault(link.sibling.pk, link.sibling)
        tree.partners.discard(link.sibling.pk)
    # La personne centrale aussi : sans ascendants demandés, ses propres filiations vers
    # ces unions ne sont pas encore dans l'arbre.
    candidates = Filiation.objects.filter(
        child_id__in=[*tree.siblings, tree.root.pk]
    ).select_related("union__partner1", "union__partner2")
    for f in candidates:
        partner_ids = {p.pk for p in _partners_of(f.union)}
        if f.union_id not in shared_union_ids and not partner_ids & shared_parent_ids:
            continue
        if f.pk not in seen_filiations:
            seen_filiations.add(f.pk)
            tree.filiations.append(f)
        union = tree.unions.setdefault(f.union_id, f.union)
        for partner in _partners_of(union):
            if partner.pk not in tree.people:
                tree.people[partner.pk] = partner
                tree.partners.add(partner.pk)


# Événements datés et lieux (frise et carte)


@dataclass
class Timeline:
    """Ascendance et descendance d'une personne avec tous les événements de chacun, pour
    la frise.

    - ``tree`` : l'arbre centré, sans fratrie (voir :class:`CenteredTree`) : la personne,
      ses ascendants (s'ils sont demandés) et ses descendants, leurs partenaires, toutes
      leurs unions et les filiations de la lignée ; événements principaux préchargés ;
    - ``person_events`` : pour chaque personne de ``tree.people``, les événements dont
      elle est le sujet, lieu chargé, en ordre chronologique (clé de tri, puis ceux dont
      la date est absente ou non interprétée, dans l'ordre de saisie). Vide pour un
      partenaire hors lignée si ses événements n'ont pas été demandés ;
    - ``union_events`` : de même pour chaque union de ``tree.unions``.
    """

    tree: CenteredTree
    person_events: dict[int, list[Event]] = field(default_factory=dict)
    union_events: dict[int, list[Event]] = field(default_factory=dict)


def person_timeline(
    person: Person,
    generations: int,
    *,
    ancestors_generations: int = 0,
    with_partner_events: bool = True,
) -> Timeline:
    """``person``, ses descendants sur ``generations`` générations et ses ascendants sur
    ``ancestors_generations``, avec tous leurs événements et ceux de leurs unions (voir
    :class:`Timeline`).

    Avec ``with_partner_events=False``, les partenaires hors lignée (conjoints) restent
    dans l'arbre, mais sans leurs événements.

    Requêtes : celles de :func:`centered_tree` (une par génération d'ascendants, deux par
    génération de descendants, plus trois), plus deux pour les événements des personnes
    et des unions.
    """
    tree = centered_tree(person, ancestors_generations, generations)
    timeline = Timeline(
        tree=tree,
        person_events={pk: [] for pk in tree.people},
        union_events={pk: [] for pk in tree.unions},
    )
    ids = [pk for pk in tree.people if with_partner_events or pk not in tree.partners]
    for event in Event.objects.filter(person_id__in=ids).select_related("place"):
        event.person = tree.people[event.person_id]
        timeline.person_events[event.person_id].append(event)
    if tree.unions:
        events = Event.objects.filter(union_id__in=list(tree.unions)).select_related("place")
        for event in events:
            event.union = tree.unions[event.union_id]
            timeline.union_events[event.union_id].append(event)
    return timeline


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
    _check_generations(ancestors_generations)
    _check_generations(descendants_generations)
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

    places = _load_place_hierarchies(event.place for event in events)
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
        for partner in _partners_of(event.union):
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
        for partner in _partners_of(filiation.union):
            people.setdefault(partner.pk, partner)
    return filiations


def _load_place_hierarchies(loaded: Iterable[Place]) -> dict[int, Place]:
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


# Graphe en réseau


@dataclass
class Network:
    """Le voisinage familial d'une personne, ou toute la base, pour le graphe en réseau.

    Un **degré** est un saut familial d'une personne à une autre : vers un parent (un
    partenaire connu d'une union dont elle est issue, quelle que soit la nature de la
    filiation), vers un enfant (issu d'une union dont elle est partenaire) ou vers un
    conjoint (l'autre partenaire d'une de ses unions). La distance d'une personne est le
    plus petit nombre de sauts depuis la personne centrale : 1 pour ses parents, enfants et
    conjoints ; 2 pour ses grands-parents, petits-enfants, frères et sœurs (par un parent),
    beaux-parents, beaux-enfants… Des frères et sœurs dont aucun parent n'est connu ne
    sont pas reliés entre eux.

    - ``root`` : la personne centrale ; ``None`` pour toute la base ;
    - ``people`` : les personnes du réseau, par clé, événements principaux préchargés ;
    - ``degrees`` : la distance de chacune à la personne centrale (vide pour toute la base) ;
    - ``unions`` : les unions dont tous les partenaires connus sont dans le réseau (et au
      moins un enfant, si aucun partenaire n'est connu), mariage préchargé. Une union avec
      un partenaire hors du réseau n'y est pas : un lien n'est donné que si ses deux bouts
      y sont ;
    - ``filiations`` : les liens enfant → union dont l'enfant et l'union sont dans le réseau ;
    - ``expandable`` : les clés des personnes qui ont un parent, un enfant ou un conjoint
      hors du réseau (au-delà des degrés demandés, ou écarté par la limite) ;
    - ``truncated`` : vrai si la limite de personnes a été atteinte : les plus éloignées
      (puis, à distance égale, les dernières saisies) manquent.
    """

    root: Person | None
    people: dict[int, Person] = field(default_factory=dict)
    degrees: dict[int, int] = field(default_factory=dict)
    unions: dict[int, Union] = field(default_factory=dict)
    filiations: list[Filiation] = field(default_factory=list)
    expandable: set[int] = field(default_factory=set)
    truncated: bool = False


def _partner_ids(union: Union) -> list[int]:
    """Clés des partenaires connus, sans charger les personnes."""
    return [pk for pk in (union.partner1_id, union.partner2_id) if pk is not None]


class _FamilyLinks:
    """Les unions et filiations chargées, et les sauts familiaux qu'elles permettent."""

    def __init__(self) -> None:
        self.people: dict[int, Person] = {}
        self.unions: dict[int, Union] = {}
        self.filiations: dict[int, Filiation] = {}
        self.neighbours: dict[int, set[int]] = defaultdict(set)
        self._unions_with_children: set[int] = set()

    def add_union(self, union: Union) -> Union:
        if union.pk in self.unions:
            return self.unions[union.pk]
        self.unions[union.pk] = union
        a, b = union.partner1_id, union.partner2_id
        if a is not None and b is not None and a != b:
            self.neighbours[a].add(b)
            self.neighbours[b].add(a)
        return union

    def add_filiation(self, filiation: Filiation) -> None:
        if filiation.pk in self.filiations:
            return
        self.filiations[filiation.pk] = filiation
        child = filiation.child_id
        for parent in _partner_ids(self.unions[filiation.union_id]):
            if parent != child:
                self.neighbours[child].add(parent)
                self.neighbours[parent].add(child)

    def _person(self, person: Person) -> Person:
        return self.people.setdefault(person.pk, person)

    def load(self, person_ids: list[int]) -> None:
        """Charge tous les liens des personnes ``person_ids`` (trois requêtes au plus) :
        leurs filiations vers les unions dont elles sont issues, leurs unions, et les
        filiations des enfants de ces unions."""
        if not person_ids:
            return
        as_child = Filiation.objects.filter(child_id__in=person_ids).select_related(
            "union__partner1", "union__partner2"
        )
        for f in as_child:
            f.union = self._load_union(f.union)
            self.add_filiation(f)
        as_partner = Union.objects.filter(
            Q(partner1_id__in=person_ids) | Q(partner2_id__in=person_ids)
        ).select_related("partner1", "partner2")
        pending = []
        for union in as_partner:
            union = self._load_union(union)
            if union.pk not in self._unions_with_children:
                self._unions_with_children.add(union.pk)
                pending.append(union.pk)
        if pending:
            for f in Filiation.objects.filter(union_id__in=pending).select_related("child"):
                f.child = self._person(f.child)
                f.union = self.unions[f.union_id]
                self.add_filiation(f)

    def _load_union(self, union: Union) -> Union:
        union = self.add_union(union)
        for partner in _partners_of(union):
            self._person(partner)
        return union


def network(person: Person | None = None, degrees: int = 2, *, limit: int | None = None) -> Network:
    """Les personnes à ``degrees`` degrés au plus de ``person``, ou toute la base sans
    ``person`` ; leurs unions et filiations (voir :class:`Network` pour la définition du
    degré et des liens retenus).

    ``limit`` : nombre de personnes au plus (``None`` : toutes), les plus proches d'abord,
    puis par clé ; au-delà, ``truncated``. Avec ``person``, le parcours s'arrête au premier
    degré qui dépasse la limite.

    Requêtes : avec ``person``, trois par degré parcouru, plus trois pour les liens des
    personnes du dernier degré (qui disent qui a des proches hors du réseau), plus deux
    pour les événements principaux ; sans ``person``, cinq (personnes, unions, filiations,
    événements principaux). Le nombre ne dépend pas du nombre de personnes.
    """
    if degrees < 0:
        raise ValueError("Le nombre de degrés doit être positif ou nul.")
    if limit is not None and limit < 1:
        raise ValueError("La limite doit être d'au moins une personne.")
    links = _FamilyLinks()
    result = Network(root=person)

    if person is None:
        people = list(Person.objects.order_by("pk")[: limit + 1] if limit else Person.objects.all())
        for p in people:
            links.people[p.pk] = p
        for union in Union.objects.all():
            links.add_union(union)
        for f in Filiation.objects.all():
            links.add_filiation(f)
        kept = [p.pk for p in people]
    else:
        links.people[person.pk] = person
        distance = {person.pk: 0}
        loaded: set[int] = set()
        frontier = [person.pk]
        depth = 0
        while frontier and depth < degrees and (limit is None or len(distance) <= limit):
            links.load(frontier)
            loaded.update(frontier)
            depth += 1
            reached = dict.fromkeys(
                n for pk in frontier for n in sorted(links.neighbours[pk]) if n not in distance
            )
            for pk in reached:
                distance[pk] = depth
            frontier = list(reached)
        kept = sorted(distance, key=lambda pk: (distance[pk], pk))
        # Les liens des personnes du dernier degré : entre elles, et vers l'extérieur.
        links.load([pk for pk in kept[:limit] if pk not in loaded])
        result.degrees = distance

    result.truncated = limit is not None and len(kept) > limit
    kept_ids = set(kept[:limit])
    result.people = {pk: links.people[pk] for pk in sorted(kept_ids)}
    result.degrees = {pk: d for pk, d in result.degrees.items() if pk in kept_ids}

    child_filiations = [f for f in links.filiations.values() if f.child_id in kept_ids]
    with_kept_child = {f.union_id for f in child_filiations}
    for pk, union in links.unions.items():
        partner_ids = _partner_ids(union)
        if all(p in kept_ids for p in partner_ids) and (partner_ids or pk in with_kept_child):
            result.unions[pk] = union
    result.filiations = [f for f in child_filiations if f.union_id in result.unions]
    result.expandable = {
        pk for pk in kept_ids if any(n not in kept_ids for n in links.neighbours.get(pk, ()))
    }

    load_main_events(result.people.values(), result.unions.values())
    return result


# Sources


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


# Fiche personne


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
        u.pk: UnionDetail(union=u, partner=keep(_other_partner(u, person.pk)))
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
    places = _load_place_hierarchies(e.place for e in events if e.place is not None)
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


# Chemin de parenté


@dataclass(frozen=True)
class KinshipLink:
    """Un des liens qui unissent deux personnes."""

    kind: str  # "partner", "blood" ou "alliance"
    label: str  # « femme », « grand-tante », « cousine germaine du mari »
    ancestors: tuple[int, ...] = ()  # ancêtres communs d'un lien de sang


@dataclass(frozen=True)
class KinshipStep:
    """Une étape du chemin : une personne, ou le couple des parents communs ; et ce
    qu'elle est pour la précédente (``None`` au départ)."""

    people: tuple[Person, ...]
    relation: str | None


@dataclass
class Kinship:
    """Comment ``person`` est liée à ``other``.

    - ``kind`` : la nature du lien le plus direct : ``"same"`` (la même personne),
      ``"partner"`` (conjoints), ``"blood"`` (ancêtres communs, adoption comprise),
      ``"alliance"`` ou ``"none"`` (aucun lien connu) ;
    - ``sentence`` : la phrase française qui dit tous les liens ;
    - ``links`` : les liens, le plus direct d'abord (plusieurs pour des cousins mariés) ;
    - ``chain`` : le chemin du lien le plus direct, de ``person`` à ``other`` ;
    - ``people``, ``unions``, ``filiations`` : les personnes, unions et filiations de ce
      chemin, partenaires des unions traversées compris ; événements principaux chargés.
    """

    person: Person
    other: Person
    kind: str
    sentence: str
    links: list[KinshipLink] = field(default_factory=list)
    chain: list[KinshipStep] = field(default_factory=list)
    people: dict[int, Person] = field(default_factory=dict)
    unions: dict[int, Union] = field(default_factory=dict)
    filiations: list[Filiation] = field(default_factory=list)


def kinship_between(person: Person, other: Person) -> Kinship:
    """Le lien de parenté entre deux personnes (#64).

    Le sang (et l'adoption) passe avant l'alliance ; des conjoints qui sont aussi parents
    ont les deux liens, et le chemin est le plus direct. Les règles de recherche sont dans
    :mod:`apps.genealogy.kinship`, les noms dans :mod:`apps.genealogy.kinship_names`.

    Deux requêtes chargent tous les liens de la base, réduits à leurs identifiants, puis
    cinq au plus les personnes, unions et événements du chemin.
    """
    if person.pk == other.pk:
        load_main_events([person])
        return Kinship(
            person=person,
            other=person,
            kind="same",
            sentence="Il s'agit de la même personne.",
            chain=[KinshipStep((person,), None)],
            people={person.pk: person},
        )

    graph = Graph(
        {pk: (a, b) for pk, a, b in Union.objects.values_list("pk", "partner1_id", "partner2_id")},
        Filiation.objects.values_list("child_id", "union_id", "kind"),
    )
    spouses = graph.spouse_unions(person.pk, other.pk)
    blood = graph.blood_links(person.pk, other.pk)
    path: tuple[Hop, ...] = ()
    alliance = False
    if spouses:
        path = (Hop(HopType.PARTNER, other.pk, spouses[-1]),)
    elif blood:
        path = blood[0].path
    else:
        found = graph.shortest_path(person.pk, other.pk)
        if found is not None:
            path, alliance = found, True

    people, unions, divorced = _load_path(graph, person, other, path)

    def union_term(pk: int) -> kinship_names.Term:
        return kinship_names.partner_term(unions[pk].kind, divorced=pk in divorced)

    subject = people[person.pk]
    target = people[other.pk]
    links: list[KinshipLink] = []
    phrases: list[str] = []
    if spouses:
        term = union_term(spouses[-1])
        links.append(KinshipLink("partner", term.noun(subject.sex)))
        phrases.append(term.definite(subject.sex))
    for link in blood:
        term = kinship_names.blood_term(link.up, link.down, half=link.half, adoptive=link.adoptive)
        label = term.noun(subject.sex)
        # Deux branches qui donnent le même nom (doubles cousins) : dit une seule fois.
        if any(existing.label == label for existing in links):
            continue
        links.append(KinshipLink("blood", label, link.ancestors))
        phrases.append(term.definite(subject.sex))

    precise = True
    if alliance:
        parts = kinship_names.segments(graph, person.pk, path)
        term, precise = kinship_names.alliance_term(
            parts,
            {pk: p.sex for pk, p in people.items()},
            {part.union: union_term(part.union) for part in parts if part.kind == "partner"},
        )
        links.append(KinshipLink("alliance", term.noun(subject.sex)))
        phrases.append(term.definite(subject.sex))

    if not links:
        sentence = f"Aucun lien connu entre {subject} et {target}."
    elif not precise:
        sentence = f"{subject} et {target} sont liés par alliance."
    else:
        said = " et aussi ".join(phrases)
        sentence = f"{subject} est {said} {kinship_names.of_name(str(target))}."

    result = Kinship(
        person=subject,
        other=target,
        kind=links[0].kind if links else "none",
        sentence=sentence,
        links=links,
    )
    if not links:
        return result

    result.chain = [KinshipStep((subject,), None)]
    filiations: dict[tuple[int, int], Filiation] = {}
    for hop in path:
        step = kinship_names.hop_term(
            hop, union_kind=unions[hop.union].kind, divorced=hop.union in divorced
        )
        reached = people[hop.person]
        relation = step.noun(reached.sex)
        couple = graph.partners(hop.union) if hop.type == HopType.SIBLING else []
        if couple:
            # Frères et sœurs de parents connus : le chemin passe par le couple, puis
            # redescend vers l'enfant.
            result.chain.append(KinshipStep(tuple(people[pk] for pk in couple), "parents"))
            down = Hop(HopType.CHILD, hop.person, hop.union, hop.filiations[1:])
            relation = kinship_names.hop_term(down, union_kind="").noun(reached.sex)
        result.chain.append(KinshipStep((reached,), relation))
        result.unions[hop.union] = unions[hop.union]
        for child, kind in hop.filiations:
            filiations[child, hop.union] = Filiation(child_id=child, union_id=hop.union, kind=kind)
    result.filiations = list(filiations.values())
    shown = {p.pk for step in result.chain for p in step.people}
    for union in result.unions.values():
        shown.update(_partner_ids(union))
    result.people = {pk: people[pk] for pk in sorted(shown)}
    return result


def _load_path(
    graph: Graph, person: Person, other: Person, path: tuple[Hop, ...]
) -> tuple[dict[int, Person], dict[int, Union], set[int]]:
    """Les personnes et unions d'un chemin (partenaires compris), événements principaux
    chargés, et les unions rompues par un divorce. Cinq requêtes au plus."""
    union_ids = {hop.union for hop in path}
    person_ids = {person.pk, other.pk, *(hop.person for hop in path)}
    for pk in union_ids:
        person_ids.update(graph.partners(pk))

    people = {p.pk: p for p in Person.objects.with_main_events().filter(pk__in=person_ids)}
    unions: dict[int, Union] = {}
    divorced: set[int] = set()
    if union_ids:
        unions = {u.pk: u for u in Union.objects.with_main_events().filter(pk__in=union_ids)}
        divorced = set(
            Event.objects.filter(kind=Event.Kind.DIVORCE, union_id__in=union_ids).values_list(
                "union_id", flat=True
            )
        )
    return people, unions, divorced
