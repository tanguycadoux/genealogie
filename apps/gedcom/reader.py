"""Lecture d'un fichier GEDCOM en arbre d'enregistrements, en Python pur (sans Django).

Ce module ne connaît que la syntaxe du GEDCOM, pas son sens : il transforme le texte en
:class:`Node` (niveau, xref, balise, valeur, enfants), sans savoir ce qu'est une
personne ou une source. La conversion vers le domaine est faite par
:mod:`apps.gedcom.importer`.

Il gère :

- l'encodage : UTF-8 avec ou sans BOM (UTF-16 si le fichier commence par un BOM UTF-16) ;
- les fins de ligne ``LF``, ``CRLF`` ou ``CR`` ;
- les niveaux : chaque ligne devient l'enfant de la dernière ligne de niveau inférieur ;
- les suites de valeur : ``CONT`` ajoute un saut de ligne puis son texte, ``CONC`` colle
  son texte tel quel ; ces lignes disparaissent de l'arbre, leur texte est dans la valeur ;
- l'échappement ``@@`` (un ``@`` littéral dans une valeur).

Une ligne illisible ou un niveau sauté ne font pas échouer la lecture : ils sont notés
dans :attr:`Gedcom.problems`, avec leur numéro de ligne, et la lecture continue.
"""

from __future__ import annotations

import codecs
import re
from dataclasses import dataclass, field
from pathlib import Path

# niveau, xref facultatif, balise, valeur facultative (après un seul espace, gardée telle quelle)
_LINE_RE = re.compile(r"\s*(\d{1,2}) +(?:(@[^@\s]+@) +)?([A-Za-z0-9_]+)(?: (.*))?")
_POINTER_RE = re.compile(r"@[^@#\s][^@]*@")
_NEWLINE_RE = re.compile(r"\r\n|\r|\n")


class GedcomReadError(Exception):
    """Le fichier ne peut pas être lu du tout (encodage inconnu…)."""


@dataclass(eq=False)
class Node:
    """Une ligne GEDCOM et ses lignes subordonnées."""

    level: int
    tag: str
    value: str = ""
    xref: str = ""  # identifiant d'un enregistrement de niveau 0, par exemple « @I1@ »
    line: int = 0  # numéro de la ligne dans le fichier (à partir de 1)
    children: list[Node] = field(default_factory=list)

    @property
    def is_pointer(self) -> bool:
        """Vrai si la valeur est un renvoi vers un enregistrement (« @S1@ »)."""
        return bool(_POINTER_RE.fullmatch(self.value))

    def first(self, tag: str) -> Node | None:
        """Le premier enfant de cette balise, ou ``None``."""
        return next((child for child in self.children if child.tag == tag), None)

    def all(self, *tags: str) -> list[Node]:
        """Les enfants de ces balises, dans l'ordre du fichier."""
        return [child for child in self.children if child.tag in tags]

    def value_of(self, tag: str, default: str = "") -> str:
        """La valeur du premier enfant de cette balise, ou ``default``."""
        child = self.first(tag)
        return child.value if child is not None else default


@dataclass(frozen=True)
class Problem:
    """Une ligne que le lecteur n'a pas pu interpréter."""

    line: int
    message: str


@dataclass
class Gedcom:
    """Le contenu d'un fichier : ses enregistrements de niveau 0, dans l'ordre."""

    records: list[Node] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)

    @property
    def head(self) -> Node | None:
        return next((record for record in self.records if record.tag == "HEAD"), None)


def decode(data: bytes) -> str:
    """Décode le contenu brut d'un fichier GEDCOM (UTF-8, avec ou sans BOM, ou UTF-16)."""
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise GedcomReadError(
            f"Le fichier n'est pas en UTF-8 (octet illisible en position {error.start}). "
            "Le réexporter en UTF-8 depuis le logiciel de généalogie."
        ) from None


def read_file(path: str | Path) -> Gedcom:
    """Lit un fichier GEDCOM. Lève :class:`OSError` ou :class:`GedcomReadError`."""
    return parse(decode(Path(path).read_bytes()))


def parse(text: str) -> Gedcom:
    """Transforme le texte d'un fichier GEDCOM en arbre d'enregistrements."""
    gedcom = Gedcom()
    stack: list[Node] = []  # stack[n] : dernière ligne lue de niveau n
    for number, raw in enumerate(_NEWLINE_RE.split(text.removeprefix("﻿")), start=1):
        if not raw.strip():
            continue
        match = _LINE_RE.fullmatch(raw)
        if match is None:
            gedcom.problems.append(Problem(number, "ligne illisible"))
            continue
        level, xref, tag, value = int(match[1]), match[2] or "", match[3], match[4] or ""
        if tag in ("CONT", "CONC"):
            _continue_value(gedcom, stack, number, level, tag, value)
            continue
        node = Node(level, tag, _unescape(value), xref, number)
        if level == 0:
            gedcom.records.append(node)
            stack = [node]
            continue
        if not stack:
            gedcom.problems.append(Problem(number, "ligne hors de tout enregistrement"))
            continue
        if level > len(stack):
            gedcom.problems.append(
                Problem(
                    number,
                    f"niveau {level} sauté : rattachée à la ligne de niveau {len(stack) - 1}",
                )
            )
            node.level = level = len(stack)
        stack[level - 1].children.append(node)
        del stack[level:]
        stack.append(node)
    return gedcom


def _continue_value(gedcom, stack, number, level, tag, value) -> None:
    """Ajoute une ligne ``CONT`` ou ``CONC`` à la valeur de la ligne qu'elle prolonge."""
    if not 0 < level <= len(stack):
        gedcom.problems.append(Problem(number, f"{tag} sans ligne à prolonger"))
        return
    target = stack[level - 1]
    target.value += ("\n" if tag == "CONT" else "") + _unescape(value)
    del stack[level:]  # une ligne suivante de même niveau se rattache toujours à `target`


def _unescape(value: str) -> str:
    return value if _POINTER_RE.fullmatch(value) else value.replace("@@", "@")
