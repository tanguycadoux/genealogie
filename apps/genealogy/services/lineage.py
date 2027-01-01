"""La lignée d'une personne : ascendants, descendants, et l'arbre qui réunit les deux."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from django.db.models import Q

from apps.genealogy.models import Filiation, Person, Union
from apps.genealogy.services.common import check_generations, known_partners, load_main_events
from apps.genealogy.services.relatives import SiblingKind, siblings, unions_of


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
    check_generations(generations)
    people = {person.pk: person}
    unions: dict[int, Union] = {}
    edges: _Edges = defaultdict(list)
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
            for parent in known_partners(union):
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
    check_generations(generations)
    people = {person.pk: person}
    unions: dict[int, Union] = {}
    edges: _Edges = defaultdict(list)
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
                for parent in known_partners(f.union):
                    edges[parent.pk].append((f, [f.child_id]))
        frontier = next_frontier
        depth += 1
    return _build_tree(person, people, unions, edges, generations)


def known_generations(person: Person) -> tuple[int, int]:
    """Nombre de générations connues au-dessus et au-dessous de ``person``, sans charger
    les personnes : de quoi borner les réglages quand on n'en demande qu'une partie.

    Comme dans l'arbre, c'est le plus long chemin (un implexe place une personne à
    plusieurs générations), cycles écartés.

    Une requête par génération connue de chaque côté, plus une par côté pour s'apercevoir
    qu'il n'y en a plus.
    """
    return (
        _depth(person.pk, _ancestor_links),
        _depth(person.pk, _descendant_links),
    )


def _ancestor_links(frontier: list[int]):
    """(filiation, personne, parent) pour les parents des personnes de ``frontier``."""
    rows = Filiation.objects.filter(child_id__in=frontier).values_list(
        "pk", "child_id", "union__partner1_id", "union__partner2_id"
    )
    for pk, child, *partners in rows:
        for parent in partners:
            if parent is not None:
                yield pk, child, parent


def _descendant_links(frontier: list[int]):
    """(filiation, personne, enfant) pour les enfants des personnes de ``frontier``."""
    rows = Filiation.objects.filter(
        Q(union__partner1_id__in=frontier) | Q(union__partner2_id__in=frontier)
    ).values_list("pk", "child_id", "union__partner1_id", "union__partner2_id")
    members = set(frontier)
    for pk, child, *partners in rows:
        for parent in partners:
            if parent in members:
                yield pk, parent, child


@dataclass(frozen=True)
class _Link:
    """Une filiation réduite à sa clé, pour les parcours qui ne chargent rien d'autre."""

    pk: int


def _depth(root: int, links) -> int:
    """Longueur du plus long chemin sans cycle depuis ``root``."""
    edges: _Edges = defaultdict(list)
    seen = {root}
    frontier = [root]
    while frontier:
        reached = []
        for pk, source, target in links(frontier):
            edges[source].append((_Link(pk), [target]))
            if target not in seen:
                seen.add(target)
                reached.append(target)
        frontier = reached
    rejected = _cycle_filiations(root, edges)
    kept = {pk: [(f, to) for f, to in out if f.pk not in rejected] for pk, out in edges.items()}
    levels, _ = _levels(root, kept, None)
    return max(g for found in levels.values() for g in found)


# Arêtes de la lignée : personne → [(filiation, personnes atteintes)].
_Edges = dict[int, list[tuple[Filiation, list[int]]]]


def _build_tree(
    root: Person,
    people: dict[int, Person],
    unions: dict[int, Union],
    edges: _Edges,
    generations: int | None,
) -> FamilyTree:
    """Assemble l'arbre : écarte les cycles, puis calcule générations et chemins.

    Tout se fait en mémoire, sur les liens déjà chargés.
    """
    rejected = _cycle_filiations(root.pk, edges)
    kept = {
        pk: [(f, reached) for f, reached in out if f.pk not in rejected]
        for pk, out in edges.items()
    }
    levels, paths = _levels(root.pk, kept, generations)

    tree = FamilyTree(root=root)
    for pk, person in people.items():
        if pk in levels:
            tree.nodes[pk] = TreeNode(person=person, generations=tuple(levels[pk]), paths=paths[pk])
    filiations = {
        f.pk: f
        for pk in levels
        for f, reached in kept.get(pk, [])
        if any(target in levels for target in reached)
    }
    tree.filiations = list(filiations.values())
    # Unions qui relient des personnes de l'arbre (un cycle écarté peut en laisser d'isolées).
    linked = {f.union_id for f in tree.filiations}
    tree.unions = {
        pk: union
        for pk, union in unions.items()
        if pk in linked or any(p.pk in levels for p in known_partners(union))
    }
    return tree


def _cycle_filiations(root: int, edges: _Edges) -> set[int]:
    """Clés des filiations qui fermeraient un cycle.

    Parcours en profondeur depuis la racine : une filiation qui ramène à une personne en
    cours de parcours fermerait un cycle.
    """
    rejected: set[int] = set()
    on_path = {root}
    done: set[int] = set()
    targets = {
        pk: [(f, target) for f, reached in out for target in reached] for pk, out in edges.items()
    }
    stack: list[tuple[int, int]] = [(root, 0)]  # (personne, indice de la cible suivante)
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
    return rejected


def _levels(
    root: int, edges: _Edges, generations: int | None
) -> tuple[dict[int, list[int]], dict[int, int]]:
    """Générations de chaque personne atteinte, et nombre de chemins qui y mènent.

    Niveau par niveau. Le graphe est sans cycle : il s'épuise en moins de niveaux qu'il
    n'a de personnes.
    """
    levels: dict[int, list[int]] = defaultdict(list)
    paths: dict[int, int] = defaultdict(int)
    level = {root: 1}
    depth = 0
    while level and (generations is None or depth <= generations):
        next_level: dict[int, int] = defaultdict(int)
        for pk, count in level.items():
            levels[pk].append(depth)
            paths[pk] += count
            for _, reached in edges.get(pk, []):
                for target in reached:
                    next_level[target] += count
        level = next_level
        depth += 1
    return levels, paths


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
        for partner in known_partners(union):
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
        partner_ids = {p.pk for p in known_partners(f.union)}
        if f.union_id not in shared_union_ids and not partner_ids & shared_parent_ids:
            continue
        if f.pk not in seen_filiations:
            seen_filiations.add(f.pk)
            tree.filiations.append(f)
        union = tree.unions.setdefault(f.union_id, f.union)
        for partner in known_partners(union):
            if partner.pk not in tree.people:
                tree.people[partner.pk] = partner
                tree.partners.add(partner.pk)
