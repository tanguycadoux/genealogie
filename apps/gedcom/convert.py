"""Conversions de valeurs GEDCOM, en Python pur (sans Django) : noms, lieux, coordonnées.

Ces fonctions ne connaissent ni les modèles ni la base : elles découpent et normalisent
des valeurs. :mod:`apps.gedcom.importer` s'en sert pour remplir les objets du domaine.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum

# Noms


@dataclass(frozen=True)
class Name:
    given_names: str
    surname: str
    has_surname_marker: bool  # la valeur contenait un nom entre barres obliques


def parse_name(value: str) -> Name:
    """Découpe un ``NAME`` GEDCOM « Prénoms /NOM/ suffixe ».

    Le texte après le nom (suffixe) rejoint les prénoms. Sans barres obliques, on ne
    sait pas où est le nom de famille : tout va dans les prénoms.
    """
    match = re.fullmatch(r"([^/]*)/([^/]*)/(.*)", value.strip())
    if match is None:
        return Name(_squeeze(value.replace("/", " ")), "", has_surname_marker=False)
    given = _squeeze(f"{match[1]} {match[3]}")
    return Name(given, _squeeze(match[2]), has_surname_marker=True)


def _squeeze(text: str) -> str:
    return " ".join(text.split())


# Lieux


class PlaceLevel(StrEnum):
    """Nature d'une partie d'un ``PLAC``, déduite du ``FORM`` de l'en-tête."""

    COUNTRY = "country"
    REGION = "region"
    DEPARTMENT = "department"
    MUNICIPALITY = "municipality"
    LOCALITY = "locality"
    # Un code INSEE désigne une seule commune, et sert au géocodage ; un code postal, plusieurs.
    INSEE = "insee"  # code INSEE de la commune : pas un lieu, mais conservé sur la commune
    CODE = "code"  # code postal… : pas un lieu, ni conservé
    UNKNOWN = "unknown"


# Libellés de FORM reconnus, sans accents, en minuscules, sans espaces ni « _ » ni « - ».
_LEVEL_LABELS = {
    PlaceLevel.COUNTRY: ("pays", "country", "nation"),
    PlaceLevel.REGION: ("region", "state", "etat", "province"),
    PlaceLevel.DEPARTMENT: ("departement", "county", "comte", "district"),
    PlaceLevel.MUNICIPALITY: ("commune", "ville", "city", "town", "paroisse", "parish"),
    PlaceLevel.LOCALITY: ("lieudit", "lieu", "hameau", "locality", "hamlet", "quartier"),
}
_CODE_WORDS = ("code", "insee", "postal", "zip", "cp")


def place_level(label: str) -> PlaceLevel:
    """La nature d'une partie de lieu d'après son libellé dans le ``FORM``."""
    key = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode().lower()
    key = re.sub(r"[\s_\-.]", "", key)
    if "insee" in key:
        return PlaceLevel.INSEE
    if any(key == word or key.startswith(word) for word in _CODE_WORDS):
        return PlaceLevel.CODE
    for level, labels in _LEVEL_LABELS.items():
        if key in labels:
            return level
    return PlaceLevel.UNKNOWN


def parse_place_form(form: str) -> tuple[PlaceLevel, ...]:
    """Le ``FORM`` d'un ``PLAC`` (« Commune, Code_INSEE, Pays… »), partie par partie."""
    return tuple(place_level(label) for label in form.split(","))


@dataclass(frozen=True)
class PlaceParts:
    """Un ``PLAC`` découpé.

    ``levels`` va du plus vaste au plus précis (pays d'abord), sans parties vides ni
    codes ; ``insee_code`` est le code INSEE (vide s'il manque) ; ``codes`` compte les
    autres codes non vides écartés (code postal…). ``form_mismatch`` est vrai si
    le nombre de parties ne correspond pas au ``FORM`` : on a alors gardé toutes les
    parties non vides, sans nature connue.
    """

    levels: tuple[tuple[str, PlaceLevel], ...]
    codes: int = 0
    form_mismatch: bool = False
    insee_code: str = ""


def split_place(value: str, form: tuple[PlaceLevel, ...] | None = None) -> PlaceParts:
    """Découpe un ``PLAC`` (du plus précis au plus vaste dans le fichier).

    Avec un ``FORM`` du même nombre de parties, chaque partie prend sa nature et les
    codes sont écartés. Sans ``FORM`` (ou s'il ne correspond pas), toutes les parties non
    vides deviennent des lieux. Le code INSEE, s'il est présent, est mis à part
    (``insee_code``) : c'est à l'import de le rattacher à la commune.
    """
    parts = [_squeeze(part) for part in value.split(",")]
    mismatch = form is not None and len(form) != len(parts)
    if form is None or mismatch:
        levels = [(part, PlaceLevel.UNKNOWN) for part in parts if part]
        return PlaceParts(tuple(reversed(levels)), form_mismatch=mismatch)
    pairs = [(p, lvl) for p, lvl in zip(parts, form, strict=True) if p]
    not_places = (PlaceLevel.CODE, PlaceLevel.INSEE)
    kept = [(p, lvl) for p, lvl in pairs if lvl not in not_places]
    codes = sum(1 for _, lvl in pairs if lvl == PlaceLevel.CODE)
    insee = next((p for p, lvl in pairs if lvl == PlaceLevel.INSEE), "")
    return PlaceParts(tuple(reversed(kept)), codes=codes, insee_code=insee)


# Coordonnées

_COORDINATE_RE = re.compile(r"([NSEW])?\s*([+-]?\d{1,3}(?:\.\d*)?)")
_SIX_DECIMALS = Decimal("0.000001")


def parse_coordinate(value: str, *, latitude: bool) -> Decimal | None:
    """Convertit un ``LATI`` (« N45.12 ») ou un ``LONG`` (« W0.5 ») en décimal signé.

    Accepte aussi un nombre déjà signé et la virgule décimale. Arrondi à six décimales.
    Renvoie ``None`` si la valeur est illisible, d'un mauvais axe ou hors limites.
    """
    match = _COORDINATE_RE.fullmatch(value.strip().upper().replace(",", "."))
    if match is None:
        return None
    direction, number = match[1], match[2]
    allowed = "NS" if latitude else "EW"
    if direction and (direction not in allowed or number[0] in "+-"):
        return None
    try:
        result = Decimal(number)
    except InvalidOperation:  # pragma: no cover - l'expression régulière l'évite
        return None
    if direction in ("S", "W"):
        result = -result
    result = result.quantize(_SIX_DECIMALS, rounding=ROUND_HALF_UP)
    if abs(result) > (90 if latitude else 180):
        return None
    return result
