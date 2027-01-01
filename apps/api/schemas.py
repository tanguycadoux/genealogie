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
EventKind = Literal[
    "birth",
    "baptism",
    "death",
    "burial",
    "occupation",
    "marriage_banns",
    "marriage_contract",
    "marriage",
    "divorce",
    "residence",
    "other",
]
SiblingKind = Literal["full", "half", "adoptive", "uncertain"]
PlaceKind = Literal["country", "region", "department", "municipality", "locality", "other"]
CoordinatesSource = Literal["manual", "imported", "geocoded"]
ParticipantRole = Literal["witness", "godfather", "godmother", "informant", "officiant", "other"]
Branch = Literal["ancestors", "descendants"]
KinshipKind = Literal["same", "partner", "blood", "alliance", "none"]
LinkKind = Literal["partner", "blood", "alliance"]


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
        description="Type d'événement : naissance, baptême, décès, inhumation, profession, "
        "publication des bans, contrat de mariage, mariage, divorce, résidence ou autre. "
        "Pour la naissance d'une personne (``birth`` de son résumé), « baptism » indique "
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


class Depth(Schema):
    """Nombre de générations connues de part et d'autre de la personne centrale."""

    ancestors: int = Field(description="Générations d'ascendants connues.")
    descendants: int = Field(description="Générations de descendants connues.")


class Tree(Schema):
    """Arbre centré sur une personne : ascendants, descendants, leurs unions et partenaires."""

    root: int = Field(description="Identifiant de la personne centrale.")
    ancestors: int = Field(description="Nombre de générations d'ascendants demandé.")
    descendants: int = Field(description="Nombre de générations de descendants demandé.")
    siblings: bool = Field(description="Vrai si la fratrie de la personne centrale est incluse.")
    depth: Depth | None = Field(
        None,
        description="Générations connues, au-delà même de celles demandées ; seulement avec "
        "``profondeur=true``, null sinon.",
    )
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


# Frise


class Event(EventSummary):
    """Un événement de la frise ou de la carte : son résumé, son identifiant et sa précision."""

    id: int
    description: str = Field(
        description="Précision libre : intitulé de la profession, nature d'un événement "
        "« other »… ; vide sinon."
    )


class TimelinePerson(PersonSummary):
    """Une personne de la frise : son résumé, sa génération et tous ses événements.

    ``birth`` et ``death`` (hérités du résumé) donnent le début et la fin de vie déduits :
    naissance ou à défaut baptême, décès ou à défaut inhumation.
    """

    generations: list[int] = Field(
        description="Générations relatives à la personne centrale, triées, comme dans "
        "l'arbre : 0 pour elle, positives pour les ascendants (+1 parents, +2 "
        "grands-parents…), négatives pour les descendants (−1 enfants, −2 petits-enfants…). "
        "Plusieurs valeurs si la personne est atteinte par plusieurs chemins (implexe). "
        "Vide pour un conjoint hors lignée."
    )
    implex: bool = Field(
        description="Vrai si la personne est atteinte par plusieurs chemins (implexe)."
    )
    events: list[Event] = Field(
        description="Tous les événements dont la personne est le sujet, en ordre "
        "chronologique (``date.sort``), puis ceux dont la date est non interprétée ou "
        "absente, dans l'ordre de saisie. Vide pour un conjoint hors lignée si "
        "``partner_events`` est faux."
    )


class TimelineUnion(Union):
    """Une union de la frise : l'union et tous ses événements."""

    events: list[Event] = Field(
        description="Tous les événements de l'union (bans, contrat, mariage, divorce…), dans "
        "le même ordre que ceux des personnes."
    )


class TimeSpan(Schema):
    """L'étendue dans le temps des événements de la frise, pour régler l'axe."""

    start: str | None = Field(
        description="Plus petite borne connue (``min``, ou à défaut ``max``) parmi toutes les "
        "dates interprétées, en ISO AAAA-MM-JJ ; null si aucune.",
        examples=["1820-03-03"],
    )
    end: str | None = Field(
        description="Plus grande borne connue (``max``, ou à défaut ``min``) parmi toutes les "
        "dates interprétées, en ISO AAAA-MM-JJ ; null si aucune.",
        examples=["1990-12-31"],
    )
    undated: int = Field(
        description="Nombre d'événements de la frise sans date utilisable : absente ou non "
        "interprétée. Ils figurent quand même dans les listes."
    )


