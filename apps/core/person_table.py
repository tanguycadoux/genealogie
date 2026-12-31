"""Les lignes du tableau des personnes (#82) : ce qu'on sait de chaque naissance et de
chaque décès, ce qui le prouve et ce qui manque.

Faute de naissance, le baptême la remplace ; faute de décès, l'inhumation. Une personne née
il y a moins de :data:`LIFETIME` ans, sans décès ni inhumation connus, est peut-être en
vie : son décès n'est pas un manque.
"""

from dataclasses import dataclass
from datetime import date

from apps.documents import services as document_services
from apps.genealogy.models import Citation, Event, Person, normalize_search_text

LIFETIME = 100

# (valeur de ``?tri=``, intitulé de la colonne), dans l'ordre du tableau.
COLUMNS = (
    ("nom", "Personne"),
    ("naissance", "Naissance"),
    ("preuve_naissance", "Preuve de la naissance"),
    ("deces", "Décès"),
    ("preuve_deces", "Preuve du décès"),
    ("documents", "Documents"),
)


@dataclass(frozen=True)
class Proof:
    citation: Citation
    document: document_services.CitationDocument | None  # None : source sans fichier


@dataclass(frozen=True)
class Vital:
    """La naissance ou le décès d'une personne."""

    event: Event | None
    substitute: str  # « bapt. » ou « inh. » quand l'événement en tient lieu
    proofs: tuple[Proof, ...]
    alive: bool = False  # pas de décès, et la personne est peut-être en vie

    @property
    def is_incomplete(self) -> bool:
        if self.alive:
            return False
        return self.event is None or not self.event.date or self.event.place is None

    @property
    def is_unproven(self) -> bool:
        return not self.alive and not self.proofs

    @property
    def date_key(self) -> int | None:
        return None if self.event is None else self.event.date_sort

    @property
    def proof_rank(self) -> int | None:
        """Pour le tri : rien, puis une source sans fichier, puis un document."""
        if self.alive:
            return None
        if not self.proofs:
            return 0
        return 2 if any(proof.document for proof in self.proofs) else 1


@dataclass(frozen=True)
class Row:
    person: Person
    birth: Vital
    death: Vital
    documents: int

    @property
    def is_incomplete(self) -> bool:
        return self.birth.is_incomplete or self.death.is_incomplete

    @property
    def is_unproven(self) -> bool:
        return self.birth.is_unproven or self.death.is_unproven


def _says_something(event: Event | None) -> bool:
    return event is not None and bool(event.date or event.place or event.citations.all())


def _choose(person: Person, kind, fallback_kind, abbreviation: str):
    """L'événement montré, son type et l'abréviation s'il tient lieu de ``kind``. Un
    événement vide (« décédé », sans rien d'autre) cède la place à son remplaçant s'il
    dit quelque chose."""
    event, fallback = person.main_event(kind), person.main_event(fallback_kind)
    if _says_something(event) or (event is not None and not _says_something(fallback)):
        return event, kind, ""
    if fallback is not None:
        return fallback, fallback_kind, abbreviation
    return None, kind, ""


def _citations(person: Person, kind) -> list[Citation]:
    """Les citations de tous les événements ``kind`` : des sources peuvent se contredire."""
    return [
        citation
        for event in person._main_events
        if event.kind == kind
        for citation in event.citations.all()
    ]


def _may_be_alive(birth: Event | None, today: date) -> bool:
    if birth is None or birth.date_min is None:
        return False
    return birth.date_min.year > today.year - LIFETIME


def build_rows(people: list[Person], today: date) -> list[Row]:
    """Une ligne par personne. Les événements et leurs citations doivent être chargés
    (:func:`apps.genealogy.services.load_vital_events`). Deux requêtes, quel que soit le
    nombre de personnes."""
    chosen = []
    for person in people:
        birth = _choose(person, Event.Kind.BIRTH, Event.Kind.BAPTISM, "bapt.")
        death = _choose(person, Event.Kind.DEATH, Event.Kind.BURIAL, "inh.")
        chosen.append(
            (person, birth, _citations(person, birth[1]), death, _citations(person, death[1]))
        )
    documents = document_services.citation_documents(
        [citation for _, _, born, _, died in chosen for citation in born + died]
    )
    counts = document_services.person_document_counts()

    def proofs(citations):
        return tuple(Proof(c, documents.get(c.pk)) for c in citations)

    rows = []
    for person, birth, born, death, died in chosen:
        alive = death[0] is None and _may_be_alive(birth[0], today)
        rows.append(
            Row(
                person,
                Vital(birth[0], birth[2], proofs(born)),
                Vital(death[0], death[2], proofs(died), alive=alive),
                counts.get(person.pk, 0),
            )
        )
    return rows


def place_names(rows: list[Row]) -> list[str]:
    """Les lieux des naissances et des décès, et leurs lieux englobants, pour les
    suggestions du filtre."""
    names = {
        place.name
        for row in rows
        for vital in (row.birth, row.death)
        if vital.event and vital.event.place
        for place in vital.event.place.hierarchy()
    }
    return sorted(names, key=normalize_search_text)


SORT_KEYS = {
    "nom": lambda row: _surname_first(row.person),
    "naissance": lambda row: row.birth.date_key,
    "preuve_naissance": lambda row: row.birth.proof_rank,
    "deces": lambda row: row.death.date_key,
    "preuve_deces": lambda row: row.death.proof_rank,
    "documents": lambda row: row.documents,
}


def _surname_first(person: Person) -> tuple[str, str]:
    # Sans nom de famille : en dernier, comme les autres valeurs absentes.
    surname = normalize_search_text(person.surname) or "\uffff"
    return surname, normalize_search_text(person.given_names)


def sort_rows(rows: list[Row], sort: str, descending: bool) -> list[Row]:
    """Les lignes triées par la colonne ``sort`` ; les valeurs absentes toujours en
    dernier, et à valeur égale par nom."""
    key = SORT_KEYS[sort]
    rows = sorted(rows, key=lambda row: (_surname_first(row.person), row.person.pk))
    known = [row for row in rows if key(row) is not None]
    known.sort(key=key, reverse=descending)
    return known + [row for row in rows if key(row) is None]
