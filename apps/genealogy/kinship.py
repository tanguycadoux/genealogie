"""Chercher comment deux personnes sont liées (#64), en Python pur, sans Django.

Le module travaille sur des liens déjà chargés, réduits à des identifiants (voir
:class:`Graph`) ; il ne nomme rien (voir :mod:`apps.genealogy.kinship_names`).

Deux sortes de filiations :

- **de famille** : biologique, de nature inconnue (le plus souvent biologique) ou
  adoptive. Elles seules font un lien « de sang », par un ancêtre commun ;
- **hors famille** (accueil, autre) : elles ne comptent que dans un lien par alliance.

Une union sans aucun partenaire connu tient lieu d'ancêtre commun à ses enfants, qui
sont frères et sœurs sans qu'on connaisse leurs parents.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

#: Filiations qui font un lien de famille (voir la docstring du module).
FAMILY_KINDS = frozenset({"biological", "unknown", "adopted"})


class HopType(StrEnum):
    """Passage d'une personne à la suivante, le long d'un chemin."""

    PARENT = "parent"  # la suivante est un parent
    CHILD = "child"  # la suivante est un enfant
    PARTNER = "partner"  # la suivante est un conjoint
    # Frère ou sœur, par l'union : ses deux parents connus, ou aucun.
    SIBLING = "sibling"


@dataclass(frozen=True)
class Hop:
    """Un pas du chemin, de la personne précédente à ``person``."""

    type: HopType
    person: int
    union: int
    #: Natures des filiations traversées : une (parent, enfant), deux (frère ou sœur).
    filiations: tuple[tuple[int, str], ...] = ()  # (enfant, nature)

    @property
    def kind(self) -> str | None:
        """Nature de la filiation d'un pas vers un parent ou un enfant."""
        return self.filiations[0][1] if self.filiations else None


@dataclass(frozen=True)
class BloodLink:
    """Un lien par des ancêtres communs : la personne est à ``up`` générations d'eux,
    l'autre à ``down`` générations."""

    up: int
    down: int
    half: bool
    adoptive: bool
    #: Ancêtres communs connus (un couple, ou un seul ; aucun si inconnus).
    ancestors: tuple[int, ...]
    path: tuple[Hop, ...]


@dataclass(frozen=True)
class _Step:
    """Comment on a atteint un ancêtre : depuis quel enfant, par quelle union."""

    distance: int
    adoptions: int
    child: int | str | None = None
    union: int | None = None
    kind: str | None = None


