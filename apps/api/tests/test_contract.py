"""Tests du contrat JSON : un changement de forme de la réponse fait échouer ces tests.

S'ils échouent après une modification voulue du contrat, voir docs/architecture.md
(« Faire évoluer le contrat ») : version, affichages à adapter dans la même PR.
"""

from datetime import date
from decimal import Decimal
from typing import get_args

import pytest

from apps.api import schemas
from apps.genealogy import services
from apps.genealogy.dates import Precision, Qualifier
from apps.genealogy.models import Event, EventParticipant, Filiation, Person, Place, Union


def sort_key(day: date, rank: int, precision: int) -> int:
    """Clé de tri attendue (voir apps.genealogy.dates) : écrite ici pour la lisibilité."""
    return day.toordinal() * 100 + rank * 10 + precision


@pytest.mark.django_db
def test_full_tree_response(client):
    """Réponse complète d'un petit arbre fictif, comparée champ par champ.

    Pierre MARTIN, partenaire d'une union au second partenaire inconnu, a un fils, Jean.
    Jean et Marie DUPONT, mariés, ont Paul (personne centrale). Paul vit avec Anne ;
    ils ont adopté Léa.
    """
    brest = Place.objects.create(name="Brest")
    pierre = Person.objects.create(surname="Martin", given_names="Pierre", sex="M")
    jean = Person.objects.create(surname="Martin", given_names="Jean", sex="M")
    marie = Person.objects.create(surname="Dupont", given_names="Marie", sex="F")
    paul = Person.objects.create(surname="Martin", given_names="Paul", sex="M")
    anne = Person.objects.create(given_names="Anne", sex="F")
    lea = Person.objects.create(surname="Martin", given_names="Léa", sex="F")
    u_pierre = Union.objects.create(partner1=pierre, partner2=None)
    u_parents = Union.objects.create(partner1=jean, partner2=marie, kind=Union.Kind.MARRIAGE)
    u_paul = Union.objects.create(partner1=paul, partner2=anne, kind=Union.Kind.COHABITATION)
    Filiation.objects.create(child=jean, union=u_pierre)
    Filiation.objects.create(child=paul, union=u_parents)
    Filiation.objects.create(child=lea, union=u_paul, kind=Filiation.Kind.ADOPTED)
    Event.objects.create(kind=Event.Kind.BIRTH, person=pierre, date="3 mars 1820", place=brest)
    Event.objects.create(kind=Event.Kind.BAPTISM, person=jean, date="vers 1850")
    Event.objects.create(kind=Event.Kind.BURIAL, person=jean, date="après 1910")
    Event.objects.create(kind=Event.Kind.BIRTH, person=marie, date="entre 1852 et 1855")
    Event.objects.create(kind=Event.Kind.DEATH, person=marie, date="(an XII)")
    Event.objects.create(kind=Event.Kind.DEATH, person=paul, place=brest)
    Event.objects.create(kind=Event.Kind.MARRIAGE, union=u_parents, date="mars 1875", place=brest)

    response = client.get(f"/api/v1/arbre/{paul.pk}?ascendants=2&descendants=1")

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json; charset=utf-8"
    brest_json = {"id": brest.pk, "name": "Brest"}
    assert response.json() == {
        "root": paul.pk,
        "ancestors": 2,
        "descendants": 1,
        "siblings": False,
        "depth": None,
        "persons": [
            {
                "id": pierre.pk,
                "surname": "Martin",
                "given_names": "Pierre",
                "display_name": "Pierre MARTIN",
                "sex": "M",
                "birth": {
                    "kind": "birth",
                    "date": {
                        "text": "3 mars 1820",
                        "gedcom": "3 MAR 1820",
                        "interpreted": True,
                        "qualifier": "exact",
                        "precision": "day",
                        "min": "1820-03-03",
                        "max": "1820-03-03",
                        "sort": sort_key(date(1820, 3, 3), 5, 2),
                    },
                    "place": brest_json,
                },
                "death": None,
                "generations": [2],
                "sibling": None,
                "implex": False,
            },
            {
                "id": jean.pk,
                "surname": "Martin",
                "given_names": "Jean",
                "display_name": "Jean MARTIN",
                "sex": "M",
                "birth": {
                    "kind": "baptism",
                    "date": {
                        "text": "vers 1850",
                        "gedcom": "ABT 1850",
                        "interpreted": True,
                        "qualifier": "about",
                        "precision": "year",
                        "min": "1845-01-01",
                        "max": "1855-12-31",
                        "sort": sort_key(date(1850, 1, 1), 2, 0),
                    },
                    "place": None,
                },
                "death": {
                    "kind": "burial",
                    "date": {
                        "text": "après 1910",
                        "gedcom": "AFT 1910",
                        "interpreted": True,
                        "qualifier": "after",
                        "precision": "year",
                        "min": "1911-01-01",
                        "max": None,
                        "sort": sort_key(date(1910, 12, 31), 9, 0),
                    },
                    "place": None,
                },
                "generations": [1],
                "sibling": None,
                "implex": False,
            },
            {
                "id": marie.pk,
                "surname": "Dupont",
                "given_names": "Marie",
                "display_name": "Marie DUPONT",
                "sex": "F",
                "birth": {
                    "kind": "birth",
                    "date": {
                        "text": "entre 1852 et 1855",
                        "gedcom": "BET 1852 AND 1855",
                        "interpreted": True,
                        "qualifier": "between",
                        "precision": "year",
                        "min": "1852-01-01",
                        "max": "1855-12-31",
                        "sort": sort_key(date(1852, 1, 1), 6, 0),
                    },
                    "place": None,
                },
                "death": {
                    "kind": "death",
                    "date": {
                        "text": "an XII",
                        "gedcom": "(an XII)",
                        "interpreted": False,
                        "qualifier": "uninterpreted",
                        "precision": None,
                        "min": None,
                        "max": None,
                        "sort": None,
                    },
                    "place": None,
                },
                "generations": [1],
                "sibling": None,
                "implex": False,
            },
            {
                "id": paul.pk,
                "surname": "Martin",
                "given_names": "Paul",
                "display_name": "Paul MARTIN",
                "sex": "M",
                "birth": None,
                "death": {"kind": "death", "date": None, "place": brest_json},
                "generations": [0],
                "sibling": None,
                "implex": False,
            },
            {
                "id": anne.pk,
                "surname": "",
                "given_names": "Anne",
                "display_name": "Anne",
                "sex": "F",
                "birth": None,
                "death": None,
                "generations": [],
                "sibling": None,
                "implex": False,
            },
            {
                "id": lea.pk,
                "surname": "Martin",
                "given_names": "Léa",
                "display_name": "Léa MARTIN",
                "sex": "F",
                "birth": None,
                "death": None,
                "generations": [-1],
                "sibling": None,
                "implex": False,
            },
        ],
        "unions": [
            {
                "id": u_pierre.pk,
                "partners": [pierre.pk, None],
                "kind": "unknown",
                "marriage": None,
            },
            {
                "id": u_parents.pk,
                "partners": [jean.pk, marie.pk],
                "kind": "marriage",
                "marriage": {
                    "kind": "marriage",
                    "date": {
                        "text": "mars 1875",
                        "gedcom": "MAR 1875",
                        "interpreted": True,
                        "qualifier": "exact",
                        "precision": "month",
                        "min": "1875-03-01",
                        "max": "1875-03-31",
                        "sort": sort_key(date(1875, 3, 1), 5, 1),
                    },
                    "place": brest_json,
                },
            },
            {
                "id": u_paul.pk,
                "partners": [paul.pk, anne.pk],
                "kind": "cohabitation",
                "marriage": None,
            },
        ],
        "filiations": [
            {"child": jean.pk, "union": u_pierre.pk, "kind": "biological"},
            {"child": paul.pk, "union": u_parents.pk, "kind": "biological"},
            {"child": lea.pk, "union": u_paul.pk, "kind": "adopted"},
        ],
    }