class Timeline(Schema):
    """Frise : l'ascendance et la descendance d'une personne, avec tous les événements
    de chacun."""

    root: int = Field(description="Identifiant de la personne centrale.")
    ancestors: int = Field(description="Nombre de générations d'ascendants demandé.")
    descendants: int = Field(description="Nombre de générations de descendants demandé.")
    depth: Depth | None = Field(
        None,
        description="Générations connues, au-delà même de celles demandées ; seulement avec "
        "``profondeur=true``, null sinon.",
    )
    partner_events: bool = Field(
        description="Vrai si les événements des conjoints hors lignée sont inclus."
    )
    span: TimeSpan = Field(description="Étendue dans le temps, pour l'axe.")
    persons: list[TimelinePerson] = Field(
        description="La personne centrale, ses ascendants, ses descendants et leurs conjoints, "
        "chacun une seule fois, "
        "par id croissant."
    )
    unions: list[TimelineUnion] = Field(
        description="Toutes les unions des personnes de la lignée, par id croissant : celles "
        "qui relient les générations, les remariages et les unions sans enfant."
    )
    filiations: list[Filiation] = Field(
        description="Liens enfant → union de la lignée, triés par union puis enfant : "
        "ils rattachent chaque personne à ses parents."
    )


# Carte


class MapPlace(Place):
    """Un lieu localisé de la carte : coordonnées, nom complet et niveau."""

    full_name: str = Field(
        description="Nom suivi des lieux englobants : « Brest, Finistère, Bretagne, France »."
    )
    kind: PlaceKind | None = Field(
        description="Niveau : pays, région, département, commune, lieu-dit ou autre ; null "
        "si inconnu."
    )
    latitude: float = Field(description="Latitude en degrés décimaux (WGS 84).")
    longitude: float = Field(description="Longitude en degrés décimaux (WGS 84).")
    coordinates_source: CoordinatesSource = Field(
        description="Origine des coordonnées : saisies à la main, importées du GEDCOM ou géocodées."
    )


class Participant(Schema):
    """Une personne présente à un événement, autre que son sujet : témoin, parrain…"""

    person: int = Field(description="Identifiant de la personne (dans ``persons``).")
    role: ParticipantRole = Field(
        description="Rôle : témoin, parrain, marraine, déclarant, officiant ou autre."
    )
    description: str = Field(
        description="Précision, par exemple le lien avec le sujet ; vide sinon."
    )


class MapEvent(Event):
    """Un événement de la carte : où il s'est passé, où il est placé, et qui il concerne."""

    person: int | None = Field(
        description="Identifiant de la personne sujet (dans ``persons``) ; null si le sujet "
        "est une union."
    )
    union: int | None = Field(
        description="Identifiant de l'union sujet (dans ``unions``) ; null si le sujet est "
        "une personne."
    )
    participants: list[Participant] = Field(
        description="Autres personnes présentes (témoins, parrain…), par rôle."
    )
    located_at: int = Field(
        description="Identifiant du lieu (dans ``places``) où l'événement est placé sur la "
        "carte : son lieu (``place``) s'il a des coordonnées, sinon le lieu englobant le "
        "plus proche qui en a."
    )
    approximate: bool = Field(
        description="Vrai si ``located_at`` est un lieu englobant (par exemple le "
        "département d'une commune sans coordonnées) : la position est approchée."
    )


class MapFiliation(Filiation):
    """Le rattachement d'un enfant né sur la carte, avec ses parents connus."""

    parents: list[int] = Field(
        description="Partenaires connus de l'union (dans ``persons``), dans l'ordre de saisie."
    )


class MapFilter(Schema):
    """Le filtre appliqué à la carte."""

    person: int = Field(description="Identifiant de la personne de départ.")
    branch: Branch | None = Field(
        description="Branche : ascendants, descendants, ou null pour les deux."
    )
    generations: int = Field(description="Nombre de générations parcourues dans la branche.")
    depth: int | None = Field(
        None,
        description="Générations connues dans la branche (la plus longue des deux sans "
        "``branch``) ; seulement avec ``profondeur=true``, null sinon.",
    )


