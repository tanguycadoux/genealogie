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
- :func:`person_citations`, :func:`union_citations` : une requête.

Rappel du modèle : un enfant est rattaché par une filiation (biologique,
adoptive…) à une union, qui réunit jusqu'à deux partenaires, chacun pouvant être
inconnu (``None``).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum

from django.db.models import Q, prefetch_related_objects

from apps.genealogy.models import Citation, Event, Filiation, Person, Union, main_events_prefetch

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