@pytest.mark.django_db
def test_full_network_response(client):
    """Réponse complète d'un petit réseau fictif, comparée champ par champ.

    Jean MARTIN et Marie DUPONT, mariés, ont adopté Paul (personne centrale). Paul et une
    partenaire inconnue ont Léa. Jean a aussi un fils, Luc, d'une autre union avec Claire,
    hors du réseau à un degré.
    """
    jean = Person.objects.create(surname="Martin", given_names="Jean", sex="M")
    marie = Person.objects.create(surname="Dupont", given_names="Marie", sex="F")
    paul = Person.objects.create(surname="Martin", given_names="Paul", sex="M")
    lea = Person.objects.create(surname="Martin", given_names="Léa", sex="F")
    claire = Person.objects.create(given_names="Claire", sex="F")
    luc = Person.objects.create(given_names="Luc", sex="M")
    u_parents = Union.objects.create(partner1=jean, partner2=marie, kind=Union.Kind.MARRIAGE)
    u_paul = Union.objects.create(partner1=paul, partner2=None)
    u_claire = Union.objects.create(partner1=jean, partner2=claire)
    Filiation.objects.create(child=paul, union=u_parents, kind=Filiation.Kind.ADOPTED)
    Filiation.objects.create(child=lea, union=u_paul)
    Filiation.objects.create(child=luc, union=u_claire)
    Event.objects.create(kind=Event.Kind.BIRTH, person=paul, date="1880")
    Event.objects.create(kind=Event.Kind.MARRIAGE, union=u_parents, date="1875")

    response = client.get(f"/api/v1/reseau?personne={paul.pk}&degres=1")

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json; charset=utf-8"

    def year(value: int) -> dict:
        return {
            "text": str(value),
            "gedcom": str(value),
            "interpreted": True,
            "qualifier": "exact",
            "precision": "year",
            "min": f"{value}-01-01",
            "max": f"{value}-12-31",
            "sort": sort_key(date(value, 1, 1), 5, 0),
        }

    def summary(p: Person, display_name: str) -> dict:
        return {
            "id": p.pk,
            "surname": p.surname,
            "given_names": p.given_names,
            "display_name": display_name,
            "sex": p.sex,
            "birth": None,
            "death": None,
        }

    assert response.json() == {
        "root": paul.pk,
        "degrees": 1,
        "depth": None,
        "limit": 5000,
        "truncated": False,
        "persons": [
            {**summary(jean, "Jean MARTIN"), "degree": 1, "expandable": True, "position": None},
            {**summary(marie, "Marie DUPONT"), "degree": 1, "expandable": False, "position": None},
            {
                **summary(paul, "Paul MARTIN"),
                "birth": {"kind": "birth", "date": year(1880), "place": None},
                "degree": 0,
                "expandable": False,
                "position": None,
            },
            {**summary(lea, "Léa MARTIN"), "degree": 1, "expandable": False, "position": None},
        ],
        "unions": [
            {
                "id": u_parents.pk,
                "partners": [jean.pk, marie.pk],
                "kind": "marriage",
                "marriage": {"kind": "marriage", "date": year(1875), "place": None},
            },
            {"id": u_paul.pk, "partners": [paul.pk, None], "kind": "unknown", "marriage": None},
        ],
        "filiations": [
            {"child": paul.pk, "union": u_parents.pk, "kind": "adopted"},
            {"child": lea.pk, "union": u_paul.pk, "kind": "biological"},
        ],
    }


