"""Le contrat JSON de l'API, version 1 : la seule chose que les affichages connaissent.

Chaque classe est un schéma de la documentation OpenAPI (``/api/v1/docs``), sous le
même nom ; les descriptions des champs y figurent. Ce module ne dépend pas du domaine
(vérifié par ``lint-imports``) : les valeurs possibles (sexe, types d'union…) sont
recopiées ici, et un test vérifie qu'elles couvrent toujours celles du domaine.

Le graphe est **normalisé** : des listes à plat de personnes, d'unions et de filiations,
reliées par leurs identifiants. Une personne atteinte par deux chemins (implexe)
n'apparaît donc qu'une fois.

Faire évoluer le contrat (voir docs/architecture.md) :

- **ajouter** un champ ou une valeur possible reste dans la version 1 : les affichages
  ignorent ce qu'ils ne connaissent pas ;
- **retirer, renommer ou changer le sens** d'un champ est un changement incompatible :
  il demande une version 2 (``/api/v2/``), ou d'adapter les affichages dans la même PR.

Dans les deux cas, les tests du contrat (``apps/api/tests/``) échouent : c'est voulu.
"""

from typing import Literal

from ninja import Field, Schema

Sex = Literal["M", "F", "X", "U"]
Qualifier = Literal[
    "exact",
    "about",
    "estimated",
    "calculated",
    "before",
    "after",
    "between",
    "from_to",
    "from",
    "to",
    "uninterpreted",
]
Precision = Literal["year", "month", "day"]
UnionKind = Literal["marriage", "civil_partnership", "cohabitation", "other", "unknown"]
FiliationKind = Literal["biological", "adopted", "foster", "other", "unknown"]
EventKind = Literal["birth", "baptism", "death", "burial", "marriage"]
SiblingKind = Literal["full", "half", "adoptive", "uncertain"]


class Date(Schema):
    """Une date généalogique, éventuellement incertaine (« vers 1850 », « avant 1900 »…)."""

    text: str = Field(
        description="Forme française lisible : « 3 mars 1901 », « vers 1850 », « entre 1820 et "
        "1825 »… Pour une date non interprétée, le texte saisi tel quel."
    )
    gedcom: str = Field(
        description="Forme GEDCOM 5.5.1 : « 3 MAR 1901 », « ABT 1850 », « BET 1820 AND 1825 »…"
    )
    interpreted: bool = Field(
        description="Faux pour une date non interprétée (autre calendrier, texte libre) : "
        "elle n'a alors ni bornes, ni clé de tri, ni précision."
    )
    qualifier: Qualifier = Field(
        description="Qualificatif : exact, vers (about), estimé, calculé, avant, après, "
        "entre (between : un instant mal connu dans l'intervalle), de … à (from_to : une "
        "période), à partir de (from), jusqu'à (to), non interprétée (uninterpreted)."
    )
    precision: Precision | None = Field(
        description="Précision de la (première) date : année, mois ou jour ; null si non "
        "interprétée."
    )
    min: str | None = Field(
        description="Plus petite date possible, en ISO AAAA-MM-JJ ; null si pas de borne "
        "(« avant 1900 ») ou non interprétée. « vers » élargit de 5 ans de chaque côté.",
        examples=["1845-01-01"],
    )
    max: str | None = Field(
        description="Plus grande date possible, en ISO AAAA-MM-JJ ; null si pas de borne "
        "(« après 1820 ») ou non interprétée.",
        examples=["1855-12-31"],
    )
    sort: int | None = Field(
        description="Clé de tri entière (ordre chronologique, incertitude comprise) ; null "
        "si non interprétée (ces dates se trient en dernier). Sans signification propre : "
        "seul l'ordre compte."
    )


class Place(Schema):
    """Un lieu, réduit à son nom (sans les lieux englobants)."""

    id: int
    name: str = Field(description="Nom du lieu seul : « Brest », pas « Brest, Finistère ».")


class EventSummary(Schema):
    """Résumé d'un événement : son type, sa date et son lieu."""

    kind: EventKind = Field(
        description="Type d'événement. Pour la naissance d'une personne, « baptism » indique "
        "que le baptême remplace une naissance inconnue ; de même « burial » pour le décès."
    )
    date: Date | None = Field(description="Date ; null si inconnue.")
    place: Place | None = Field(description="Lieu ; null si inconnu.")


