"""Tests du point d'accès « chemin de parenté » (/api/v1/parente/{id}/{id})."""

import pytest

from apps.genealogy.models import Filiation, Person, Union

pytestmark = pytest.mark.django_db


def test_contract(client):
    """Réponse complète : Jean, fils de Marie et d'un père inconnu."""
    marie = Person.objects.create(surname="Dupont", given_names="Marie", sex="F")
    jean = Person.objects.create(surname="Dupont", given_names="Jean", sex="M")
    union = Union.objects.create(partner1=marie, partner2=None)
    Filiation.objects.create(child=jean, union=union)

    response = client.get(f"/api/v1/parente/{marie.pk}/{jean.pk}")

    def summary(p, sex):
        return {
            "id": p.pk,
            "surname": "Dupont",
            "given_names": p.given_names,
            "display_name": f"{p.given_names} DUPONT",
            "sex": sex,
            "birth": None,
            "death": None,
        }

    assert response.status_code == 200
    assert response.json() == {
        "person": marie.pk,
        "other": jean.pk,
        "kind": "blood",
        "sentence": "Marie DUPONT est la mère de Jean DUPONT.",
        "links": [{"kind": "blood", "label": "mère", "ancestors": [marie.pk]}],
        "chain": [
            {"persons": [marie.pk], "relation": None},
            {"persons": [jean.pk], "relation": "fils"},
        ],
        "persons": [summary(marie, "F"), summary(jean, "M")],
        "unions": [
            {"id": union.pk, "partners": [marie.pk, None], "kind": "unknown", "marriage": None}
        ],
        "filiations": [{"child": jean.pk, "union": union.pk, "kind": "biological"}],
    }


def test_unknown_person(client):
    jean = Person.objects.create(given_names="Jean")

    for path in (f"{jean.pk}/999", f"999/{jean.pk}"):
        response = client.get(f"/api/v1/parente/{path}")
        assert response.status_code == 404
        assert "detail" in response.json()