@pytest.mark.django_db
def test_person_summary_response(client):
    jean = Person.objects.create(surname="Martin", given_names="Jean", sex="M")

    response = client.get(f"/api/v1/personnes/{jean.pk}")

    assert response.status_code == 200
    assert response.json() == {
        "id": jean.pk,
        "surname": "Martin",
        "given_names": "Jean",
        "display_name": "Jean MARTIN",
        "sex": "M",
        "birth": None,
        "death": None,
    }


@pytest.mark.django_db
def test_full_timeline_response(client):
    """Réponse complète d'une petite frise, comparée champ par champ.

    Jean MARTIN, laboureur, épouse Marie DUPONT ; ils ont Paul. Le décès de Jean est
    daté dans un autre calendrier (non interprété), une résidence de Paul n'a pas de date.
    """
    brest = Place.objects.create(name="Brest")
    jean = Person.objects.create(surname="Martin", given_names="Jean", sex="M")
    marie = Person.objects.create(surname="Dupont", given_names="Marie", sex="F")
    paul = Person.objects.create(surname="Martin", given_names="Paul", sex="M")
    u = Union.objects.create(partner1=jean, partner2=marie, kind=Union.Kind.MARRIAGE)
    Filiation.objects.create(child=paul, union=u)
    birth = Event.objects.create(
        kind=Event.Kind.BIRTH, person=jean, date="3 mars 1820", place=brest
    )
    work = Event.objects.create(
        kind=Event.Kind.OCCUPATION, person=jean, date="1845", description="Laboureur"
    )
    death = Event.objects.create(kind=Event.Kind.DEATH, person=jean, date="(an XII)")
    marie_birth = Event.objects.create(
        kind=Event.Kind.BIRTH, person=marie, date="entre 1822 et 1825"
    )
    paul_birth = Event.objects.create(kind=Event.Kind.BIRTH, person=paul, date="vers 1850")
    home = Event.objects.create(kind=Event.Kind.RESIDENCE, person=paul, place=brest)
    marriage = Event.objects.create(
        kind=Event.Kind.MARRIAGE, union=u, date="mars 1845", place=brest
    )

    response = client.get(f"/api/v1/frise/{jean.pk}?descendants=1")

    assert response.status_code == 200
    brest_json = {"id": brest.pk, "name": "Brest"}
    birth_date = {
        "text": "3 mars 1820",
        "gedcom": "3 MAR 1820",
        "interpreted": True,
        "qualifier": "exact",
        "precision": "day",
        "min": "1820-03-03",
        "max": "1820-03-03",
        "sort": sort_key(date(1820, 3, 3), 5, 2),
    }
    death_date = {
        "text": "an XII",
        "gedcom": "(an XII)",
        "interpreted": False,
        "qualifier": "uninterpreted",
        "precision": None,
        "min": None,
        "max": None,
        "sort": None,
    }
    marie_date = {
        "text": "entre 1822 et 1825",
        "gedcom": "BET 1822 AND 1825",
        "interpreted": True,
        "qualifier": "between",
        "precision": "year",
        "min": "1822-01-01",
        "max": "1825-12-31",
        "sort": sort_key(date(1822, 1, 1), 6, 0),
    }
    paul_date = {
        "text": "vers 1850",
        "gedcom": "ABT 1850",
        "interpreted": True,
        "qualifier": "about",
        "precision": "year",
        "min": "1845-01-01",
        "max": "1855-12-31",
        "sort": sort_key(date(1850, 1, 1), 2, 0),
    }
    marriage_date = {
        "text": "mars 1845",
        "gedcom": "MAR 1845",
        "interpreted": True,
        "qualifier": "exact",
        "precision": "month",
        "min": "1845-03-01",
        "max": "1845-03-31",
        "sort": sort_key(date(1845, 3, 1), 5, 1),
    }
    assert response.json() == {
        "root": jean.pk,
        "ancestors": 0,
        "descendants": 1,
        "partner_events": True,
        "depth": None,
        "span": {"start": "1820-03-03", "end": "1855-12-31", "undated": 2},
        "persons": [
            {
                "id": jean.pk,
                "surname": "Martin",
                "given_names": "Jean",
                "display_name": "Jean MARTIN",
                "sex": "M",
                "birth": {"kind": "birth", "date": birth_date, "place": brest_json},
                "death": {"kind": "death", "date": death_date, "place": None},
                "generations": [0],
                "implex": False,
                "events": [
                    {
                        "id": birth.pk,
                        "kind": "birth",
                        "description": "",
                        "date": birth_date,
                        "place": brest_json,
                    },
                    {
                        "id": work.pk,
                        "kind": "occupation",
                        "description": "Laboureur",
                        "date": {
                            "text": "1845",
                            "gedcom": "1845",
                            "interpreted": True,
                            "qualifier": "exact",
                            "precision": "year",
                            "min": "1845-01-01",
                            "max": "1845-12-31",
                            "sort": sort_key(date(1845, 1, 1), 5, 0),
                        },
                        "place": None,
                    },
                    {
                        "id": death.pk,
                        "kind": "death",
                        "description": "",
                        "date": death_date,
                        "place": None,
                    },
                ],
            },
            {
                "id": marie.pk,
                "surname": "Dupont",
                "given_names": "Marie",
                "display_name": "Marie DUPONT",
                "sex": "F",
                "birth": {"kind": "birth", "date": marie_date, "place": None},
                "death": None,
                "generations": [],
                "implex": False,
                "events": [
                    {
                        "id": marie_birth.pk,
                        "kind": "birth",
                        "description": "",
                        "date": marie_date,
                        "place": None,
                    },
                ],
            },
            {
                "id": paul.pk,
                "surname": "Martin",
                "given_names": "Paul",
                "display_name": "Paul MARTIN",
                "sex": "M",
                "birth": {"kind": "birth", "date": paul_date, "place": None},
                "death": None,
                "generations": [-1],
                "implex": False,
                "events": [
                    {
                        "id": paul_birth.pk,
                        "kind": "birth",
                        "description": "",
                        "date": paul_date,
                        "place": None,
                    },
                    {
                        "id": home.pk,
                        "kind": "residence",
                        "description": "",
                        "date": None,
                        "place": brest_json,
                    },
                ],
            },
        ],
        "unions": [
            {
                "id": u.pk,
                "partners": [jean.pk, marie.pk],
                "kind": "marriage",
                "marriage": {"kind": "marriage", "date": marriage_date, "place": brest_json},
                "events": [
                    {
                        "id": marriage.pk,
                        "kind": "marriage",
                        "description": "",
                        "date": marriage_date,
                        "place": brest_json,
                    },
                ],
            },
        ],
        "filiations": [{"child": paul.pk, "union": u.pk, "kind": "biological"}],
    }


