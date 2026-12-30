"""Dates généalogiques incertaines, en Python pur (aucune dépendance à Django).

Une date généalogique est souvent partielle (« mars 1901 », « 1901 ») ou approximative
(« vers 1850 », « avant 1900 », « entre 1820 et 1825 »). Ce module la représente par une
valeur immuable, :class:`GenealogicalDate`, qui sait :

- se lire depuis une saisie en français (:func:`parse_date`) ou depuis une date GEDCOM
  (:func:`parse_gedcom_date`) ;
- s'afficher en français (``str(date)``) et s'écrire en GEDCOM
  (:meth:`~GenealogicalDate.to_gedcom`) ;
- donner ses bornes (:attr:`~GenealogicalDate.min_date`, :attr:`~GenealogicalDate.max_date`)
  et une clé de tri entière (:attr:`~GenealogicalDate.sort_key`).

Calendrier grégorien seulement. Ce qui ne se lit pas (autre calendrier, texte libre…) est
conservé tel quel dans une date « non interprétée » plutôt que perdu.

Règle de tri
------------
Chaque date a une *date de référence* et un *rang* selon son qualificatif :

- « après X » : référence = dernier jour de X ; toutes les autres dates : référence =
  premier jour de X (pour « entre X et Y » et « de X à Y », c'est le premier jour de X) ;
- à date de référence égale, le rang départage, dans cet ordre : avant, jusqu'à, vers,
  estimé, calculé, exacte, entre, de … à, à partir de, après ;
- puis la précision : la moins précise d'abord (« 1850 » < « janvier 1850 » <
  « 1er janvier 1850 »).

Ainsi « vers 1850 » se place au début de 1850, « avant 1850 » juste avant toute date de
1850 (mais après « 1849 », car « avant 1850 » est vraisemblablement proche de 1850) et
« après 1850 » juste après toute date de 1850. Les dates non interprétées se trient en
dernier. La clé (:attr:`~GenealogicalDate.sort_key`) est un entier, à stocker en base pour
trier par une simple colonne.
"""

from __future__ import annotations

import calendar
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from functools import total_ordering

__all__ = [
    "ABOUT_MARGIN_YEARS",
    "GenealogicalDate",
    "InvalidDateError",
    "PartialDate",
    "Precision",
    "Qualifier",
    "parse_date",
    "parse_gedcom_date",
    "parse_input",
]

#: Marge, en années, de part et d'autre d'une date « vers », « estimé » ou « calculé »
#: pour calculer ses bornes min/max (utilisées pour filtrer par période).
ABOUT_MARGIN_YEARS = 5

MONTH_NAMES = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)
GEDCOM_MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")

# Noms et abréviations de mois acceptés à la lecture (sans accents, sans point final).
_MONTH_ALIASES = {
    alias: number
    for number, aliases in enumerate(
        (
            ("janvier", "janv", "jan"),
            ("fevrier", "fevr", "fev"),
            ("mars", "mar"),
            ("avril", "avr"),
            ("mai",),
            ("juin",),
            ("juillet", "juil"),
            ("aout",),
            ("septembre", "sept", "sep"),
            ("octobre", "oct"),
            ("novembre", "nov"),
            ("decembre", "dec"),
        ),
        start=1,
    )
    for alias in aliases
}


class InvalidDateError(ValueError):
    """Date impossible à lire ou incohérente ; le message explique pourquoi."""


class Precision(StrEnum):
    """Précision d'une date : jour, mois ou année seulement."""

    YEAR = "year"
    MONTH = "month"
    DAY = "day"


_PRECISION_RANK = {Precision.YEAR: 0, Precision.MONTH: 1, Precision.DAY: 2}


class Qualifier(StrEnum):
    """Qualificatif d'une date généalogique."""

    EXACT = "exact"  # « 12 mars 1901 », « 1901 »
    ABOUT = "about"  # « vers 1850 » (GEDCOM ABT)
    ESTIMATED = "estimated"  # « estimé 1850 » (GEDCOM EST)
    CALCULATED = "calculated"  # « calculé 1850 » (GEDCOM CAL), p. ex. déduit d'un âge
    BEFORE = "before"  # « avant 1900 »
    AFTER = "after"  # « après 1820 »
    BETWEEN = "between"  # « entre 1820 et 1825 » : un instant, mal connu, dans l'intervalle
    FROM_TO = "from_to"  # « de 1820 à 1825 » : une période qui couvre l'intervalle
    FROM = "from"  # « à partir de 1820 » : une période dont on ignore la fin
    TO = "to"  # « jusqu'en 1825 » : une période dont on ignore le début
    UNINTERPRETED = "uninterpreted"  # texte conservé tel quel


