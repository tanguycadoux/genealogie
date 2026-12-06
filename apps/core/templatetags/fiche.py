"""Filtres d'affichage des personnes et des événements, pour les gabarits des pages."""

from django import template

from apps.genealogy.dates import Qualifier
from apps.genealogy.models import Event, Person
from apps.genealogy.services import SiblingKind

register = template.Library()

# Préfixe abrégé d'une année selon le qualificatif de la date.
_YEAR_PREFIX = {
    Qualifier.ABOUT: "v. ",
    Qualifier.ESTIMATED: "v. ",
    Qualifier.CALCULATED: "v. ",
    Qualifier.BEFORE: "av. ",
    Qualifier.TO: "av. ",
    Qualifier.AFTER: "ap. ",
    Qualifier.FROM: "ap. ",
}


def _year(event):
    if event is None or not event.date:
        return ""
    date = event.date
    if not date.is_interpreted:
        return "?"
    return f"{_YEAR_PREFIX.get(date.qualifier, '')}{date.start.year}"


@register.filter
def lifespan(person: Person) -> str:
    """Années de naissance (ou baptême) et de décès (ou inhumation) : « 1850 – 1920 »,
    « v. 1850 – », « – 1920 » ; vide si aucune n'est connue. Les événements principaux
    doivent être préchargés pour ne pas faire de requête."""
    born = _year(person.birth or person.baptism)
    died = _year(person.death or person.burial)
    if not born and not died:
        return ""
    return f"{born} – {died}".strip()


@register.filter
def event_label(event: Event) -> str:
    """Intitulé d'un événement : « Naissance », « Profession (cultivateur) » ; pour un
    événement « autre », sa description seule si elle existe."""
    label = event.get_kind_display()
    if not event.description:
        return label
    if event.kind == Event.Kind.OTHER:
        return event.description
    return f"{label} ({event.description})"


# (masculin, féminin, autre ou inconnu)
_SIBLING_LABELS = {
    SiblingKind.FULL: ("Frère", "Sœur", "Frère ou sœur"),
    SiblingKind.HALF: ("Demi-frère", "Demi-sœur", "Demi-frère ou demi-sœur"),
    SiblingKind.ADOPTIVE: ("Frère adoptif", "Sœur adoptive", "Frère ou sœur adoptif"),
    SiblingKind.UNCERTAIN: (
        "Frère (lien incertain)",
        "Sœur (lien incertain)",
        "Frère ou sœur (lien incertain)",
    ),
}


@register.filter
def sibling_label(link) -> str:
    """Nature d'un lien de fratrie, accordée au sexe : « Demi-sœur », « Frère adoptif »…"""
    male, female, other = _SIBLING_LABELS[link.kind]
    return {Person.Sex.MALE: male, Person.Sex.FEMALE: female}.get(link.sibling.sex, other)