@pytest.mark.django_db
def test_full_map_response(client):
    """Réponse complète d'une petite carte, comparée champ par champ.

    Brest est localisée ; Quimper non, mais le Finistère, qui l'englobe, l'est ; Ys n'a
    ni coordonnées, ni lieu englobant. Jean naît à Brest, épouse Marie à Brest (Pierre est
    témoin), meurt à Quimper (placé sur le Finistère), habite Ys (pas sur la carte) et est
    laboureur (sans lieu : pas sur la carte).
    """
    france = Place.objects.create(name="France", kind=Place.Kind.COUNTRY)
    finistere = Place.objects.create(
        name="Finistère",
        kind=Place.Kind.DEPARTMENT,
        parent=france,
        latitude=Decimal("48.25"),
        longitude=Decimal("-4"),
        coordinates_source=Place.CoordinatesSource.GEOCODED,
    )
    brest = Place.objects.create(
        name="Brest",
        kind=Place.Kind.MUNICIPALITY,
        parent=finistere,
        latitude=Decimal("48.390394"),
        longitude=Decimal("-4.486076"),
        coordinates_source=Place.CoordinatesSource.MANUAL,
    )
    quimper = Place.objects.create(name="Quimper", kind=Place.Kind.MUNICIPALITY, parent=finistere)
    ys = Place.objects.create(name="Ys")
    jean = Person.objects.create(surname="Martin", given_names="Jean", sex="M")
    marie = Person.objects.create(surname="Dupont", given_names="Marie", sex="F")
    pierre = Person.objects.create(surname="Martin", given_names="Pierre", sex="M")
    u = Union.objects.create(partner1=jean, partner2=marie, kind=Union.Kind.MARRIAGE)
    birth = Event.objects.create(
        kind=Event.Kind.BIRTH, person=jean, date="3 mars 1820", place=brest
    )
    death = Event.objects.create(kind=Event.Kind.DEATH, person=jean, date="1890", place=quimper)
    Event.objects.create(kind=Event.Kind.RESIDENCE, person=jean, date="1880", place=ys)
    Event.objects.create(kind=Event.Kind.OCCUPATION, person=jean, description="Laboureur")
    marriage = Event.objects.create(
        kind=Event.Kind.MARRIAGE, union=u, date="mars 1845", place=brest
    )
    EventParticipant.objects.create(
        event=marriage,
        person=pierre,
        role=EventParticipant.Role.WITNESS,
        description="frère de l'époux",
    )

    response = client.get(f"/api/v1/carte?personne={jean.pk}&generations=1")

    assert response.status_code == 200
    brest_json = {"id": brest.pk, "name": "Brest"}
    birth_date = {
        "text": "3 mars 1820",
        "gedcom": "3 MAR 1820",
        "interpreted": True,
        "qualifier": "exact",
        "precision": "day",
        "min": "1820-03-03",
        "max": "1820-03-03",
        "sort": sort_key(date(1820, 3, 3), 5, 2),
    }
    death_date = {
        "text": "1890",
        "gedcom": "1890",
        "interpreted": True,
        "qualifier": "exact",
        "precision": "year",
        "min": "1890-01-01",
        "max": "1890-12-31",
        "sort": sort_key(date(1890, 1, 1), 5, 0),
    }
    marriage_date = {
        "text": "mars 1845",
        "gedcom": "MAR 1845",
        "interpreted": True,
        "qualifier": "exact",
        "precision": "month",
        "min": "1845-03-01",
        "max": "1845-03-31",
        "sort": sort_key(date(1845, 3, 1), 5, 1),
    }
    assert response.json() == {
        "filter": {"person": jean.pk, "branch": None, "generations": 1, "depth": None},
        "places": [
            {
                "id": finistere.pk,
                "name": "Finistère",
                "full_name": "Finistère, France",
                "kind": "department",
                "latitude": 48.25,
                "longitude": -4.0,
                "coordinates_source": "geocoded",
            },
            {
                "id": brest.pk,
                "name": "Brest",
                "full_name": "Brest, Finistère, France",
                "kind": "municipality",
                "latitude": 48.390394,
                "longitude": -4.486076,
                "coordinates_source": "manual",
            },
        ],
        "events": [
            {
                "id": birth.pk,
                "kind": "birth",
                "description": "",
                "date": birth_date,
                "place": brest_json,
                "person": jean.pk,
                "union": None,
                "participants": [],
                "located_at": brest.pk,
                "approximate": False,
            },
            {
                "id": marriage.pk,
                "kind": "marriage",
                "description": "",
                "date": marriage_date,
                "place": brest_json,
                "person": None,
                "union": u.pk,
                "participants": [
                    {"person": pierre.pk, "role": "witness", "description": "frère de l'époux"}
                ],
                "located_at": brest.pk,
                "approximate": False,
            },
            {
                "id": death.pk,
                "kind": "death",
                "description": "",
                "date": death_date,
                "place": {"id": quimper.pk, "name": "Quimper"},
                "person": jean.pk,
                "union": None,
                "participants": [],
                "located_at": finistere.pk,
                "approximate": True,
            },
        ],
        "persons": [
            {
                "id": jean.pk,
                "surname": "Martin",
                "given_names": "Jean",
                "display_name": "Jean MARTIN",
                "sex": "M",
                "birth": {"kind": "birth", "date": birth_date, "place": brest_json},
                "death": {
                    "kind": "death",
                    "date": death_date,
                    "place": {"id": quimper.pk, "name": "Quimper"},
                },
            },
            {
                "id": marie.pk,
                "surname": "Dupont",
                "given_names": "Marie",
                "display_name": "Marie DUPONT",
                "sex": "F",
                "birth": None,
                "death": None,
            },
            {
                "id": pierre.pk,
                "surname": "Martin",
                "given_names": "Pierre",
                "display_name": "Pierre MARTIN",
                "sex": "M",
                "birth": None,
                "death": None,
            },
        ],
        "unions": [
            {
                "id": u.pk,
                "partners": [jean.pk, marie.pk],
                "kind": "marriage",
                "marriage": {"kind": "marriage", "date": marriage_date, "place": brest_json},
            },
        ],
        "filiations": [],
        "summary": {
            "located": 3,
            "approximate": 1,
            "without_place": 1,
            "without_coordinates": 1,
            "limit": 5000,
            "truncated": False,
        },
    }