_APPROXIMATE = frozenset({Qualifier.ABOUT, Qualifier.ESTIMATED, Qualifier.CALCULATED})
_TWO_DATES = frozenset({Qualifier.BETWEEN, Qualifier.FROM_TO})

# Rang de tri à date de référence égale (voir la règle en tête de module).
_ONE_DAY = timedelta(days=1)

_SORT_RANK = {
    Qualifier.BEFORE: 0,
    Qualifier.TO: 1,
    Qualifier.ABOUT: 2,
    Qualifier.ESTIMATED: 3,
    Qualifier.CALCULATED: 4,
    Qualifier.EXACT: 5,
    Qualifier.BETWEEN: 6,
    Qualifier.FROM_TO: 7,
    Qualifier.FROM: 8,
    Qualifier.AFTER: 9,
}


@dataclass(frozen=True)
class PartialDate:
    """Date du calendrier grégorien connue à l'année, au mois ou au jour près."""

    year: int
    month: int | None = None
    day: int | None = None

    def __post_init__(self) -> None:
        if not 1 <= self.year <= 9999:
            raise InvalidDateError(f"Année hors limites : {self.year} (de 1 à 9999).")
        if self.month is None:
            if self.day is not None:
                raise InvalidDateError("Un jour sans mois n'a pas de sens.")
            return
        if not 1 <= self.month <= 12:
            raise InvalidDateError(f"Mois invalide : {self.month} (de 1 à 12).")
        if self.day is not None:
            last = calendar.monthrange(self.year, self.month)[1]
            if not 1 <= self.day <= last:
                raise InvalidDateError(
                    f"Jour invalide : {self.day} {MONTH_NAMES[self.month - 1]} {self.year} "
                    f"(ce mois a {last} jours)."
                )

    @property
    def precision(self) -> Precision:
        if self.day is not None:
            return Precision.DAY
        if self.month is not None:
            return Precision.MONTH
        return Precision.YEAR

    @property
    def first_day(self) -> date:
        """Premier jour possible."""
        return date(self.year, self.month or 1, self.day or 1)

    @property
    def last_day(self) -> date:
        """Dernier jour possible."""
        if self.day is not None:
            return date(self.year, self.month, self.day)
        month = self.month or 12
        return date(self.year, month, calendar.monthrange(self.year, month)[1])

    def format(self) -> str:
        """Affichage en français : « 12 mars 1901 », « 1er mars 1901 », « mars 1901 », « 1901 »."""
        if self.month is None:
            return str(self.year)
        month = f"{MONTH_NAMES[self.month - 1]} {self.year}"
        if self.day is None:
            return month
        return f"{'1er' if self.day == 1 else self.day} {month}"

    def to_gedcom(self) -> str:
        """Écriture GEDCOM : « 12 MAR 1901 », « MAR 1901 », « 1901 »."""
        parts = [str(self.year)]
        if self.month is not None:
            parts.insert(0, GEDCOM_MONTHS[self.month - 1])
        if self.day is not None:
            parts.insert(0, str(self.day))
        return " ".join(parts)

    def __str__(self) -> str:
        return self.format()


