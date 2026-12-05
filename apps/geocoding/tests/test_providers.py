"""Fournisseurs, sur des réponses simulées (aucun appel réseau)."""

from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from apps.geocoding.http import NotFound, ServiceError, ServiceRefused
from apps.geocoding.providers import InseeCommuneProvider, NominatimProvider

from .conftest import FakeHttp, insee, nominatim

INSEE = InseeCommuneProvider()
NOMINATIM = NominatimProvider()


class Place(SimpleNamespace):
    def __str__(self):
        return self.label


# Requêtes


@pytest.mark.parametrize(
    ("code", "query"),
    [("29019", "29019"), ("2a004", "2A004"), ("", None), ("2900", None), ("29/../1", None)],
)
def test_insee_query(code, query):
    assert INSEE.query(Place(insee_code=code, label="X")) == query


def test_nominatim_query_uses_the_hierarchy():
    place = Place(insee_code="", label="Brest,  Finistère, Bretagne, France")
    assert NOMINATIM.query(place) == "Brest, Finistère, Bretagne, France"


# INSEE


def test_insee_found():
    http = FakeHttp(insee={"29019": insee(48.4085, -4.4996)})
    assert INSEE.lookup("29019", http) == (48.4085, -4.4996)
    assert http.calls == ["https://geo.api.gouv.fr/communes/29019?fields=centre,nom"]


def test_insee_404_is_not_found():
    assert INSEE.lookup("29999", FakeHttp()) is None


@pytest.mark.parametrize(
    "response",
    [{"nom": "Brest"}, {"centre": None}, {"centre": {"coordinates": [1]}}, [], "texte"],
)
def test_insee_unexpected_json(response):
    with pytest.raises(ServiceError):
        INSEE.lookup("29019", FakeHttp(insee={"29019": response}))


@pytest.mark.parametrize("error", [ServiceRefused("429"), ServiceError("réseau")])
def test_insee_errors_propagate(error):
    with pytest.raises(type(error)):
        INSEE.lookup("29019", FakeHttp(insee={"29019": error}))


# Nominatim


def test_nominatim_found_with_country_code():
    http = FakeHttp(nominatim={"Lyon, France": nominatim(45.7578137, 4.8320114)})
    assert NOMINATIM.lookup("Lyon, France", http) == (45.7578137, 4.8320114)
    params = parse_qs(urlsplit(http.calls[0]).query)
    assert params == {
        "format": ["jsonv2"],
        "limit": ["1"],
        "q": ["Lyon, France"],
        "countrycodes": ["fr"],
    }


def test_nominatim_unknown_country_is_not_restricted():
    http = FakeHttp()
    NOMINATIM.lookup("Ville, Utopie", http)
    assert "countrycodes" not in parse_qs(urlsplit(http.calls[0]).query)


def test_nominatim_nothing_found():
    assert NOMINATIM.lookup("Introuvable, France", FakeHttp()) is None


@pytest.mark.parametrize(
    "response",
    [{"lat": "1"}, ["texte"], [{"lat": "x", "lon": "2"}], [{"lat": "95", "lon": "2"}], [{}]],
)
def test_nominatim_unexpected_json(response):
    with pytest.raises(ServiceError):
        NOMINATIM.lookup("Lyon, France", FakeHttp(nominatim={"Lyon, France": response}))


@pytest.mark.parametrize("error", [ServiceRefused("429"), ServiceError("503"), NotFound("x")])
def test_nominatim_errors_propagate(error):
    with pytest.raises(type(error)):
        NOMINATIM.lookup("Lyon, France", FakeHttp(nominatim={"Lyon, France": error}))