@pytest.mark.django_db
def test_unknown_person_is_a_json_404(client):
    """Même erreur pour chaque point d'accès qui part d'une personne."""
    for url in (
        "/api/v1/arbre/999999",
        "/api/v1/frise/999999",
        "/api/v1/carte?personne=999999",
        "/api/v1/reseau?personne=999999",
        "/api/v1/personnes/999999",
    ):
        response = client.get(url)

        assert response.status_code == 404, url
        assert response.json() == {"detail": "Aucune personne n'a l'identifiant 999999."}, url


@pytest.mark.parametrize(
    ("contract", "domain"),
    [
        pytest.param(schemas.Sex, Person.Sex.values, id="sexe"),
        pytest.param(schemas.UnionKind, Union.Kind.values, id="type-union"),
        pytest.param(schemas.FiliationKind, Filiation.Kind.values, id="type-filiation"),
        pytest.param(
            schemas.SiblingKind, [k.value for k in services.SiblingKind], id="type-fratrie"
        ),
        pytest.param(schemas.Qualifier, [q.value for q in Qualifier], id="qualificatif"),
        pytest.param(schemas.Precision, [p.value for p in Precision], id="precision"),
        pytest.param(schemas.EventKind, Event.Kind.values, id="type-evenement"),
        pytest.param(schemas.PlaceKind, Place.Kind.values, id="niveau-lieu"),
        pytest.param(
            schemas.CoordinatesSource, Place.CoordinatesSource.values, id="origine-coordonnees"
        ),
        pytest.param(schemas.ParticipantRole, EventParticipant.Role.values, id="role-participant"),
    ],
)
def test_contract_values_match_the_domain(contract, domain):
    """Le contrat recopie les valeurs du domaine : une valeur ajoutée d'un côté doit l'être
    de l'autre, délibérément (sinon la réponse serait refusée à la validation)."""
    assert set(get_args(contract)) == {str(value) for value in domain}


