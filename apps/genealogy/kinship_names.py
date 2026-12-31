"""Nommer en français les liens de parenté (#64), en Python pur, sans Django.

Un nom est d'abord un :class:`Term` (forme masculine et féminine), accordé ensuite avec
le sexe de la personne qu'il désigne : « M » ou « F » ; sinon les deux formes sont
données (« frère ou sœur »).

Les noms se lisent « A est le/la <nom> de B ».
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from apps.genealogy.kinship import FAMILY_KINDS, Graph, Hop, HopType

#: Au-delà de ce nombre d'« arrière- », on compte les générations.
_MAX_GREAT = 3
#: Segments au plus pour une périphrase (« la cousine germaine du mari de… »).
_MAX_SEGMENTS = 3


@dataclass(frozen=True)
class Term:
    """Un nom de lien. ``tail`` complète le nom (« du mari ») et s'accorde déjà."""

    masculine: str
    feminine: str
    tail: str = ""

    def _forms(self, sex: str) -> list[tuple[str, bool]]:
        if sex == "M" or self.masculine == self.feminine:
            return [(self.masculine, sex == "F")]
        if sex == "F":
            return [(self.feminine, True)]
        return [(self.masculine, False), (self.feminine, True)]

    def _complete(self, text: str) -> str:
        return f"{text} {self.tail}" if self.tail else text

    def noun(self, sex: str) -> str:
        """« grand-tante », « frère ou sœur »."""
        return self._complete(" ou ".join(word for word, _ in self._forms(sex)))

    def definite(self, sex: str) -> str:
        """« la grand-tante », « l'oncle » ; sans article quand le sexe est inconnu et
        que les deux formes diffèrent."""
        forms = self._forms(sex)
        if len(forms) > 1:
            return self.noun(sex)
        word, feminine = forms[0]
        if _elides(word):
            return self._complete(f"l'{word}")
        return self._complete(f"{'la' if feminine else 'le'} {word}")

    def genitive(self, sex: str) -> str:
        """« de la grand-tante », « de l'oncle », « du frère ou de la sœur »."""
        parts = []
        for word, feminine in self._forms(sex):
            if _elides(word):
                parts.append(f"de l'{word}")
            else:
                parts.append(f"{'de la' if feminine else 'du'} {word}")
        return self._complete(" ou ".join(parts))


def _elides(word: str) -> bool:
    return word[:1].lower() in "aâeéèêiîoôuûh"


def of_name(name: str) -> str:
    """« de Paul », « d'Anne »."""
    return f"d'{name}" if _elides(name) else f"de {name}"


# Liens de sang


def _prefixed(prefix: str, term: Term) -> Term:
    return Term(prefix + term.masculine, prefix + term.feminine, term.tail)


def _suffixed(term: Term, masculine: str, feminine: str) -> Term:
    return Term(f"{term.masculine} {masculine}", f"{term.feminine} {feminine}", term.tail)


def _direct(generations: int, first: Term, second: Term, far: Term) -> Term:
    """Un aïeul ou un descendant direct, à ``generations`` générations."""
    if generations == 1:
        return first
    greats = generations - 2
    if greats <= _MAX_GREAT:
        return _prefixed("arrière-" * greats, second)
    return _suffixed(far, f"à la {generations}e génération", f"à la {generations}e génération")


def blood_term(up: int, down: int, *, half: bool = False, adoptive: bool = False) -> Term:
    """Le nom d'une personne à ``up`` générations des ancêtres communs, vue par une autre
    qui en est à ``down`` générations."""
    if up == 0:
        term = _direct(
            down,
            Term("père", "mère"),
            Term("grand-père", "grand-mère"),
            Term("ancêtre", "ancêtre"),
        )
    elif down == 0:
        term = _direct(
            up,
            Term("fils", "fille"),
            Term("petit-fils", "petite-fille"),
            Term("descendant", "descendante"),
        )
    elif up == 1 and down == 1:
        term = Term("frère", "sœur")
    elif up == 1:
        term = Term("oncle", "tante")
        if down >= 3:
            term = _prefixed("arrière-" * (down - 3), Term("grand-oncle", "grand-tante"))
    elif down == 1:
        term = Term("neveu", "nièce")
        if up >= 3:
            term = _prefixed("arrière-" * (up - 3), Term("petit-neveu", "petite-nièce"))
    else:
        term = _cousin(up, down)

    if half:
        term = _prefixed("demi-", term)
    if adoptive:
        term = _suffixed(term, "par adoption", "par adoption")
    return term


def _cousin(up: int, down: int) -> Term:
    nearest, gap = min(up, down), abs(up - down)
    if nearest == 2 and gap == 1:
        if up < down:
            return Term("oncle à la mode de Bretagne", "tante à la mode de Bretagne")
        return Term("neveu à la mode de Bretagne", "nièce à la mode de Bretagne")
    if nearest == 2:
        term = Term("cousin germain", "cousine germaine")
    elif nearest == 3:
        term = Term("cousin issu de germains", "cousine issue de germains")
    else:
        term = Term(f"cousin au {nearest - 1}e degré", f"cousine au {nearest - 1}e degré")
    if gap:
        words = f"avec {gap} génération{'s' if gap > 1 else ''} d'écart"
        term = Term(f"{term.masculine}, {words},", f"{term.feminine}, {words},")
    return term


def partner_term(union_kind: str, *, divorced: bool = False) -> Term:
    """Le nom d'un conjoint, selon le type de l'union."""
    if union_kind == "marriage":
        term = Term("mari", "femme")
    elif union_kind == "civil_partnership":
        term = Term("partenaire de PACS", "partenaire de PACS")
    elif union_kind == "cohabitation":
        term = Term("compagnon", "compagne")
    else:
        term = Term("conjoint", "conjointe")
    return _prefixed("ex-", term) if divorced else term