class Graph:
    """Les unions et filiations de la base, prêtes à parcourir.

    ``unions`` : identifiant → ses deux partenaires (``None`` si inconnu) ;
    ``filiations`` : (enfant, union, nature).
    """

    def __init__(
        self,
        unions: Mapping[int, tuple[int | None, int | None]],
        filiations: Iterable[tuple[int, int, str]],
    ) -> None:
        self.unions = dict(unions)
        # Ancêtres de sang : nœud → [(parent, union, nature)]. Un parent inconnu des deux
        # côtés est le nœud virtuel « u<union> ».
        self._up: dict[int | str, list[tuple[int | str, int, str]]] = defaultdict(list)
        # Tous les sauts, pour les alliances.
        self._hops: dict[int, list[Hop]] = defaultdict(list)
        children: dict[int, list[tuple[int, str]]] = defaultdict(list)

        for child, union, kind in sorted(filiations):
            parents = [p for p in self.partners(union) if p != child]
            children[union].append((child, kind))
            if kind in FAMILY_KINDS:
                for parent in parents or [f"u{union}"]:
                    self._up[child].append((parent, union, kind))
            for parent in parents:
                self._hops[child].append(Hop(HopType.PARENT, parent, union, ((child, kind),)))
                self._hops[parent].append(Hop(HopType.CHILD, child, union, ((child, kind),)))

        for union in sorted(self.unions):
            partners = self.partners(union)
            if len(partners) == 2 and partners[0] != partners[1]:
                a, b = partners
                self._hops[a].append(Hop(HopType.PARTNER, b, union))
                self._hops[b].append(Hop(HopType.PARTNER, a, union))
            elif not partners:
                for child, kind in children[union]:
                    for other, other_kind in children[union]:
                        if child != other:
                            links = ((child, kind), (other, other_kind))
                            self._hops[child].append(Hop(HopType.SIBLING, other, union, links))

    def partners(self, union: int) -> list[int]:
        """Partenaires connus d'une union."""
        return [p for p in self.unions[union] if p is not None]

    def spouse_unions(self, person: int, other: int) -> list[int]:
        """Unions dont les deux personnes sont les partenaires."""
        return sorted(
            hop.union
            for hop in self._hops.get(person, [])
            if hop.type == HopType.PARTNER and hop.person == other
        )

    def same_parents(self, union: int, other: int) -> bool:
        """Vrai si les enfants des deux unions sont germains : même union, ou mêmes deux
        parents connus."""
        if union == other:
            return True
        partners = self.partners(union)
        return len(partners) == 2 and set(partners) == set(self.partners(other))

    # Liens de sang

    def _ancestors(self, person: int) -> dict[int | str, _Step]:
        """La personne et ses ancêtres, chacun au plus court (puis par le moins
        d'adoptions)."""
        found: dict[int | str, _Step] = {person: _Step(0, 0)}
        frontier: list[int | str] = [person]
        distance = 0
        while frontier:
            distance += 1
            reached: dict[int | str, _Step] = {}
            for child in frontier:
                for parent, union, kind in self._up.get(child, []):
                    if parent in found:
                        continue
                    adoptions = found[child].adoptions + (kind == "adopted")
                    if parent not in reached or adoptions < reached[parent].adoptions:
                        reached[parent] = _Step(distance, adoptions, child, union, kind)
            found.update(reached)
            frontier = list(reached)
        return found

    @staticmethod
    def _climb(steps: dict, person: int, ancestor: int | str) -> list[tuple]:
        """Le chemin de ``person`` à ``ancestor`` : [(enfant, parent, union, nature)]."""
        path = []
        node = ancestor
        while node != person:
            step = steps[node]
            path.append((step.child, node, step.union, step.kind))
            node = step.child
        return path[::-1]

    def blood_links(self, person: int, other: int) -> list[BloodLink]:
        """Les liens par le sang (ou l'adoption) de deux personnes distinctes, les plus
        directs d'abord : un par couple d'ancêtres communs les plus proches."""
        mine, theirs = self._ancestors(person), self._ancestors(other)
        common = mine.keys() & theirs.keys()
        # Les plus proches : ceux dont aucun enfant n'est lui-même un ancêtre commun.
        higher = {parent for node in common for parent, _, _ in self._up.get(node, [])}
        lowest = (common - higher) or common

        groups: dict[tuple, list] = {}
        # Ordre stable : par identifiant, les ancêtres inconnus à la fin.
        for ancestor in sorted(lowest, key=lambda n: (isinstance(n, str), str(n).zfill(20))):
            up = self._climb(mine, person, ancestor)
            down = self._climb(theirs, other, ancestor)
            half = bool(up and down) and not self.same_parents(up[-1][2], down[-1][2])
            adoptive = any(step[3] == "adopted" for step in up + down)
            # Les deux membres d'un couple d'ancêtres font un seul lien.
            couple = tuple(sorted({up[-1][2] if up else 0, down[-1][2] if down else 0}))
            key = (len(up), len(down), half, adoptive, couple)
            if key not in groups:
                groups[key] = [up, down, []]
            if not isinstance(ancestor, str):
                groups[key][2].append(ancestor)

        links = [
            BloodLink(
                up=up_length,
                down=down_length,
                half=half,
                adoptive=adoptive,
                ancestors=tuple(sorted(ancestors)),
                path=self._blood_path(up, down, self._through_union(up, down)),
            )
            for (up_length, down_length, half, adoptive, _), (up, down, ancestors) in groups.items()
        ]
        return sorted(
            links,
            key=lambda link: (
                link.up + link.down,
                link.adoptive,
                link.half,
                max(link.up, link.down),
                link.ancestors,
            ),
        )

    def _through_union(self, up: list[tuple], down: list[tuple]) -> bool:
        """Vrai si le chemin passe par une union plutôt que par un ancêtre : les deux côtés
        en sont issus, et ses deux parents sont connus (ou aucun)."""
        if not up or not down or up[-1][2] != down[-1][2]:
            return False
        return len(self.partners(up[-1][2])) != 1

    @staticmethod
    def _blood_path(up: list[tuple], down: list[tuple], through_union: bool) -> tuple[Hop, ...]:
        """Monte d'un côté jusqu'à l'ancêtre commun (ou jusqu'à l'union commune, sans
        passer par l'un des deux parents), puis redescend de l'autre."""
        climbing = up[:-1] if through_union else up
        descending = down[:-1] if through_union else down
        path = [
            Hop(HopType.PARENT, parent, union, ((child, kind),))
            for child, parent, union, kind in climbing
        ]
        if through_union:
            child, _, union, kind = up[-1]
            other, _, _, other_kind = down[-1]
            path.append(Hop(HopType.SIBLING, other, union, ((child, kind), (other, other_kind))))
        path.extend(
            Hop(HopType.CHILD, child, union, ((child, kind),))
            for child, _, union, kind in reversed(descending)
        )
        return tuple(path)

    # Alliances

    def shortest_path(self, person: int, other: int) -> tuple[Hop, ...] | None:
        """Le plus court chemin entre deux personnes par n'importe quels liens (parents,
        enfants, conjoints) ; à longueur égale, le moins de filiations hors famille.
        ``None`` si rien ne les relie."""
        best: dict[int, tuple[int, tuple[Hop, ...]]] = {person: (0, ())}
        frontier = [person]
        while frontier and other not in best:
            reached: dict[int, tuple[int, tuple[Hop, ...]]] = {}
            for node in frontier:
                penalty, path = best[node]
                for hop in self._hops.get(node, []):
                    if hop.person in best:
                        continue
                    cost = penalty + any(kind not in FAMILY_KINDS for _, kind in hop.filiations)
                    if hop.person not in reached or cost < reached[hop.person][0]:
                        reached[hop.person] = (cost, (*path, hop))
            best.update(reached)
            frontier = list(reached)
        return best[other][1] if other in best else None