@total_ordering
@dataclass(frozen=True)
class GenealogicalDate:
    """Date généalogique : un qualificatif et une ou deux dates partielles.

    - ``start`` : la date (ou la première borne pour « entre » et « de … à ») ;
    - ``end`` : la seconde borne, pour « entre » et « de … à » seulement ;
    - ``text`` : le texte conservé tel quel, pour une date non interprétée seulement.

    Les instances sont comparables et triables (voir la règle de tri en tête de module).
    """

    qualifier: Qualifier
    start: PartialDate | None = None
    end: PartialDate | None = None
    text: str = ""

    def __post_init__(self) -> None:
        if self.qualifier is Qualifier.UNINTERPRETED:
            if self.start is not None or self.end is not None:
                raise InvalidDateError("Une date non interprétée ne porte que du texte.")
            if not self.text.strip():
                raise InvalidDateError("Une date non interprétée doit garder son texte.")
            return
        if self.text:
            raise InvalidDateError("Seule une date non interprétée porte du texte.")
        if self.start is None:
            raise InvalidDateError("Il manque la date.")
        if self.qualifier in _TWO_DATES:
            if self.end is None:
                raise InvalidDateError("Il manque la seconde date.")
            if self.start.first_day > self.end.last_day:
                raise InvalidDateError(
                    f"La première date ({self.start}) est postérieure à la seconde ({self.end})."
                )
        elif self.end is not None:
            raise InvalidDateError("Seuls « entre » et « de … à » prennent deux dates.")

    @classmethod
    def uninterpreted(cls, text: str) -> GenealogicalDate:
        """Date non interprétée : le texte est conservé tel quel."""
        return cls(Qualifier.UNINTERPRETED, text=text.strip())

    @property
    def is_interpreted(self) -> bool:
        return self.qualifier is not Qualifier.UNINTERPRETED

    @property
    def precision(self) -> Precision | None:
        """Précision de la (première) date ; ``None`` si non interprétée."""
        return self.start.precision if self.start else None

    # Bornes et tri

    @property
    def min_date(self) -> date | None:
        """Plus petite date possible ; ``None`` si pas de borne (ou non interprétée)."""
        start = self.start
        match self.qualifier:
            case Qualifier.UNINTERPRETED | Qualifier.BEFORE | Qualifier.TO:
                return None
            case Qualifier.AFTER:
                return start.last_day + _ONE_DAY if start.last_day < date.max else date.max
            case q if q in _APPROXIMATE:
                return _shift_years(start.first_day, -ABOUT_MARGIN_YEARS)
            case _:
                return start.first_day

    @property
    def max_date(self) -> date | None:
        """Plus grande date possible ; ``None`` si pas de borne (ou non interprétée)."""
        start = self.start
        match self.qualifier:
            case Qualifier.UNINTERPRETED | Qualifier.AFTER | Qualifier.FROM:
                return None
            case Qualifier.BEFORE:
                return start.first_day - _ONE_DAY if start.first_day > date.min else date.min
            case Qualifier.BETWEEN | Qualifier.FROM_TO:
                return self.end.last_day
            case q if q in _APPROXIMATE:
                return _shift_years(start.last_day, ABOUT_MARGIN_YEARS)
            case _:
                return start.last_day

    @property
    def sort_key(self) -> int | None:
        """Clé de tri entière (``None`` si non interprétée) : voir la règle en tête de module.

        Vaut ``ordinal(référence) × 100 + rang × 10 + précision`` : elle tient dans un entier
        32 bits et se stocke en base.
        """
        if not self.is_interpreted:
            return None
        if self.qualifier is Qualifier.AFTER:
            reference = self.start.last_day
        else:
            reference = self.start.first_day
        return (
            reference.toordinal() * 100
            + _SORT_RANK[self.qualifier] * 10
            + _PRECISION_RANK[self.start.precision]
        )

    def may_overlap(self, start: date | None, end: date | None) -> bool:
        """Vrai si la date peut tomber dans la période ``[start, end]`` (bornes incluses,
        ``None`` = pas de borne). Une date non interprétée ne tombe dans aucune période."""
        if not self.is_interpreted:
            return False
        low, high = self.min_date, self.max_date
        return (end is None or low is None or low <= end) and (
            start is None or high is None or high >= start
        )

    def _ordering_key(self) -> tuple:
        if not self.is_interpreted:
            return (1, 0, 0, 0, self.text)
        end = self.end
        return (
            0,
            self.sort_key,
            end.last_day.toordinal() if end else 0,
            _PRECISION_RANK[end.precision] if end else -1,
            "",
        )

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, GenealogicalDate):
            return NotImplemented
        return self._ordering_key() < other._ordering_key()

    # Affichage

    def format(self) -> str:
        """Affichage en français, relisible par :func:`parse_date`."""
        start, end = self.start, self.end
        match self.qualifier:
            case Qualifier.UNINTERPRETED:
                return self.text
            case Qualifier.EXACT:
                return start.format()
            case Qualifier.ABOUT:
                return f"vers {_with_article(start)}"
            case Qualifier.ESTIMATED:
                return f"estimé {start}"
            case Qualifier.CALCULATED:
                return f"calculé {start}"
            case Qualifier.BEFORE:
                return f"avant {_with_article(start)}"
            case Qualifier.AFTER:
                return f"après {_with_article(start)}"
            case Qualifier.BETWEEN:
                return f"entre {_with_article(start)} et {_with_article(end)}"
            case Qualifier.FROM_TO:
                return f"{_from(start)} {_to(end)}"
            case Qualifier.FROM:
                return f"à partir {_from(start)}"
            case Qualifier.TO:
                return f"jusqu'{_until(start)}"

    def __str__(self) -> str:
        return self.format()

    def to_gedcom(self) -> str:
        """Écriture GEDCOM 5.5.1, relisible par :func:`parse_gedcom_date`.

        Une date non interprétée s'écrit comme une « phrase » GEDCOM : ``(texte)``.
        """
        start, end = self.start, self.end
        match self.qualifier:
            case Qualifier.UNINTERPRETED:
                return f"({self.text})"
            case Qualifier.BETWEEN:
                return f"BET {start.to_gedcom()} AND {end.to_gedcom()}"
            case Qualifier.FROM_TO:
                return f"FROM {start.to_gedcom()} TO {end.to_gedcom()}"
            case Qualifier.EXACT:
                return start.to_gedcom()
            case _:
                return f"{_GEDCOM_PREFIX[self.qualifier]} {start.to_gedcom()}"


