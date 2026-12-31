"""Les filtres par colonne du tableau des personnes (#82), lus dans l'adresse de la page.

Un paramètre absent, vide ou inconnu ne filtre rien. Les filtres se cumulent. Les colonnes
de la naissance ont le préfixe ``n_``, leurs preuves ``pn_`` ; le décès, ``d_`` et ``pd_``.
"""

from dataclasses import dataclass
from datetime import date

from apps.core.person_table import Row, Vital
from apps.genealogy.dates import InvalidDateError, Precision, Qualifier, parse_date
from apps.genealogy.models import Citation, Person, normalize_search_text

# (valeur, intitulé) des listes déroulantes.
SEXES = (("M", "Homme"), ("F", "Femme"), ("autre", "Autre ou inconnu"))
STATES = (
    ("complet", "Date et lieu connus"),
    ("absent", "Rien de connu"),
    ("sans_date", "Date manquante"),
    ("sans_lieu", "Lieu manquant"),
    ("imprecise", "Date imprécise (pas au jour près)"),
)
ALIVE_STATE = ("en_vie", "En vie ?")
PROOFS = (
    ("avec", "Avec preuve"),
    ("document", "Avec un document"),
    ("source", "Source sans fichier"),
    ("aucune", "Sans preuve"),
)
CONFIDENCES = tuple((str(value), label) for value, label in Citation.Confidence.choices)
DOCUMENTS = (("avec", "Au moins un"), ("sans", "Aucun"))


@dataclass(frozen=True)
class DateFilter:
    start: date | None = None  # « du »
    end: date | None = None  # « au »
    exact: tuple[date, date] | None = None  # « le » : premier et dernier jour

    def __bool__(self):
        return any((self.start, self.end, self.exact))

    def matches(self, value) -> bool:
        if not self:
            return True
        if not value or not value.is_interpreted:
            return False
        if (self.start or self.end) and not value.may_overlap(self.start, self.end):
            return False
        if self.exact is None:
            return True
        first, last = self.exact
        return (
            value.qualifier is Qualifier.EXACT
            and first <= value.start.first_day
            and value.start.last_day <= last
        )


@dataclass(frozen=True)
class VitalFilter:
    """Filtres d'une naissance ou d'un décès, et de ses preuves."""

    dates: DateFilter
    place: str  # texte cherché dans le lieu et ses lieux englobants
    state: str
    proof: str
    confidence: str

    def matches(self, vital: Vital) -> bool:
        event = vital.event
        if not self.dates.matches(event.date if event else None):
            return False
        if self.place and not (
            event and event.place and self.place in normalize_search_text(str(event.place))
        ):
            return False
        return self._matches_state(vital) and self._matches_proof(vital)

    def _matches_state(self, vital: Vital) -> bool:
        event = vital.event
        match self.state:
            case "complet":
                return bool(event and event.date and event.place)
            case "absent":
                return event is None and not vital.alive
            case "sans_date":
                return not vital.alive and not (event and event.date)
            case "sans_lieu":
                return not vital.alive and not (event and event.place)
            case "imprecise":
                value = event.date if event else None
                return bool(value) and not (
                    value.qualifier is Qualifier.EXACT and value.precision is Precision.DAY
                )
            case "en_vie":
                return vital.alive
        return True

    def _matches_proof(self, vital: Vital) -> bool:
        if self.proof == "aucune":
            # Sans preuve, il n'y a pas de confiance à chercher.
            return vital.is_unproven and not self.confidence
        if not self.proof and not self.confidence:
            return True
        # Les deux filtres portent sur la même preuve.
        return any(
            (self.proof != "document" or proof.document)
            and (self.proof != "source" or not proof.document)
            and (not self.confidence or str(proof.citation.confidence) == self.confidence)
            for proof in vital.proofs
        )


@dataclass(frozen=True)
class ColumnFilters:
    sex: str
    birth: VitalFilter
    death: VitalFilter
    documents: str
    errors: tuple[str, ...]  # dates non comprises, ignorées

    def matches(self, row: Row) -> bool:
        if self.sex:
            sex = row.person.sex
            known = sex in (Person.Sex.MALE, Person.Sex.FEMALE)
            if (self.sex == "autre" and known) or (self.sex != "autre" and sex != self.sex):
                return False
        if self.documents and (self.documents == "avec") != bool(row.documents):
            return False
        return self.birth.matches(row.birth) and self.death.matches(row.death)


# Les paramètres de chaque colonne (clés de person_table.COLUMNS).
PARAMETERS = {
    "nom": ("sexe",),
    "naissance": ("n_du", "n_au", "n_le", "n_lieu", "n_etat"),
    "preuve_naissance": ("pn_type", "pn_confiance"),
    "deces": ("d_du", "d_au", "d_le", "d_lieu", "d_etat"),
    "preuve_deces": ("pd_type", "pd_confiance"),
    "documents": ("documents",),
}


def read_filters(params) -> ColumnFilters:
    errors = []

    def text(name):
        return params.get(name, "")[:200].strip()

    def choice(name, choices):
        value = text(name)
        return value if value in dict(choices) else ""

    def period(name):
        """Premier et dernier jour d'une date saisie (« 1850 », « 12/03/1850 »…)."""
        value = text(name)
        if not value:
            return None
        try:
            parsed = parse_date(value)
        except InvalidDateError:
            parsed = None
        if parsed is None or parsed.qualifier is not Qualifier.EXACT:
            errors.append(value)
            return None
        return parsed.start.first_day, parsed.start.last_day

    def vital(prefix, proof_prefix, states):
        start, end = period(f"{prefix}_du"), period(f"{prefix}_au")
        return VitalFilter(
            DateFilter(start and start[0], end and end[1], period(f"{prefix}_le")),
            normalize_search_text(text(f"{prefix}_lieu")),
            choice(f"{prefix}_etat", states),
            choice(f"{proof_prefix}_type", PROOFS),
            choice(f"{proof_prefix}_confiance", CONFIDENCES),
        )

    return ColumnFilters(
        choice("sexe", SEXES),
        vital("n", "pn", STATES),
        vital("d", "pd", (*STATES, ALIVE_STATE)),
        choice("documents", DOCUMENTS),
        tuple(errors),
    )
