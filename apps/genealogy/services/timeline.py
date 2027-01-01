"""La frise : la lignée d'une personne avec tous les événements de chacun."""

from __future__ import annotations

from dataclasses import dataclass, field

from apps.genealogy.models import Event, Person
from apps.genealogy.services.lineage import CenteredTree, centered_tree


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
