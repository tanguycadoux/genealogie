"""Lire et écrire la disposition du graphe en réseau.

La porte d'entrée de cette application : l'API passe par ces fonctions, jamais par le
modèle. Nombre de requêtes SQL fixe, quel que soit le nombre de positions (vérifié par
les tests), tant qu'un lot ne dépasse pas :data:`MAX_BATCH` positions.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from django.db import transaction

from apps.genealogy.models import Person
from apps.layouts.models import NetworkPosition

#: Positions au plus par écriture : un seul INSERT, même avec la limite de variables
#: par requête de SQLite (32 766, cinq par position).
MAX_BATCH = 5000

#: Au-delà de ce nombre d'identifiants, la lecture prend toutes les positions et trie
#: ensuite : un ``IN`` trop long ralentit la requête plus que les lignes en trop.
_MAX_IN = 900


@dataclass(frozen=True)
class Placement:
    """Une position à enregistrer."""

    person_id: int
    x: float
    y: float
    pinned: bool


@dataclass(frozen=True)
class SaveResult:
    """Ce qu'une écriture a fait : positions écrites, gardées (épinglées), inconnues."""

    saved: int
    kept: list[int]
    unknown: list[int]


def network_positions(person_ids: Iterable[int] | None = None) -> dict[int, NetworkPosition]:
    """Les positions enregistrées, par identifiant de personne : toutes, ou celles de
    ``person_ids``. Une requête."""
    positions = NetworkPosition.objects.all()
    if person_ids is None:
        return {p.person_id: p for p in positions}
    wanted = set(person_ids)
    if not wanted:
        return {}
    if len(wanted) <= _MAX_IN:
        positions = positions.filter(person_id__in=wanted)
    return {p.person_id: p for p in positions if p.person_id in wanted}


def save_network_positions(placements: Iterable[Placement]) -> SaveResult:
    """Enregistre des positions, en une transaction et deux requêtes.

    - Une personne inconnue (supprimée entre-temps, par exemple) est ignorée et signalée.
    - Une position calculée (``pinned=False``) n'écrase pas une position épinglée : elle
      est ignorée et signalée (``kept``). Pour libérer une personne, voir
      :func:`release_network_position`.
    - Si une personne figure plusieurs fois, la dernière position l'emporte.
    """
    by_person = {p.person_id: p for p in placements}
    if len(by_person) > MAX_BATCH:
        raise ValueError(f"Au plus {MAX_BATCH} positions par écriture.")
    if not by_person:
        return SaveResult(saved=0, kept=[], unknown=[])

    with transaction.atomic():
        # Une requête : quelles personnes existent, et lesquelles sont épinglées.
        existing = dict(
            Person.objects.filter(pk__in=by_person).values_list("pk", "network_position__pinned")
        )
        unknown = sorted(pk for pk in by_person if pk not in existing)
        kept = sorted(pk for pk, p in by_person.items() if existing.get(pk) and not p.pinned)
        rows = [
            NetworkPosition(person_id=pk, x=p.x, y=p.y, pinned=p.pinned)
            for pk, p in by_person.items()
            if pk in existing and pk not in kept
        ]
        if rows:
            # Une requête : INSERT … ON CONFLICT (person) DO UPDATE.
            NetworkPosition.objects.bulk_create(
                rows,
                update_conflicts=True,
                unique_fields=["person"],
                update_fields=["x", "y", "pinned", "updated_at"],
            )
    return SaveResult(saved=len(rows), kept=kept, unknown=unknown)


def release_network_position(person_id: int) -> bool:
    """Oublie la position d'une personne : les forces la placeront. Vrai si elle en
    avait une. Une requête."""
    deleted, _ = NetworkPosition.objects.filter(person_id=person_id).delete()
    return deleted > 0


def reset_network_positions() -> int:
    """Oublie toute la disposition ; renvoie le nombre de positions effacées."""
    deleted, _ = NetworkPosition.objects.all().delete()
    return deleted