class PersonSummary(Schema):
    """Résumé d'une personne : identité, naissance et décès."""

    id: int
    surname: str = Field(description="Nom de famille (de naissance) ; vide si inconnu.")
    given_names: str = Field(description="Prénoms ; vide si inconnus.")
    display_name: str = Field(
        description="Nom affiché : prénoms puis NOM en capitales, « (sans nom) » si les deux "
        "sont vides."
    )
    sex: Sex = Field(description="Sexe : M, F, X (autre) ou U (inconnu), comme en GEDCOM.")
    birth: EventSummary | None = Field(
        description="Naissance, ou à défaut baptême (voir ``kind``) ; null si aucun des deux."
    )
    death: EventSummary | None = Field(
        description="Décès, ou à défaut inhumation (voir ``kind``) ; null si aucun des deux."
    )


class TreePerson(PersonSummary):
    """Une personne de l'arbre centré : son résumé et sa place dans l'arbre."""

    generations: list[int] = Field(
        description="Générations relatives à la personne centrale, triées : 0 pour elle, "
        "positives pour les ascendants (+1 parents, +2 grands-parents…), négatives pour les "
        "descendants (−1 enfants, −2 petits-enfants…). Plusieurs valeurs si la personne est "
        "atteinte par plusieurs chemins à des distances différentes. Vide pour un partenaire "
        "hors lignée (conjoint d'un descendant, autre conjoint d'un ascendant). [0] pour "
        "un frère ou une sœur de la personne centrale (voir ``sibling``)."
    )
    sibling: SiblingKind | None = Field(
        description="Pour un frère ou une sœur de la personne centrale (fratrie demandée) : "
        "germain (full), demi- (half), adoptif (adoptive) ou incertain, quand le lien ne "
        "passe que par des filiations de nature inconnue (uncertain). null sinon."
    )
    implex: bool = Field(
        description="Vrai si la personne est atteinte par plusieurs chemins (implexe) : "
        "elle n'apparaît qu'une fois dans la liste, mais à plusieurs places de l'arbre."
    )


class Union(Schema):
    """Une union entre deux partenaires, chacun pouvant être inconnu."""

    id: int
    partners: tuple[int | None, int | None] = Field(
        description="Identifiants des deux partenaires, dans l'ordre de saisie ; null pour "
        "un partenaire inconnu. Tout partenaire connu figure dans la liste des personnes."
    )
    kind: UnionKind = Field(description="Type d'union.")
    marriage: EventSummary | None = Field(description="Mariage ; null si inconnu.")


class Filiation(Schema):
    """Le rattachement d'un enfant à l'union dont il est issu."""

    child: int = Field(description="Identifiant de l'enfant.")
    union: int = Field(description="Identifiant de l'union.")
    kind: FiliationKind = Field(
        description="Nature : biologique, adoptive, d'accueil, autre ou inconnue."
    )


class Tree(Schema):
    """Arbre centré sur une personne : ascendants, descendants, leurs unions et partenaires."""

    root: int = Field(description="Identifiant de la personne centrale.")
    ancestors: int = Field(description="Nombre de générations d'ascendants demandé.")
    descendants: int = Field(description="Nombre de générations de descendants demandé.")
    siblings: bool = Field(description="Vrai si la fratrie de la personne centrale est incluse.")
    persons: list[TreePerson] = Field(
        description="Toutes les personnes de l'arbre, chacune une seule fois, par id croissant."
    )
    unions: list[Union] = Field(
        description="Toutes les unions des personnes de la lignée, par id croissant : celles "
        "qui relient la lignée, les remariages et les unions sans enfant."
    )
    filiations: list[Filiation] = Field(
        description="Liens enfant → union de la lignée, triés par union puis enfant."
    )


class PersonSearch(Schema):
    """Résultat d'une recherche de personnes par le nom."""

    results: list[PersonSummary] = Field(description="Personnes trouvées, par nom.")
    more: bool = Field(description="Vrai si d'autres personnes correspondent au-delà de la limite.")


class Error(Schema):
    """Une erreur : ressource introuvable, accès refusé…"""

    detail: str = Field(description="Message en français.")


class ParameterError(Schema):
    """Un paramètre invalide."""

    parameter: str = Field(description="Nom du paramètre, par exemple « ascendants ».")
    message: str = Field(description="Ce qui ne va pas, en français.")


class ValidationErrors(Schema):
    """Des paramètres invalides (réponse 422)."""

    detail: str = Field(description="Message général, en français.")
    errors: list[ParameterError]