_GEDCOM_PREFIX = {
    Qualifier.ABOUT: "ABT",
    Qualifier.ESTIMATED: "EST",
    Qualifier.CALCULATED: "CAL",
    Qualifier.BEFORE: "BEF",
    Qualifier.AFTER: "AFT",
    Qualifier.FROM: "FROM",
    Qualifier.TO: "TO",
}


def _shift_years(day: date, years: int) -> date:
    """Décale de ``years`` années, en restant dans les limites de :class:`datetime.date`."""
    year = min(max(day.year + years, 1), 9999)
    if day.month == 2 and day.day == 29 and not calendar.isleap(year):
        return date(year, 2, 28)
    return day.replace(year=year)


# Formes françaises avec article et élision (« le 12 mars », « du 12 mars », « d'avril »).


def _with_article(point: PartialDate) -> str:
    return f"le {point}" if point.day is not None else str(point)


def _from(point: PartialDate) -> str:
    if point.day is not None:
        return f"du {point}"
    text = str(point)
    return f"d'{text}" if text[0] in "aeiouy" else f"de {text}"


def _to(point: PartialDate) -> str:
    return f"au {point}" if point.day is not None else f"à {point}"


def _until(point: PartialDate) -> str:
    return f"au {point}" if point.day is not None else f"en {point}"


# Lecture en français


