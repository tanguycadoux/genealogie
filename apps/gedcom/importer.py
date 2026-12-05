"""Conversion d'un arbre GEDCOM (:mod:`apps.gedcom.reader`) en objets du domaine.

Point d'entrée : :func:`import_gedcom`. L'import se fait dans une transaction : tout ou
rien. Il refuse une base qui contient déjà des personnes, sauf ``allow_existing``.

Déroulement, sans requête par personne (pas de N+1) :

1. un parcours du fichier construit en mémoire, sans les enregistrer, les sources, les
   personnes, les unions, les filiations, les événements et les citations, et relève les
   lieux nommés (avec leurs coordonnées) ;
2. les lieux sont créés niveau par niveau (pays, puis régions…), en réutilisant ceux qui
   existent déjà (même nom sous le même lieu englobant) ;
3. le reste est enregistré par ``bulk_create``, type par type. Les colonnes dérivées des
   dates (bornes, clé de tri) sont calculées dès l'affectation de la date à l'événement,
   donc remplies elles aussi.

Ce que le domaine ne sait pas représenter est conservé dans les notes (heure de
naissance, cause de décès, autres noms…) ou signalé dans le rapport. Les médias
(``OBJE``) ne sont pas importés : c'est l'objet de #20, qui pourra relire le fichier et
retrouver personnes et sources par leur ``gedcom_id``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.gedcom import report as r
from apps.gedcom.convert import PlaceLevel, parse_coordinate, parse_name, parse_place_form
from apps.gedcom.convert import split_place as split_place_value
from apps.gedcom.reader import Gedcom, Node
from apps.genealogy.dates import parse_gedcom_date
from apps.genealogy.models import Citation, Event, Filiation, Person, Place, Source, Union


class ImportRefused(Exception):
    """L'import n'a pas été tenté (base non vide, identifiants déjà présents…)."""


def import_gedcom(
    gedcom: Gedcom, *, allow_existing: bool = False, dry_run: bool = False
) -> r.ImportReport:
    """Importe le fichier lu dans la base, en une transaction, et renvoie le rapport.

    - ``allow_existing`` : importer même si la base contient déjà des personnes. Rien
      n'est supprimé ni fusionné : le fichier s'ajoute. Les lieux existants de même nom
      sous le même lieu englobant sont réutilisés. Un identifiant GEDCOM déjà présent
      en base fait toujours refuser l'import (c'est le signe d'un double import).
    - ``dry_run`` : tout importer puis tout annuler, pour lire le rapport.

    Lève :class:`ImportRefused` si l'import n'est pas tenté.
    """
    report = r.ImportReport()
    with transaction.atomic():
        _check_target(gedcom, allow_existing)
        _Importer(gedcom, report).run()
        if dry_run:
            transaction.set_rollback(True)
    return report


def _check_target(gedcom: Gedcom, allow_existing: bool) -> None:
    count = Person.objects.count()
    if count and not allow_existing:
        raise ImportRefused(
            f"La base contient déjà {count} personne(s) : import refusé pour ne pas créer "
            "de doublons. Utiliser --force pour ajouter le fichier aux données existantes."
        )
    if not count and not Union.objects.exists() and not Source.objects.exists():
        return
    clashes = []
    for model, tag in ((Person, "INDI"), (Union, "FAM"), (Source, "SOUR")):
        xrefs = [rec.xref for rec in gedcom.records if rec.tag == tag and rec.xref]
        found = model.objects.filter(gedcom_id__in=xrefs).count() if xrefs else 0
        if found:
            clashes.append(f"{found} {model._meta.verbose_name_plural}")
    if clashes:
        raise ImportRefused(
            "Des identifiants GEDCOM du fichier existent déjà en base ("
            + ", ".join(clashes)
            + ") : ce fichier semble déjà importé."
        )


# Correspondances entre balises GEDCOM et domaine

# Événements d'une personne : balise -> (type, libellé mis en description, ou "")
PERSON_EVENTS = {
    "BIRT": (Event.Kind.BIRTH, ""),
    "BAPM": (Event.Kind.BAPTISM, ""),
    "CHR": (Event.Kind.BAPTISM, ""),
    "DEAT": (Event.Kind.DEATH, ""),
    "BURI": (Event.Kind.BURIAL, ""),
    "OCCU": (Event.Kind.OCCUPATION, ""),
    "RESI": (Event.Kind.RESIDENCE, ""),
    "EVEN": (Event.Kind.OTHER, ""),
    "CREM": (Event.Kind.OTHER, "Crémation"),
    "ADOP": (Event.Kind.OTHER, "Adoption"),
    "CONF": (Event.Kind.OTHER, "Confirmation"),
    "FCOM": (Event.Kind.OTHER, "Première communion"),
    "ORDN": (Event.Kind.OTHER, "Ordination"),
    "BARM": (Event.Kind.OTHER, "Bar-mitsva"),
    "BASM": (Event.Kind.OTHER, "Bat-mitsva"),
    "BLES": (Event.Kind.OTHER, "Bénédiction"),
    "CHRA": (Event.Kind.OTHER, "Baptême adulte"),
    "EMIG": (Event.Kind.OTHER, "Émigration"),
    "IMMI": (Event.Kind.OTHER, "Immigration"),
    "NATU": (Event.Kind.OTHER, "Naturalisation"),
    "CENS": (Event.Kind.OTHER, "Recensement"),
    "PROB": (Event.Kind.OTHER, "Homologation du testament"),
    "WILL": (Event.Kind.OTHER, "Testament"),
    "GRAD": (Event.Kind.OTHER, "Diplôme"),
    "RETI": (Event.Kind.OTHER, "Retraite"),
    "EDUC": (Event.Kind.OTHER, "Études"),
    "RELI": (Event.Kind.OTHER, "Religion"),
    "NATI": (Event.Kind.OTHER, "Nationalité"),
    "TITL": (Event.Kind.OTHER, "Titre"),
    "PROP": (Event.Kind.OTHER, "Possessions"),
    "DSCR": (Event.Kind.OTHER, "Description physique"),
    "CAST": (Event.Kind.OTHER, "Caste"),
}
UNION_EVENTS = {
    "MARR": (Event.Kind.MARRIAGE, ""),
    "MARB": (Event.Kind.MARRIAGE_BANNS, ""),
    "MARC": (Event.Kind.MARRIAGE_CONTRACT, ""),
    "DIV": (Event.Kind.DIVORCE, ""),
    "RESI": (Event.Kind.RESIDENCE, ""),
    "EVEN": (Event.Kind.OTHER, ""),
    "ENGA": (Event.Kind.OTHER, "Fiançailles"),
    "ANUL": (Event.Kind.OTHER, "Annulation"),
    "DIVF": (Event.Kind.OTHER, "Demande de divorce"),
    "MARL": (Event.Kind.OTHER, "Autorisation de mariage"),
    "MARS": (Event.Kind.OTHER, "Accord de mariage"),
    "CENS": (Event.Kind.OTHER, "Recensement"),
}
# Précisions d'un événement gardées dans ses notes : balise -> libellé
EVENT_DETAILS = {"CAUS": "Cause", "AGE": "Âge", "AGNC": "Organisme", "ADDR": "Adresse"}
PEDIGREES = {
    "birth": Filiation.Kind.BIOLOGICAL,
    "adopted": Filiation.Kind.ADOPTED,
    "foster": Filiation.Kind.FOSTER,
    "sealing": Filiation.Kind.OTHER,
}
PLACE_KINDS = {
    PlaceLevel.COUNTRY: Place.Kind.COUNTRY,
    PlaceLevel.REGION: Place.Kind.REGION,
    PlaceLevel.DEPARTMENT: Place.Kind.DEPARTMENT,
    PlaceLevel.MUNICIPALITY: Place.Kind.MUNICIPALITY,
    PlaceLevel.LOCALITY: Place.Kind.LOCALITY,
}
# Balises ignorées sans bruit : dates de modification, identifiants techniques…
SILENT_TAGS = {"CHAN", "RIN", "REFN", "RFN", "AFN", "SUBM", "ANCI", "DESI", "FAMS"}
SILENT_RECORDS = {"HEAD", "TRLR", "SUBM", "SUBN", "REPO"}
SUPPORTED_ENCODINGS = {"UTF-8", "UTF8", "UNICODE", "ASCII"}
UNKNOWN_SOURCE_TITLE = "(source sans titre)"


@dataclass
class _PlaceSpec:
    kind: str
    coordinates: tuple[Decimal, Decimal] | None = None
    insee_code: str = ""


@dataclass
class _Importer:
    gedcom: Gedcom
    report: r.ImportReport
    records: dict[str, Node] = field(default_factory=dict)
    place_form: tuple[PlaceLevel, ...] | None = None
    sources: dict[str, Source] = field(default_factory=dict)
    text_sources: dict[str, Source] = field(default_factory=dict)
    persons: dict[str, Person] = field(default_factory=dict)
    unions: dict[str, Union] = field(default_factory=dict)
    # (xref de l'enfant, xref de la famille) -> (type de filiation, ligne)
    filiations: dict[tuple[str, str], tuple[str, int]] = field(default_factory=dict)
    events: list[Event] = field(default_factory=list)
    event_places: list[tuple[Event, tuple[str, ...]]] = field(default_factory=list)
    citations: list[Citation] = field(default_factory=list)
    places: dict[tuple[str, ...], _PlaceSpec] = field(default_factory=dict)

    # Déroulement

    def run(self) -> None:
        for problem in self.gedcom.problems:
            self.report.warn(r.UNREADABLE_LINES, problem.message, line=problem.line)
        self._read_header()
        self._index_records()
        by_tag: dict[str, list[Node]] = {}
        for record in self.records.values():
            by_tag.setdefault(record.tag, []).append(record)
        for record in by_tag.get("SOUR", []):
            self._source(record)
        for record in by_tag.get("INDI", []):
            self._person(record)
        for record in by_tag.get("FAM", []):
            self._union(record)
        self._save()

    def _read_header(self) -> None:
        head = self.gedcom.head
        if head is None:
            self.report.warn(r.HEADER, "pas d'en-tête HEAD")
            return
        charset = head.value_of("CHAR").strip().upper()
        if charset and charset not in SUPPORTED_ENCODINGS:
            self.report.warn(
                r.HEADER, f"jeu de caractères déclaré {charset}, lu en UTF-8", line=head.line
            )
        version = (gedc.value_of("VERS") if (gedc := head.first("GEDC")) else "").strip()
        if version and not version.startswith("5."):
            self.report.warn(
                r.HEADER, f"GEDCOM {version} : seul le 5.5.1 est pris en charge", line=head.line
            )
        plac = head.first("PLAC")
        if plac is not None and (form := plac.value_of("FORM").strip()):
            self.place_form = parse_place_form(form)

    def _index_records(self) -> None:
        for record in self.gedcom.records:
            if record.tag in SILENT_RECORDS:
                if record.xref:
                    self.records.setdefault(record.xref, record)
                continue
            if record.tag == "OBJE":
                self.report.ignore(r.IGNORED_MEDIA_RECORDS)
                continue
            if record.tag not in ("INDI", "FAM", "SOUR", "NOTE"):
                self._unsupported(record, record.xref)
                continue
            if not record.xref:
                self.report.warn(
                    r.UNKNOWN_VALUES, f"{record.tag} sans identifiant, ignoré", line=record.line
                )
            elif record.xref in self.records:
                self.report.warn(r.DUPLICATE_XREFS, record.tag, line=record.line, xref=record.xref)
            else:
                self.records[record.xref] = record

    # Enregistrements

    def _source(self, node: Node) -> None:
        source = Source(gedcom_id=node.xref)
        notes, title, abbreviation = [], "", ""
        for child in node.children:
            match child.tag:
                case "TITL":
                    title = child.value.strip()
                case "ABBR":
                    abbreviation = child.value.strip()
                case "AUTH":
                    source.author = self._fit(child, child.value.strip(), 255, node.xref)
                case "PUBL":
                    notes.append(f"Publication : {child.value.strip()}")
                case "TEXT":
                    notes.append(f"Texte : {child.value.strip()}")
                case "NOTE":
                    notes.append(self._note_text(child, node.xref))
                case "REPO":
                    self._repository(source, child, node.xref)
                case "DATA":
                    notes += [self._note_text(n, node.xref) for n in child.all("NOTE")]
                case "OBJE":
                    self.report.ignore(r.IGNORED_MEDIA_LINKS)
                case _ if child.tag not in SILENT_TAGS:
                    self._unsupported(child, node.xref)
        title = title or abbreviation
        if not title:
            self.report.warn(r.SOURCES_WITHOUT_TITLE, "SOUR", line=node.line, xref=node.xref)
            title = UNKNOWN_SOURCE_TITLE
        source.title, overflow = _split_title(title)
        source.notes = _join(([overflow] if overflow else []) + notes)
        self.sources[node.xref] = source

    def _repository(self, source: Source, node: Node, xref: str) -> None:
        if node.is_pointer:
            repository = self.records.get(node.value)
            if repository is None:
                self._missing(node, xref)
                name = ""
            else:
                name = repository.value_of("NAME").strip()
        else:
            name = node.value.strip()
        source.repository = self._fit(node, name, 255, xref)
        if call_number := node.value_of("CALN").strip():
            source.call_number = self._fit(node, call_number, 100, xref)

    def _person(self, node: Node) -> None:
        xref = node.xref
        person = Person(gedcom_id=xref)
        self.persons[xref] = person
        notes: list[str] = []
        names = node.all("NAME")
        if names:
            self._main_name(person, names[0], xref, notes)
        for other in names[1:]:
            notes.append(f"Autre nom : {_name_text(other)}")
        for child in node.children:
            tag = child.tag
            if tag == "NAME":
                continue
            if tag == "SEX":
                self._sex(person, child, xref)
            elif tag in PERSON_EVENTS:
                kind, label = PERSON_EVENTS[tag]
                self._event(child, xref, kind, label, person=person)
            elif tag == "FAMC":
                self._famc(child, xref)
            elif tag == "NOTE":
                notes.append(self._note_text(child, xref))
            elif tag == "SOUR":
                self._citation(child, xref, person=person)
            elif tag == "OBJE":
                self.report.ignore(r.IGNORED_MEDIA_LINKS)
            elif tag not in SILENT_TAGS:
                self._unsupported(child, xref)
        person.notes = _join(notes)

    def _main_name(self, person: Person, node: Node, xref: str, notes: list[str]) -> None:
        name = parse_name(node.value)
        given, surname = name.given_names, name.surname
        if given_node := node.first("GIVN"):
            given = given_node.value.strip()
        if surname_node := node.first("SURN"):
            prefix = node.value_of("SPFX").strip()
            surname = " ".join(part for part in (prefix, surname_node.value.strip()) if part)
        if not name.has_surname_marker and surname_node is None and node.value.strip():
            self.report.warn(r.NAMES_WITHOUT_SURNAME, "NAME", line=node.line, xref=xref)
        person.given_names = self._fit(node, given, 200, xref)
        person.surname = self._fit(node, surname, 200, xref)
        for child in node.children:
            match child.tag:
                case "GIVN" | "SURN" | "SPFX" | "TYPE":
                    pass
                case "NICK":
                    notes.append(f"Surnom : {child.value.strip()}")
                case "NPFX":
                    notes.append(f"Titre : {child.value.strip()}")
                case "NSFX":
                    notes.append(f"Suffixe du nom : {child.value.strip()}")
                case "NOTE":
                    notes.append(self._note_text(child, xref))
                case "SOUR":
                    self._citation(child, xref, person=person)
                case _ if child.tag not in SILENT_TAGS:
                    self._unsupported(child, xref)

    def _sex(self, person: Person, node: Node, xref: str) -> None:
        value = node.value.strip().upper()
        if value in Person.Sex.values:
            person.sex = value
        elif value:
            self.report.warn(r.UNKNOWN_VALUES, "SEX", line=node.line, xref=xref)

    def _famc(self, node: Node, xref: str) -> None:
        if not node.is_pointer:
            self.report.warn(r.UNKNOWN_VALUES, "FAMC sans renvoi", line=node.line, xref=xref)
            return
        pedigree = node.value_of("PEDI").strip().lower()
        # Sans PEDI, la filiation est biologique (règle du GEDCOM).
        kind = PEDIGREES.get(pedigree, Filiation.Kind.OTHER) if pedigree else None
        if pedigree and pedigree not in PEDIGREES:
            self.report.warn(r.UNKNOWN_VALUES, "PEDI", line=node.line, xref=xref)
        self.filiations[(xref, node.value)] = (kind or Filiation.Kind.BIOLOGICAL, node.line)
        for child in node.children:
            if child.tag != "PEDI":
                self._unsupported(child, xref)

    def _union(self, node: Node) -> None:
        xref = node.xref
        union = Union(gedcom_id=xref)
        self.unions[xref] = union
        notes: list[str] = []
        seen: set[str] = set()
        for child in node.children:
            tag = child.tag
            if tag in ("HUSB", "WIFE"):
                if tag in seen:
                    self.report.warn(r.DUPLICATE_TAGS, tag, line=child.line, xref=xref)
                    continue
                seen.add(tag)
                partner = self._pointed_person(child, xref)
                setattr(union, "partner1" if tag == "HUSB" else "partner2", partner)
            elif tag == "CHIL":
                if self._pointed_person(child, xref) is not None:
                    self.filiations.setdefault(
                        (child.value, xref), (Filiation.Kind.BIOLOGICAL, child.line)
                    )
            elif tag in UNION_EVENTS:
                kind, label = UNION_EVENTS[tag]
                self._event(child, xref, kind, label, union=union)
                if tag == "MARR":
                    union.kind = Union.Kind.MARRIAGE
            elif tag == "NOTE":
                notes.append(self._note_text(child, xref))
            elif tag == "SOUR":
                self._citation(child, xref, union=union)
            elif tag == "NCHI":
                notes.append(f"Nombre d'enfants : {child.value.strip()}")
            elif tag == "OBJE":
                self.report.ignore(r.IGNORED_MEDIA_LINKS)
            elif tag not in SILENT_TAGS:
                self._unsupported(child, xref)
        if union.partner1 is not None and union.partner1 is union.partner2:
            self.report.warn(
                r.INCONSISTENT_FAMILIES, "même personne en HUSB et WIFE", line=node.line, xref=xref
            )
            union.partner2 = None
        union.notes = _join(notes)

    def _pointed_person(self, node: Node, xref: str) -> Person | None:
        person = self.persons.get(node.value) if node.is_pointer else None
        if person is None:
            self._missing(node, xref)
        return person

    # Événements, lieux, citations, notes

    def _event(self, node, xref, kind, label, *, person=None, union=None) -> None:
        event = Event(kind=kind, person=person, union=union)
        value = node.value.strip()
        # « 1 BIRT Y » : l'événement a eu lieu, date inconnue. Une autre valeur (intitulé
        # d'une profession, d'un EVEN…) va dans la description.
        description = {"label": label, "TYPE": "", "value": "" if value.upper() == "Y" else value}
        notes: list[str] = []
        seen: set[str] = set()
        for child in node.children:
            tag = child.tag
            if tag in ("DATE", "PLAC", "TYPE") and tag in seen:
                self.report.warn(
                    r.DUPLICATE_TAGS, f"{tag} sous {node.tag}", line=child.line, xref=xref
                )
                continue
            seen.add(tag)
            if tag == "DATE":
                self._date(event, child, node.tag, xref, notes)
            elif tag == "PLAC":
                if path := self._place(child, xref):
                    self.event_places.append((event, path))
            elif tag == "TYPE":
                description["TYPE"] = child.value.strip()
            elif tag == "SOUR":
                self._citation(child, xref, event=event)
            elif tag == "NOTE":
                notes.append(self._note_text(child, xref))
            elif tag == "OBJE":
                self.report.ignore(r.IGNORED_MEDIA_LINKS)
            elif tag in EVENT_DETAILS:
                values = [child.value] + [grandchild.value for grandchild in child.children]
                detail = ", ".join(v.strip() for v in values if v.strip())
                notes.append(f"{EVENT_DETAILS[tag]} : {detail}")
            elif tag not in SILENT_TAGS:
                self._unsupported(child, xref)
        text = ", ".join(part for part in description.values() if part)
        event.description = self._fit(node, text, 255, xref)
        event.notes = _join(notes)
        self.events.append(event)

    def _date(self, event: Event, node: Node, event_tag: str, xref: str, notes: list[str]):
        raw = node.value.strip()
        for child in node.children:
            if child.tag == "TIME" and child.value.strip():
                notes.append(f"Heure : {child.value.strip()}")
            else:
                self._unsupported(child, xref)
        if not raw:
            return
        date = parse_gedcom_date(raw)
        if not date.is_interpreted:
            self.report.warn(
                r.UNINTERPRETED_DATES, f"DATE sous {event_tag}", line=node.line, xref=xref
            )
        if len(date.to_gedcom()) > Event._meta.get_field("date").max_length:
            self.report.warn(r.TRUNCATED, "DATE (gardée dans les notes)", line=node.line, xref=xref)
            notes.append(f"Date : {raw}")
            return
        event.date = date

    def _place(self, node: Node, xref: str) -> tuple[str, ...] | None:
        """Relève le lieu (et ses lieux englobants) ; renvoie son chemin, pays d'abord."""
        form = parse_place_form(f) if (f := node.value_of("FORM").strip()) else self.place_form
        parts = split_place_value(node.value, form)
        if parts.form_mismatch:
            self.report.warn(r.PLACE_FORMAT, "PLAC", line=node.line, xref=xref)
        if parts.codes:
            self.report.ignore(r.IGNORED_PLACE_CODES, parts.codes)
        path: tuple[str, ...] = ()
        municipality: tuple[str, ...] | None = None
        for name, level in parts.levels:
            if len(name) > Place._meta.get_field("name").max_length:
                self.report.warn(r.TRUNCATED, "partie de PLAC", line=node.line, xref=xref)
                name = name[: Place._meta.get_field("name").max_length]
            path += (name,)
            self.places.setdefault(path, _PlaceSpec(PLACE_KINDS.get(level, "")))
            if level == PlaceLevel.MUNICIPALITY:
                municipality = path
        if parts.insee_code:
            self._insee_code(parts.insee_code, municipality, node, xref)
        for child in node.children:
            if child.tag == "MAP":
                self._coordinates(child, path, xref)
            elif child.tag not in ("FORM", "NOTE", "SOUR"):
                self._unsupported(child, xref)
        return path or None

    def _insee_code(
        self, code: str, municipality: tuple[str, ...] | None, node: Node, xref: str
    ) -> None:
        """Rattache le code INSEE à la commune du ``PLAC`` (le premier lu l'emporte)."""
        code = code.upper()
        try:
            Place._meta.get_field("insee_code").run_validators(code)
        except ValidationError:
            municipality = None
        if municipality is None:
            # Code mal formé, ou ``PLAC`` sans commune : on ne sait pas où le mettre.
            self.report.warn(r.INSEE_CODES, "PLAC", line=node.line, xref=xref)
            return
        spec = self.places[municipality]
        if not spec.insee_code:
            spec.insee_code = code
        elif spec.insee_code != code:
            self.report.warn(r.INSEE_CODES, "PLAC", line=node.line, xref=xref)

    def _coordinates(self, node: Node, path: tuple[str, ...], xref: str) -> None:
        lat_text, lon_text = node.value_of("LATI"), node.value_of("LONG")
        latitude = parse_coordinate(lat_text, latitude=True) if lat_text else None
        longitude = parse_coordinate(lon_text, latitude=False) if lon_text else None
        if latitude is None or longitude is None or not path:
            self.report.warn(r.INVALID_COORDINATES, "MAP", line=node.line, xref=xref)
            return
        spec = self.places[path]
        if spec.coordinates is None:
            spec.coordinates = (latitude, longitude)
        elif spec.coordinates != (latitude, longitude):
            self.report.warn(r.CONFLICTING_COORDINATES, "MAP", line=node.line, xref=xref)

    def _citation(self, node: Node, xref: str, *, event=None, person=None, union=None):
        if node.is_pointer:
            source = self.sources.get(node.value)
            if source is None:
                self._missing(node, xref)
                return
        elif node.value.strip():
            source = self._text_source(node.value.strip())
        else:
            self.report.warn(r.UNKNOWN_VALUES, "SOUR vide", line=node.line, xref=xref)
            return
        citation = Citation(source=source, event=event, person=person, union=union)
        texts, notes = [], []
        for child in node.children:
            match child.tag:
                case "PAGE":
                    citation.page = self._fit(child, child.value.strip(), 255, xref)
                case "QUAY":
                    quality = child.value.strip()
                    if quality in ("0", "1", "2", "3"):
                        citation.confidence = int(quality)
                    else:
                        self.report.warn(r.UNKNOWN_VALUES, "QUAY", line=child.line, xref=xref)
                case "TEXT":
                    texts.append(child.value.strip())
                case "DATA":
                    for data in child.children:
                        if data.tag == "TEXT":
                            texts.append(data.value.strip())
                        elif data.tag == "DATE":
                            notes.append(f"Date de l'acte : {data.value.strip()}")
                        else:
                            self._unsupported(data, xref)
                case "NOTE":
                    notes.append(self._note_text(child, xref))
                case "OBJE":
                    self.report.ignore(r.IGNORED_MEDIA_LINKS)
                case _ if child.tag not in SILENT_TAGS:
                    self._unsupported(child, xref)
        citation.text = _join(texts)
        citation.notes = _join(notes)
        self.citations.append(citation)

    def _text_source(self, text: str) -> Source:
        """Une source décrite en texte libre (``SOUR`` sans renvoi) : une par texte."""
        if text not in self.text_sources:
            title, overflow = _split_title(text)
            self.text_sources[text] = Source(title=title, notes=text if overflow else "")
        return self.text_sources[text]

    def _note_text(self, node: Node, xref: str) -> str:
        if not node.is_pointer:
            return node.value.strip()
        note = self.records.get(node.value)
        if note is None or note.tag != "NOTE":
            self._missing(node, xref)
            return ""
        return note.value.strip()

    # Enregistrement en base

    def _save(self) -> None:
        sources = list(self.sources.values()) + list(self.text_sources.values())
        Source.objects.bulk_create(sources)
        Person.objects.bulk_create(self.persons.values())
        Union.objects.bulk_create(self.unions.values())
        Filiation.objects.bulk_create(self._build_filiations())
        places = self._save_places()
        for event, path in self.event_places:
            event.place = places[path]
        Event.objects.bulk_create(self.events)
        Citation.objects.bulk_create(self.citations)
        for label, count in (
            (r.PERSONS, len(self.persons)),
            (r.UNIONS, len(self.unions)),
            (r.EVENTS, len(self.events)),
            (r.SOURCES, len(sources)),
            (r.CITATIONS, len(self.citations)),
        ):
            self.report.add_created(label, count)

    def _build_filiations(self) -> list[Filiation]:
        filiations = []
        for (child_xref, union_xref), (kind, line) in self.filiations.items():
            child, union = self.persons.get(child_xref), self.unions.get(union_xref)
            if child is None or union is None:
                self.report.warn(r.MISSING_REFERENCES, "FAMC ou CHIL", line=line, xref=child_xref)
                continue
            if child in (union.partner1, union.partner2):
                self.report.warn(
                    r.INCONSISTENT_FAMILIES,
                    f"enfant partenaire de sa propre famille {union_xref}",
                    line=line,
                    xref=child_xref,
                )
                continue
            filiations.append(Filiation(child=child, union=union, kind=kind))
        self.report.add_created(r.FILIATIONS, len(filiations))
        return filiations

    def _save_places(self) -> dict[tuple[str, ...], Place]:
        """Crée les lieux manquants, niveau par niveau, et renvoie lieu par chemin."""
        by_path = _existing_places()
        to_update: list[Place] = []
        created = 0
        for depth in sorted({len(path) for path in self.places}):
            new = []
            for path, spec in self.places.items():
                if len(path) != depth:
                    continue
                place = by_path.get(path)
                if place is None:
                    parent = by_path[path[:-1]] if depth > 1 else None
                    place = Place(
                        name=path[-1], kind=spec.kind, parent=parent, insee_code=spec.insee_code
                    )
                    by_path[path] = place
                    new.append(place)
                elif spec.insee_code:
                    # Lieu déjà en base : on complète son code, sans jamais le remplacer.
                    if not place.insee_code:
                        place.insee_code = spec.insee_code
                        to_update.append(place)
                    elif place.insee_code != spec.insee_code:
                        self.report.warn(r.INSEE_CODES, "lieu déjà présent en base")
                if spec.coordinates is not None:
                    if place.has_coordinates:
                        if (place.latitude, place.longitude) != spec.coordinates:
                            self.report.warn(r.CONFLICTING_COORDINATES, "lieu déjà présent en base")
                        continue
                    place.latitude, place.longitude = spec.coordinates
                    place.coordinates_source = Place.CoordinatesSource.IMPORTED
                    if place.pk is not None and place not in to_update:
                        to_update.append(place)
            Place.objects.bulk_create(new)
            created += len(new)
        if to_update:
            Place.objects.bulk_update(
                to_update, ["latitude", "longitude", "coordinates_source", "insee_code"]
            )
        self.report.add_created(r.PLACES, created)
        return by_path

    # Avertissements

    def _unsupported(self, node: Node, xref: str) -> None:
        category = r.CUSTOM_TAGS if node.tag.startswith("_") else r.UNSUPPORTED_TAGS
        self.report.warn(category, node.tag, line=node.line, xref=xref)

    def _missing(self, node: Node, xref: str) -> None:
        self.report.warn(r.MISSING_REFERENCES, node.tag, line=node.line, xref=xref)

    def _fit(self, node: Node, value: str, max_length: int, xref: str) -> str:
        if len(value) <= max_length:
            return value
        self.report.warn(r.TRUNCATED, node.tag, line=node.line, xref=xref)
        return value[: max_length - 1] + "…"


def _existing_places() -> dict[tuple[str, ...], Place]:
    """Les lieux déjà en base, par chemin (pays d'abord), en une requête."""
    places = {place.pk: place for place in Place.objects.all()}
    paths: dict[tuple[str, ...], Place] = {}
    for place in places.values():
        path, current, seen = [], place, set()
        while current is not None and current.pk not in seen:
            seen.add(current.pk)
            path.append(current.name)
            current = places.get(current.parent_id)
        paths[tuple(reversed(path))] = place
    return paths


def _split_title(text: str) -> tuple[str, str]:
    """Un titre de source tenant en 255 caractères, sur une ligne, et le texte complet
    s'il a fallu le raccourcir (à garder dans les notes)."""
    first_line = text.strip().split("\n", 1)[0].strip()
    limit = Source._meta.get_field("title").max_length
    if len(first_line) > limit:
        return first_line[: limit - 1] + "…", text
    return first_line, text if first_line != text.strip() else ""


def _name_text(node: Node) -> str:
    name = parse_name(node.value)
    return " ".join(part for part in (name.given_names, name.surname) if part)


def _join(parts: list[str]) -> str:
    return "\n\n".join(part for part in parts if part)