def _foster_term(kind: str, hop: HopType) -> Term:
    """Parent ou enfant hors famille ; ``hop`` : vers qui l'on va depuis la personne
    nommée (vers un enfant : elle est le parent)."""
    if hop == HopType.CHILD:
        if kind == "foster":
            return Term("père d'accueil", "mère d'accueil")
        return Term("père non biologique", "mère non biologique")
    if kind == "foster":
        return Term("enfant accueilli", "enfant accueillie")
    return Term("enfant non biologique", "enfant non biologique")


# Les pas d'un chemin, un par un (la chaîne affichée)


def hop_term(hop: Hop, *, union_kind: str, divorced: bool = False) -> Term:
    """Ce que la personne atteinte par ``hop`` est pour la précédente."""
    if hop.type == HopType.PARTNER:
        return partner_term(union_kind, divorced=divorced)
    if hop.type == HopType.SIBLING:
        return Term("frère", "sœur")
    if hop.kind == "adopted":
        if hop.type == HopType.PARENT:
            return Term("père adoptif", "mère adoptive")
        return Term("fils adoptif", "fille adoptive")
    if hop.kind not in FAMILY_KINDS:
        reverse = HopType.CHILD if hop.type == HopType.PARENT else HopType.PARENT
        return _foster_term(hop.kind, reverse)
    if hop.type == HopType.PARENT:
        return Term("père", "mère")
    return Term("fils", "fille")


# Alliances


@dataclass
class Segment:
    """Une portion du chemin qui se dit d'un mot : « la sœur », « le mari »…

    ``start`` : la personne désignée ; ``kind`` : ``"blood"``, ``"partner"`` ou
    ``"other"`` (filiation hors famille)."""

    kind: str
    start: int
    up: int = 0
    down: int = 0
    half: bool = False
    adoptive: bool = False
    union: int = 0
    hop: HopType | None = None
    filiation: str | None = None


def segments(graph: Graph, start: int, path: Sequence[Hop]) -> list[Segment]:
    """Découpe un chemin en liens nommables : on monte puis on descend (un lien de sang),
    ou l'on passe par un conjoint ou une filiation hors famille."""
    result: list[Segment] = []
    current: Segment | None = None
    top_union = 0  # union du dernier pas montant du segment en cours
    person = start
    for hop in path:
        family = all(kind in FAMILY_KINDS for _, kind in hop.filiations)
        if hop.type == HopType.PARTNER:
            result.append(Segment("partner", person, union=hop.union))
            current = None
        elif not family:
            result.append(Segment("other", person, hop=hop.type, filiation=hop.kind))
            current = None
        else:
            if current is None or (hop.type == HopType.PARENT and current.down):
                current = Segment("blood", person)
                result.append(current)
            current.adoptive |= any(kind == "adopted" for _, kind in hop.filiations)
            if hop.type == HopType.PARENT:
                current.up += 1
                top_union = hop.union
            elif hop.type == HopType.SIBLING:
                current.up += 1
                current.down += 1
            else:
                if current.up and not current.down:
                    current.half = not graph.same_parents(top_union, hop.union)
                current.down += 1
        person = hop.person
    return result


#: Liens par alliance qui ont un nom, d'après la suite des segments : « conjoint » ou le
#: couple (générations montées, générations descendues).
_IN_LAWS: dict[tuple, Term] = {
    # La personne est le conjoint de…
    ("partner", (1, 0)): Term("gendre", "belle-fille"),
    ("partner", (1, 1)): Term("beau-frère", "belle-sœur"),
    ("partner", (0, 1)): Term("beau-père", "belle-mère"),
    ("partner", (1, 2)): Term("oncle par alliance", "tante par alliance"),
    ("partner", (2, 1)): Term("neveu par alliance", "nièce par alliance"),
    # La personne est le parent, le frère, l'enfant, l'oncle ou le neveu du conjoint : les
    # mêmes liens, dits dans l'autre sens.
    ((0, 1), "partner"): Term("beau-père", "belle-mère"),
    ((1, 1), "partner"): Term("beau-frère", "belle-sœur"),
    ((1, 0), "partner"): Term("beau-fils", "belle-fille"),
    ((1, 2), "partner"): Term("oncle par alliance", "tante par alliance"),
    ((2, 1), "partner"): Term("neveu par alliance", "nièce par alliance"),
    ("partner", (1, 1), "partner"): Term("beau-frère", "belle-sœur"),
}


def _signature(segment: Segment) -> str | tuple[int, int] | None:
    if segment.kind == "partner":
        return "partner"
    if segment.kind == "blood" and not segment.half and not segment.adoptive:
        return (segment.up, segment.down)
    return None


def alliance_term(
    parts: Sequence[Segment],
    sexes: dict[int, str],
    union_terms: dict[int, Term],
) -> tuple[Term, bool]:
    """Le nom d'un lien par alliance, pour la personne au début du chemin.

    Renvoie le terme et vrai s'il est précis ; faux quand le chemin est trop long pour
    être dit (« lié par alliance »)."""
    known = _IN_LAWS.get(tuple(_signature(part) for part in parts))
    if known:
        return known, True
    if len(parts) > _MAX_SEGMENTS:
        return Term("lié par alliance", "liée par alliance"), False

    def term(part: Segment) -> Term:
        if part.kind == "partner":
            return union_terms[part.union]
        if part.kind == "other":
            return _foster_term(part.filiation, part.hop)
        return blood_term(part.up, part.down, half=part.half, adoptive=part.adoptive)

    first = term(parts[0])
    tail = " ".join(term(part).genitive(sexes[part.start]) for part in parts[1:])
    return Term(first.masculine, first.feminine, tail), True
