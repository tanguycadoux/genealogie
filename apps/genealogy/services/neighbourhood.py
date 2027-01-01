"""Le graphe en réseau : le voisinage d'une personne, ou toute la base."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from django.db.models import Q

from apps.genealogy.models import Filiation, Person, Union
from apps.genealogy.services.common import known_partner_ids, known_partners, load_main_events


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
        for parent in known_partner_ids(self.unions[filiation.union_id]):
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
        for partner in known_partners(union):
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
        partner_ids = known_partner_ids(union)
        if all(p in kept_ids for p in partner_ids) and (partner_ids or pk in with_kept_child):
            result.unions[pk] = union
    result.filiations = [f for f in child_filiations if f.union_id in result.unions]
    result.expandable = {
        pk for pk in kept_ids if any(n not in kept_ids for n in links.neighbours.get(pk, ()))
    }

    load_main_events(result.people.values(), result.unions.values())
    return result


def known_degrees(person: Person) -> int:
    """Degré de la personne la plus éloignée de ``person`` parmi toutes celles qui lui sont
    reliées (voir :class:`Network`), sans charger les personnes : de quoi borner le réglage
    quand on n'en demande qu'une partie.

    Trois requêtes par degré connu, plus trois pour s'apercevoir qu'il n'y en a plus.
    """
    seen = {person.pk}
    frontier = [person.pk]
    depth = 0
    while True:
        parents = Filiation.objects.filter(child_id__in=frontier).values_list(
            "union__partner1_id", "union__partner2_id"
        )
        spouses = Union.objects.filter(
            Q(partner1_id__in=frontier) | Q(partner2_id__in=frontier)
        ).values_list("partner1_id", "partner2_id")
        children = Filiation.objects.filter(
            Q(union__partner1_id__in=frontier) | Q(union__partner2_id__in=frontier)
        ).values_list("child_id", flat=True)
        found = {pk for pair in (*parents, *spouses) for pk in pair if pk is not None}
        found.update(children)
        frontier = list(found - seen)
        if not frontier:
            return depth
        seen.update(frontier)
        depth += 1