class MapSummary(Schema):
    """Décompte des événements, sur la carte ou non."""

    located: int = Field(description="Événements placés sur la carte (``events``).")
    approximate: int = Field(
        description="Parmi eux, ceux placés sur un lieu englobant (``approximate``)."
    )
    without_place: int = Field(description="Événements sans lieu : pas sur la carte.")
    without_coordinates: int = Field(
        description="Événements dont ni le lieu, ni aucun lieu englobant n'a de coordonnées : "
        "pas sur la carte."
    )
    limit: int = Field(description="Nombre d'événements avec un lieu examinés au plus.")
    truncated: bool = Field(
        description="Vrai si la limite est atteinte : les événements les plus récents, au-delà, "
        "manquent (et ne sont pas comptés dans ``without_coordinates``)."
    )


class Map(Schema):
    """Carte : les lieux localisés et les événements qui s'y rattachent.

    Pour retracer le parcours d'une personne, prendre dans ``events`` (déjà en ordre
    chronologique) ceux dont elle est le sujet (``person``), ou dont l'union sujet
    (``union``) la compte parmi ses partenaires, et suivre leurs ``located_at``.
    """

    filter: MapFilter | None = Field(description="Filtre appliqué ; null pour toute la base.")
    places: list[MapPlace] = Field(
        description="Lieux où au moins un événement est placé, chacun une seule fois, par id "
        "croissant."
    )
    events: list[MapEvent] = Field(
        description="Événements placés sur la carte, en ordre chronologique (``date.sort``), "
        "puis ceux dont la date est non interprétée ou absente, dans l'ordre de saisie."
    )
    persons: list[PersonSummary] = Field(
        description="Personnes référencées par les événements (sujets, partenaires des unions "
        "sujets, participants, parents des ``filiations``), chacune une seule fois, par id "
        "croissant."
    )
    unions: list[Union] = Field(
        description="Unions sujets d'un événement, chacune une seule fois, par id croissant."
    )
    filiations: list[MapFiliation] = Field(
        description="Filiations des personnes dont la naissance ou le baptême est dans "
        "``events``, triées par enfant puis union."
    )
    summary: MapSummary = Field(description="Décompte des événements.")


# Graphe en réseau

#: Positions au plus par écriture (même valeur que apps.layouts.services.MAX_BATCH,
#: vérifié par les tests).
MAX_POSITIONS = 5000
#: Coordonnée la plus grande, en valeur absolue (même valeur que
#: apps.layouts.models.MAX_COORDINATE, vérifié par les tests).
MAX_COORDINATE = 1_000_000


class NetworkPosition(Schema):
    """La place enregistrée d'une personne dans le graphe en réseau.

    Un seul plan pour tout le réseau, quelle que soit la personne centrale : l'année en
    cours est à l'origine, chaque personne d'autant plus loin qu'elle est née il y a
    longtemps. Unités du dessin (un pixel au zoom 1).
    """

    x: float = Field(description="Abscisse.")
    y: float = Field(description="Ordonnée, vers le bas.")


class NetworkPerson(PersonSummary):
    """Une personne du graphe en réseau : son résumé et sa distance à la personne centrale."""

    degree: int | None = Field(
        description="Distance à la personne centrale, en degrés : nombre de sauts familiaux "
        "(vers un parent, un enfant ou un conjoint) par le plus court chemin. 0 pour elle, "
        "1 pour ses parents, enfants et conjoints, 2 pour ses grands-parents, frères et "
        "sœurs, beaux-parents… null pour toute la base (sans personne centrale)."
    )
    expandable: bool = Field(
        description="Vrai si la personne a un parent, un enfant ou un conjoint hors du "
        "réseau (au-delà des degrés demandés, ou écarté par la limite) : la recentrer sur "
        "elle, ou augmenter les degrés, en montrerait davantage."
    )
    position: NetworkPosition | None = Field(
        None,
        description="Sa place enregistrée dans le graphe (voir ``PUT /reseau/positions``) ; "
        "null si elle n'en a pas.",
    )


