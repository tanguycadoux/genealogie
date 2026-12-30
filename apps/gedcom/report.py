"""Rapport d'import, en Python pur (sans Django) : nombres et avertissements.

Les messages ne décrivent que la **forme** du fichier (balise, numéro de ligne, xref),
jamais son contenu (noms, dates, lieux) : le rapport peut être affiché ou copié sans
exposer de données familiales.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Éléments créés, dans l'ordre d'affichage.
PERSONS = "personnes"
UNIONS = "unions"
FILIATIONS = "filiations"
PLACES = "lieux"
EVENTS = "événements"
SOURCES = "sources"
CITATIONS = "citations"
CREATED_ORDER = (PERSONS, UNIONS, FILIATIONS, PLACES, EVENTS, SOURCES, CITATIONS)

# Éléments volontairement laissés de côté.
IGNORED_MEDIA_RECORDS = "enregistrements média (OBJE), à ajouter comme documents"
IGNORED_MEDIA_LINKS = "renvois vers un média (OBJE), à ajouter comme documents"
IGNORED_PLACE_CODES = "codes de lieux (code postal…)"

# Catégories d'avertissements.
HEADER = "En-tête"
UNREADABLE_LINES = "Lignes illisibles"
INSEE_CODES = "Codes INSEE écartés (invalides, sans commune ou en conflit)"
UNINTERPRETED_DATES = "Dates non interprétées (conservées telles quelles)"
CUSTOM_TAGS = "Balises personnalisées (_XXX) ignorées"
UNSUPPORTED_TAGS = "Balises non prises en charge, ignorées"
DUPLICATE_TAGS = "Balises en double, seule la première est prise"
MISSING_REFERENCES = "Renvois vers un enregistrement absent"
DUPLICATE_XREFS = "Identifiants (xref) en double, enregistrement ignoré"
UNKNOWN_VALUES = "Valeurs non reconnues"
NAMES_WITHOUT_SURNAME = "Noms sans /NOM/ (tout est mis en prénoms)"
SOURCES_WITHOUT_TITLE = "Sources sans titre"
PLACE_FORMAT = "Lieux dont le nombre de parties ne suit pas le FORM de l'en-tête"
INVALID_COORDINATES = "Coordonnées illisibles, ignorées"
CONFLICTING_COORDINATES = "Coordonnées différentes pour un même lieu (première gardée)"
INCONSISTENT_FAMILIES = "Liens familiaux incohérents, ignorés"
TRUNCATED = "Textes trop longs, tronqués"


@dataclass(frozen=True)
class Entry:
    """Un avertissement, localisé dans le fichier."""

    message: str
    line: int | None = None
    xref: str = ""

    def __str__(self) -> str:
        where = ", ".join(
            part for part in (f"ligne {self.line}" if self.line else "", self.xref) if part
        )
        return f"{where} : {self.message}" if where else self.message


@dataclass
class ImportReport:
    created: dict[str, int] = field(default_factory=lambda: dict.fromkeys(CREATED_ORDER, 0))
    ignored: dict[str, int] = field(default_factory=dict)
    warnings: dict[str, list[Entry]] = field(default_factory=dict)

    def add_created(self, label: str, count: int = 1) -> None:
        self.created[label] = self.created.get(label, 0) + count

    def ignore(self, label: str, count: int = 1) -> None:
        self.ignored[label] = self.ignored.get(label, 0) + count

    def warn(self, category: str, message: str, *, line: int | None = None, xref: str = ""):
        self.warnings.setdefault(category, []).append(Entry(message, line, xref))

    @property
    def warning_count(self) -> int:
        return sum(len(entries) for entries in self.warnings.values())

    def format(self, examples: int = 3) -> str:
        """Le rapport en texte, avec au plus ``examples`` exemples par catégorie."""
        lines = ["Éléments créés :"]
        lines += [f"  {label} : {count}" for label, count in self.created.items()]
        if self.ignored:
            lines.append("Ignorés :")
            lines += [f"  {label} : {count}" for label, count in self.ignored.items()]
        if not self.warnings:
            lines.append("Aucun avertissement.")
            return "\n".join(lines)
        lines.append(f"Avertissements ({self.warning_count}) :")
        for category, entries in self.warnings.items():
            lines.append(f"  {category} : {len(entries)}")
            lines += [f"    - {entry}" for entry in entries[:examples]]
            if len(entries) > examples:
                lines.append(f"    … et {len(entries) - examples} autre(s)")
        return "\n".join(lines)