def _normalize(text: str) -> str:
    """Minuscules, sans accents, apostrophe droite, espaces simples."""
    text = unicodedata.normalize("NFKD", text.replace("’", "'"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.lower().split())


_PREFIXES = {
    Qualifier.ABOUT: ("vers", "v", "ca", "c", "circa", "env", "environ"),
    Qualifier.ESTIMATED: ("estime", "estimee", "est"),
    Qualifier.CALCULATED: ("calcule", "calculee", "cal"),
    Qualifier.BEFORE: ("avant", "av"),
    Qualifier.AFTER: ("apres", "apr", "ap"),
}
_PREFIX_QUALIFIER = {word: q for q, words in _PREFIXES.items() for word in words}
_PREFIX_RE = re.compile(
    r"(?P<word>" + "|".join(sorted(_PREFIX_QUALIFIER, key=len, reverse=True)) + r")"
    r"(?:\.\s*|\s+)(?P<rest>.+)"
)

_BETWEEN_RE = re.compile(r"entre (?P<a>.+) et (?P<b>.+)")
_FROM_TO_RE = re.compile(r"(?:du |de |d')(?P<a>.+?) (?:au|a) (?P<b>.+)")
# « 1900-1909 » : une période. Sans ambiguïté avec « 1901-03 », dont le mois a deux chiffres.
_YEAR_SPAN_RE = re.compile(r"(?P<a>\d{4}) ?[-–] ?(?P<b>\d{4})")
_FROM_RE = re.compile(r"(?:a partir (?:du |de |d')|depuis (?:le )?)(?P<a>.+)")
_TO_RE = re.compile(r"jusqu' ?(?:au|a|en) (?P<a>.+)")

_YEAR_RE = re.compile(r"(?P<year>\d{1,4})")
_WORD_MONTH_RE = re.compile(r"(?:(?P<day>\d{1,2})(?:er)? )?(?P<month>[a-z]+)\.? (?P<year>\d{1,4})")
_NUMERIC_RE = re.compile(r"(?:(?P<day>\d{1,2})[/.-])?(?P<month>\d{1,2})[/.-](?P<year>\d{4})")
_ISO_RE = re.compile(r"(?P<year>\d{4})-(?P<month>\d{1,2})(?:-(?P<day>\d{1,2}))?")

_EXAMPLES = (
    "12 mars 1901, mars 1901, 1901, 12/03/1901, 1901-03-12, vers 1850, avant 1900, "
    "après 1820, entre 1820 et 1825, de 1820 à 1825 (ou 1820-1825)"
)


def parse_date(text: str) -> GenealogicalDate:
    """Lit une date saisie en français.

    Tolérante sur la casse, les accents et les abréviations (« v. 1850 », « ca 1850 »,
    « env. 1850 », « av. 1900 », « 1er mars 1901 », « 12 févr. 1901 », « 12/03/1901 »,
    « 1901-03-12 »…). Lève :class:`InvalidDateError` avec un message explicite sinon.
    """
    normalized = _normalize(text)
    if not normalized:
        raise InvalidDateError("La date est vide.")
    try:
        return _parse_normalized(normalized)
    except InvalidDateError as error:
        raise InvalidDateError(f"Date illisible : « {text.strip()} ». {error}") from None


def _parse_normalized(s: str) -> GenealogicalDate:
    if m := _BETWEEN_RE.fullmatch(s):
        return GenealogicalDate(Qualifier.BETWEEN, _point(m["a"]), _point(m["b"]))
    if m := _FROM_TO_RE.fullmatch(s) or _YEAR_SPAN_RE.fullmatch(s):
        return GenealogicalDate(Qualifier.FROM_TO, _point(m["a"]), _point(m["b"]))
    if m := _FROM_RE.fullmatch(s):
        return GenealogicalDate(Qualifier.FROM, _point(m["a"]))
    if m := _TO_RE.fullmatch(s):
        return GenealogicalDate(Qualifier.TO, _point(m["a"]))
    if m := _PREFIX_RE.fullmatch(s):
        return GenealogicalDate(_PREFIX_QUALIFIER[m["word"]], _point(m["rest"]))
    if s.startswith("~"):
        return GenealogicalDate(Qualifier.ABOUT, _point(s[1:].strip()))
    if s.startswith("entre "):
        raise InvalidDateError("« entre » demande deux dates : « entre 1820 et 1825 ».")
    if s.startswith(("de ", "du ", "d'")):
        raise InvalidDateError(
            "Une période s'écrit « de 1820 à 1825 » ; sans fin connue : « à partir de 1820 »."
        )
    return GenealogicalDate(Qualifier.EXACT, _point(s))


def _point(s: str) -> PartialDate:
    """Une date partielle, éventuellement précédée de l'article « le »."""
    s = s.removeprefix("le ")
    if m := _YEAR_RE.fullmatch(s):
        return PartialDate(int(m["year"]))
    if m := _ISO_RE.fullmatch(s):
        return _partial(m["year"], m["month"], m["day"])
    if m := _NUMERIC_RE.fullmatch(s):
        return _partial(m["year"], m["month"], m["day"])
    if m := _WORD_MONTH_RE.fullmatch(s):
        month = _MONTH_ALIASES.get(m["month"])
        if month is None:
            raise InvalidDateError(f"Mois inconnu : « {m['month']} ».")
        return _partial(m["year"], month, m["day"])
    raise InvalidDateError(f"Formes acceptées : {_EXAMPLES}.")


def _partial(year: str, month: str | int | None, day: str | None) -> PartialDate:
    return PartialDate(
        int(year),
        int(month) if month is not None else None,
        int(day) if day is not None else None,
    )


# Lecture GEDCOM

_GEDCOM_POINT = r"(?:(?:\d{1,2} )?[A-Z]{3} )?\d{1,4}"
_GEDCOM_POINT_RE = re.compile(r"(?:(?:(?P<day>\d{1,2}) )?(?P<month>[A-Z]{3}) )?(?P<year>\d{1,4})")
_GEDCOM_PREFIX_RE = re.compile(rf"(?P<word>ABT|EST|CAL|BEF|AFT|FROM|TO) (?P<a>{_GEDCOM_POINT})")
_GEDCOM_RANGE_RE = re.compile(
    rf"(?P<word>BET|FROM) (?P<a>{_GEDCOM_POINT}) (?P<sep>AND|TO) (?P<b>{_GEDCOM_POINT})"
)
_GEDCOM_QUALIFIER = {prefix: q for q, prefix in _GEDCOM_PREFIX.items()}
_GREGORIAN_ESCAPE = "@#DGREGORIAN@"


def parse_gedcom_date(text: str) -> GenealogicalDate:
    """Lit une date GEDCOM 5.5.1 (``12 MAR 1901``, ``ABT 1850``, ``BET 1820 AND 1825``,
    ``FROM 1820 TO 1825``…).

    Ne perd rien : ce qui ne se lit pas (autre calendrier comme ``@#DJULIAN@`` ou
    ``@#DFRENCH R@``, date interprétée ``INT``, double année ``1750/51``, avant J.-C.,
    texte libre) donne une date non interprétée qui garde le texte. Une « phrase »
    ``(texte)`` donne une date non interprétée de texte ``texte``. Lève
    :class:`InvalidDateError` seulement si le texte est vide.
    """
    raw = text.strip()
    if not raw:
        raise InvalidDateError("La date est vide.")
    if raw.startswith("(") and raw.endswith(")") and raw[1:-1].strip():
        return GenealogicalDate.uninterpreted(raw[1:-1].strip())
    s = " ".join(raw.upper().replace(_GREGORIAN_ESCAPE, " ").split())
    if "@#" in s:  # autre calendrier
        return GenealogicalDate.uninterpreted(raw)
    try:
        if m := _GEDCOM_RANGE_RE.fullmatch(s):
            if (m["word"], m["sep"]) not in {("BET", "AND"), ("FROM", "TO")}:
                return GenealogicalDate.uninterpreted(raw)
            qualifier = Qualifier.BETWEEN if m["word"] == "BET" else Qualifier.FROM_TO
            return GenealogicalDate(qualifier, _gedcom_point(m["a"]), _gedcom_point(m["b"]))
        if m := _GEDCOM_PREFIX_RE.fullmatch(s):
            return GenealogicalDate(_GEDCOM_QUALIFIER[m["word"]], _gedcom_point(m["a"]))
        if _GEDCOM_POINT_RE.fullmatch(s):
            return GenealogicalDate(Qualifier.EXACT, _gedcom_point(s))
    except InvalidDateError:
        pass
    return GenealogicalDate.uninterpreted(raw)


def _gedcom_point(s: str) -> PartialDate:
    m = _GEDCOM_POINT_RE.fullmatch(s)
    month = m["month"]
    if month is not None and month not in GEDCOM_MONTHS:
        raise InvalidDateError(f"Mois GEDCOM inconnu : {month}.")
    return _partial(m["year"], GEDCOM_MONTHS.index(month) + 1 if month else None, m["day"])


# Saisie libre


def parse_input(text: str) -> GenealogicalDate:
    """Lit une saisie qui peut être en français ou en GEDCOM.

    Le français d'abord (:func:`parse_date`), sinon le GEDCOM (:func:`parse_gedcom_date`).
    Une date que le GEDCOM ne sait pas lire n'est acceptée que sous forme de « phrase »
    ``(texte)`` : on garde alors le texte tel quel, en date non interprétée. Sinon, lève
    l'erreur explicite de :func:`parse_date`. C'est la lecture qu'utilise le stockage en
    base (formulaires, affectation d'une chaîne à un champ, fixtures).
    """
    try:
        return parse_date(text)
    except InvalidDateError:
        gedcom = parse_gedcom_date(text)  # lève InvalidDateError si le texte est vide
        stripped = text.strip()
        if gedcom.is_interpreted or (stripped.startswith("(") and stripped.endswith(")")):
            return gedcom
        raise
