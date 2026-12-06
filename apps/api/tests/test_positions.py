"""Tests des positions du graphe en réseau : lecture dans /api/v1/reseau, écriture par
/api/v1/reseau/positions (CSRF exigé)."""

import json

import pytest
from django.test import Client

from apps.api import schemas
from apps.genealogy.models import Filiation, Person, Union
from apps.layouts import models as layout_models
from apps.layouts import services as layouts
from apps.layouts.models import NetworkPosition

pytestmark = pytest.mark.django_db

URL = "/api/v1/reseau/positions"


def people(count: int) -> list[Person]:
    return Person.objects.bulk_create(Person(given_names=f"P{i}") for i in range(count))


def put(client, positions, **extra):
    return client.put(
        URL, json.dumps({"positions": positions}), content_type="application/json", **extra
    )


def test_contract_bounds_match_the_layouts_app():
    assert schemas.MAX_POSITIONS == layouts.MAX_BATCH
    assert schemas.MAX_COORDINATE == layout_models.MAX_COORDINATE


def test_network_gives_saved_positions(client):
    a, b = people(2)
    Filiation.objects.create(child=b, union=Union.objects.create(partner1=a))
    NetworkPosition.objects.create(person=a, x=12.5, y=-3, pinned=True)

    network = client.get("/api/v1/reseau", {"personne": a.pk}).json()
    positions = {p["id"]: p["position"] for p in network["persons"]}

    assert positions == {a.pk: {"x": 12.5, "y": -3.0, "pinned": True}, b.pk: None}
    whole = client.get("/api/v1/reseau").json()
    assert {p["id"]: p["position"] for p in whole["persons"]} == positions


def test_save_positions(client):
    a, b = people(2)
    response = put(
        client,
        [
            {"person": a.pk, "x": 1, "y": 2, "pinned": True},
            {"person": b.pk, "x": 3.25, "y": 4},
            {"person": 999_999, "x": 0, "y": 0},
        ],
    )

    assert response.status_code == 200, response.content
    assert response.json() == {"saved": 2, "kept": [], "unknown": [999_999]}
    saved = {p.person_id: (p.x, p.y, p.pinned) for p in NetworkPosition.objects.all()}
    assert saved == {a.pk: (1, 2, True), b.pk: (3.25, 4, False)}


def test_computed_position_keeps_a_pinned_one(client):
    (a,) = people(1)
    NetworkPosition.objects.create(person=a, x=1, y=1, pinned=True)

    response = put(client, [{"person": a.pk, "x": 5, "y": 5, "pinned": False}])

    assert response.json() == {"saved": 0, "kept": [a.pk], "unknown": []}


@pytest.mark.parametrize(
    ("positions", "parameter", "message"),
    [
        ([{"person": 1, "x": 2_000_000, "y": 0}], "positions[0].x", "inférieur ou égal"),
        ([{"person": 1, "x": 0, "y": "abc"}], "positions[0].y", "doit être un nombre."),
        ([{"person": 0, "x": 0, "y": 0}], "positions[0].person", "supérieur ou égal à 1"),
        ([{"x": 0, "y": 0}], "positions[0].person", "est obligatoire."),
        ([{"person": 1, "x": 0, "y": 0, "pinned": "peut-être"}], "positions[0].pinned", "true"),
        (
            [{"person": 1, "x": 0, "y": 0}] * (schemas.MAX_POSITIONS + 1),
            "positions",
            f"au plus {schemas.MAX_POSITIONS} élément(s)",
        ),
    ],
)
def test_invalid_positions_are_a_422_in_french(client, positions, parameter, message):
    response = put(client, positions)

    assert response.status_code == 422
    errors = response.json()["errors"]
    assert errors[0]["parameter"] == parameter
    assert message in errors[0]["message"]
    assert not NetworkPosition.objects.exists()


def test_infinite_coordinates_are_refused(client):
    response = client.put(
        URL,
        '{"positions": [{"person": 1, "x": Infinity, "y": 0}]}',
        content_type="application/json",
    )

    assert response.status_code == 422


@pytest.mark.parametrize("count", [3, 400])
def test_save_queries_do_not_depend_on_the_batch_size(client, django_assert_num_queries, count):
    persons = people(count)
    positions = [{"person": p.pk, "x": 1, "y": 1, "pinned": True} for p in persons]

    # SAVEPOINT, personnes existantes, INSERT … ON CONFLICT, RELEASE SAVEPOINT.
    with django_assert_num_queries(4):
        assert put(client, positions).json()["saved"] == count


def test_release_one_person(client):
    a, b = people(2)
    NetworkPosition.objects.bulk_create(
        [NetworkPosition(person=a, x=0, y=0, pinned=True), NetworkPosition(person=b, x=0, y=0)]
    )

    assert client.delete(f"{URL}/{a.pk}").json() == {"deleted": 1}
    assert client.delete(f"{URL}/{a.pk}").json() == {"deleted": 0}
    assert list(NetworkPosition.objects.values_list("person", flat=True)) == [b.pk]
    response = client.delete(f"{URL}/999999")
    assert response.status_code == 404
    assert response.json()["detail"] == "Aucune personne n'a l'identifiant 999999."


def test_reset_the_layout(client):
    a, b = people(2)
    NetworkPosition.objects.bulk_create(
        [NetworkPosition(person=a, x=0, y=0), NetworkPosition(person=b, x=0, y=0)]
    )

    assert client.delete(URL).json() == {"deleted": 2}
    assert not NetworkPosition.objects.exists()


@pytest.mark.parametrize(
    "request_",
    [
        lambda c, pk: put(c, [{"person": pk, "x": 0, "y": 0}]),
        lambda c, pk: c.delete(f"{URL}/{pk}"),
        lambda c, pk: c.delete(URL),
    ],
    ids=["enregistrer", "liberer", "reinitialiser"],
)
def test_writes_require_the_csrf_token(request_):
    (a,) = people(1)
    NetworkPosition.objects.create(person=a, x=5, y=5, pinned=True)
    client = Client(enforce_csrf_checks=True)

    response = request_(client, a.pk)

    assert response.status_code == 403
    assert "CSRF" in response.json()["detail"]
    assert NetworkPosition.objects.get().x == 5

    # Avec le jeton de la page (cookie et en-tête), l'écriture passe.
    client.get(f"/reseau/{a.pk}/")
    token = client.cookies["csrftoken"].value
    client.defaults["HTTP_X_CSRFTOKEN"] = token
    assert request_(client, a.pk).status_code == 200


def test_reading_needs_no_csrf_token():
    client = Client(enforce_csrf_checks=True)

    assert client.get("/api/v1/reseau").status_code == 200
