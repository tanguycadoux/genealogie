"""Outils communs aux tests du géocodage : aucun appel réseau n'est possible."""

from urllib.parse import parse_qs, urlsplit

import pytest

from apps.geocoding import geocoder, http


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tout appel réel échoue bruyamment : les tests passent par un faux client."""

    def refuse(*args, **kwargs):
        raise AssertionError("appel réseau interdit dans les tests")

    monkeypatch.setattr(http, "urlopen", refuse)


class FakeHttp:
    """Faux client HTTP. ``insee`` : réponses par code INSEE ; ``nominatim`` : réponses
    par texte ``q``. Une réponse est un objet JSON ou une exception à lever ; une
    requête inconnue répond 404 (INSEE) ou une liste vide (Nominatim)."""

    def __init__(self, insee=None, nominatim=None):
        self.insee = insee or {}
        self.nominatim = nominatim or {}
        self.calls = []

    def get_json(self, url):
        self.calls.append(url)
        parts = urlsplit(url)
        if parts.netloc == "geo.api.gouv.fr":
            response = self.insee.get(parts.path.rsplit("/", 1)[-1], http.NotFound(url))
        else:
            response = self.nominatim.get(parse_qs(parts.query)["q"][0], [])
        if isinstance(response, Exception):
            raise response
        return response


def insee(latitude, longitude):
    return {"centre": {"type": "Point", "coordinates": [longitude, latitude]}, "nom": "X"}


def nominatim(latitude, longitude):
    return [{"lat": str(latitude), "lon": str(longitude), "name": "X"}]


class FakeClock:
    """Horloge et sommeil simulés : ``sleep`` avance l'horloge sans attendre."""

    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def fake_http():
    return FakeHttp()


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def make_geocoder(fake_http, clock):
    """Construit un géocodeur sur le faux client, avec délais simulés."""

    def make(**options):
        throttles = {
            name: geocoder.Throttle(sleep=clock.sleep, clock=clock.clock)
            for name in ("insee", "nominatim")
        }
        return geocoder.Geocoder(
            geocoder.DEFAULT_PROVIDERS, fake_http, throttles=throttles, **options
        )

    return make


@pytest.fixture
def patched_default(monkeypatch, make_geocoder):
    """Remplace le géocodeur réel (commande, administration) par le faux."""
    monkeypatch.setattr(geocoder, "default_geocoder", make_geocoder)
