"""Requêtes de lecture de l'arbre : la porte d'entrée du domaine.

Les autres applications (pages, API, import…) passent par ces fonctions au lieu
d'écrire leurs propres requêtes ORM sur les unions et les filiations : si la
façon de stocker les liens familiaux change, seul ce paquet change (voir
docs/architecture.md). Elles les importent d'ici (``from apps.genealogy import
services``), jamais d'un des fichiers du paquet.

Un fichier par sujet :

- ``relatives`` : parents, enfants, conjoints, frères et sœurs ;
- ``lineage`` : ascendants, descendants, arbre centré sur une personne ;
- ``timeline`` : la frise ;
- ``geography`` : la carte ;
- ``neighbourhood`` : le graphe en réseau ;
- ``profile`` : la fiche d'une personne et les citations ;
- ``kinship_path`` : le lien de parenté entre deux personnes ;
- ``common`` : ce que plusieurs d'entre eux partagent.

Les fonctions ne renvoient que des données : objets du modèle et dataclasses
qui les regroupent, jamais de HTML ni de JSON. Chacune dit dans sa docstring
combien de requêtes SQL elle fait ; ce nombre ne dépend jamais du nombre de
personnes.

Rappel du modèle : un enfant est rattaché par une filiation (biologique,
adoptive…) à une union, qui réunit jusqu'à deux partenaires, chacun pouvant être
inconnu (``None``).
"""

from apps.genealogy.services.common import load_main_events, load_vital_events
from apps.genealogy.services.geography import EventMap, event_map
from apps.genealogy.services.kinship_path import (
    Kinship,
    KinshipLink,
    KinshipStep,
    kinship_between,
)
from apps.genealogy.services.lineage import (
    CenteredTree,
    FamilyTree,
    TreeNode,
    ancestors,
    centered_tree,
    descendants,
)
from apps.genealogy.services.neighbourhood import Network, network
from apps.genealogy.services.profile import (
    ParentUnion,
    PersonProfile,
    UnionDetail,
    person_citations,
    person_profile,
    union_citations,
)
from apps.genealogy.services.relatives import (
    ChildLink,
    ParentLink,
    PartnerLink,
    SiblingKind,
    SiblingLink,
    children,
    parents,
    partners,
    siblings,
    unions_of,
)
from apps.genealogy.services.timeline import Timeline, person_timeline

__all__ = [
    "CenteredTree",
    "ChildLink",
    "EventMap",
    "FamilyTree",
    "Kinship",
    "KinshipLink",
    "KinshipStep",
    "Network",
    "ParentLink",
    "ParentUnion",
    "PartnerLink",
    "PersonProfile",
    "SiblingKind",
    "SiblingLink",
    "Timeline",
    "TreeNode",
    "UnionDetail",
    "ancestors",
    "centered_tree",
    "children",
    "descendants",
    "event_map",
    "kinship_between",
    "load_main_events",
    "load_vital_events",
    "network",
    "parents",
    "partners",
    "person_citations",
    "person_profile",
    "person_timeline",
    "siblings",
    "union_citations",
    "unions_of",
]