class Network(Schema):
    """Graphe en réseau : le voisinage d'une personne sur quelques degrés, ou toute la base.

    Même graphe normalisé que l'arbre : les unions relient leurs partenaires, les
    filiations relient un enfant à l'union dont il est issu. Un lien n'est donné que si
    ses deux bouts sont dans le réseau.
    """

    root: int | None = Field(
        description="Identifiant de la personne centrale ; null pour toute la base."
    )
    degrees: int | None = Field(
        description="Nombre de degrés demandé autour de la personne centrale ; null pour "
        "toute la base."
    )
    depth: int | None = Field(
        None,
        description="Degré de la personne reliée la plus éloignée, au-delà même des degrés "
        "demandés ; seulement avec ``profondeur=true``, null sinon.",
    )
    limit: int = Field(description="Nombre de personnes au plus.")
    truncated: bool = Field(
        description="Vrai si la limite est atteinte : les personnes les plus éloignées "
        "(pour toute la base : les dernières saisies, par id) manquent."
    )
    persons: list[NetworkPerson] = Field(
        description="Les personnes du réseau, chacune une seule fois, par id croissant."
    )
    unions: list[Union] = Field(
        description="Les unions dont tous les partenaires connus sont dans le réseau (au "
        "moins un enfant du réseau si aucun partenaire n'est connu), par id croissant, sans "
        "enfant comprises."
    )
    filiations: list[Filiation] = Field(
        description="Liens enfant → union dont l'enfant et l'union sont dans le réseau, "
        "toutes natures confondues, triés par union puis enfant."
    )


class PositionInput(Schema):
    """Une position à enregistrer."""

    person: int = Field(ge=1, description="Identifiant de la personne.")
    x: float = Field(
        ge=-MAX_COORDINATE, le=MAX_COORDINATE, allow_inf_nan=False, description="Abscisse."
    )
    y: float = Field(
        ge=-MAX_COORDINATE, le=MAX_COORDINATE, allow_inf_nan=False, description="Ordonnée."
    )


class PositionsUpdate(Schema):
    """Un lot de positions à enregistrer."""

    positions: list[PositionInput] = Field(
        max_length=MAX_POSITIONS,
        description=f"Au plus {MAX_POSITIONS} positions ; pour une personne présente "
        f"plusieurs fois, la dernière l'emporte.",
    )


class PositionsSaved(Schema):
    """Résultat d'une écriture de positions."""

    saved: int = Field(description="Nombre de positions écrites (créées ou remplacées).")
    unknown: list[int] = Field(description="Identifiants inconnus, ignorés.")


class PositionsDeleted(Schema):
    """Résultat d'un effacement de positions."""

    deleted: int = Field(description="Nombre de positions effacées.")


class KinshipLink(Schema):
    """Un des liens qui unissent deux personnes."""

    kind: LinkKind = Field(
        description="Conjoints (partner), ancêtres communs, adoption comprise (blood), ou alliance."
    )
    label: str = Field(
        description="Nom du lien, accordé avec la première personne : « femme », « grand-tante », "
        "« cousine germaine du mari »."
    )
    ancestors: list[int] = Field(
        description="Ancêtres communs d'un lien de sang (un couple ou un seul) ; vide sinon."
    )


class KinshipStep(Schema):
    """Une étape du chemin entre les deux personnes."""

    persons: list[int] = Field(
        description="La personne de l'étape, ou les deux parents communs d'où le chemin redescend."
    )
    relation: str | None = Field(
        description="Ce qu'elle est pour la précédente (« père », « femme », « fille "
        "adoptive ») ; « parents » pour le couple ; null pour la première."
    )


class Kinship(Schema):
    """Le lien de parenté entre deux personnes, et le chemin qui les relie.

    Même graphe normalisé que l'arbre : ``persons``, ``unions`` et ``filiations`` du
    chemin ; ``chain`` en donne l'ordre.
    """

    person: int = Field(description="La personne dont on dit le lien.")
    other: int = Field(description="Celle à qui elle est liée.")
    kind: KinshipKind = Field(
        description="Nature du lien le plus direct : la même personne (same), conjoints "
        "(partner), sang ou adoption (blood), alliance, ou aucun lien connu (none)."
    )
    sentence: str = Field(
        description="Le lien en une phrase : « Marie DUPONT est la grand-tante de Paul MARTIN. »"
    )
    links: list[KinshipLink] = Field(
        description="Tous les liens, le plus direct d'abord : plusieurs pour des cousins mariés."
    )
    chain: list[KinshipStep] = Field(
        description="Le chemin du lien le plus direct, de ``person`` à ``other`` ; vide sans lien."
    )
    persons: list[PersonSummary] = Field(
        description="Les personnes du chemin et les partenaires des unions traversées, par id."
    )
    unions: list[Union] = Field(description="Les unions traversées, par id.")
    filiations: list[Filiation] = Field(
        description="Les filiations traversées, triées par union puis enfant."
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