def test_openapi_documents_the_contract(client):
    schema = client.get("/api/v1/openapi.json").json()

    assert schema["info"]["version"] == "1"
    assert set(schema["paths"]) == {
        "/api/v1/arbre/{person_id}",
        "/api/v1/frise/{person_id}",
        "/api/v1/carte",
        "/api/v1/reseau",
        "/api/v1/reseau/positions",
        "/api/v1/parente/{person_id}/{other_id}",
        "/api/v1/personnes/{person_id}",
        "/api/v1/personnes",
    }
    components = schema["components"]["schemas"]
    for name in (
        *("Tree", "TreePerson", "PersonSummary", "Union", "Filiation", "Date"),
        *("Timeline", "TimelinePerson", "TimelineUnion", "TimeSpan", "Event"),
        *("Map", "MapPlace", "MapEvent", "MapFilter", "MapSummary", "Participant"),
        *("Network", "NetworkPerson", "NetworkPosition"),
        *("PositionInput", "PositionsUpdate", "PositionsSaved", "PositionsDeleted"),
        *("Kinship", "KinshipLink", "KinshipStep"),
    ):
        assert components[name]["description"], name
        # Chaque champ est décrit, sauf les identifiants, explicites.
        for field, spec in components[name]["properties"].items():
            assert field == "id" or spec.get("description"), f"{name}.{field}"
    # Chaque paramètre des points d'accès est décrit, sauf l'identifiant du chemin.
    for path, operations in schema["paths"].items():
        for operation in operations.values():
            for parameter in operation.get("parameters", []):
                assert parameter["in"] == "path" or parameter.get("description"), (
                    f"{path} {parameter['name']}"
                )


def test_interactive_docs_are_served_locally(client):
    """La documentation n'appelle aucun CDN : tout est servi par le projet, hors ligne."""
    html = client.get("/api/v1/docs").content.decode()

    assert "/static/ninja/swagger-ui-bundle.js" in html
    assert "cdn" not in html.lower()
