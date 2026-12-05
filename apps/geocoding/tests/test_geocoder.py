"""Géocodeur : choix du fournisseur, cache, délai, écriture des coordonnées."""

from decimal import Decimal

import pytest

from apps.genealogy.models import Place
from apps.geocoding.geocoder import Status, Throttle
from apps.geocoding.http import ServiceError, ServiceRefused
from apps.geocoding.models import GeocodingCache

from .conftest import insee, nominatim

pytestmark = pytest.mark.django_db

BREST = "Brest, Finistère, Bretagne, France"


@pytest.fixture
def brest():
    france = Place.objects.create(name="France", kind=Place.Kind.COUNTRY)
    bretagne = Place.objects.create(name="Bretagne", kind=Place.Kind.REGION, parent=france)
    finistere = Place.objects.create(name="Finistère", kind=Place.Kind.DEPARTMENT, parent=bretagne)
    return Place.objects.create(
        name="Brest", kind=Place.Kind.MUNICIPALITY, parent=finistere, insee_code="29019"
    )


def coordinates(place):
    place.refresh_from_db()
    return place.latitude, place.longitude, place.coordinates_source


# Choix du fournisseur


def test_insee_first(brest, fake_http, make_geocoder):
    fake_http.insee["29019"] = insee(48.4085, -4.4996)
    fake_http.nominatim[BREST] = nominatim(1, 2)

    outcome = make_geocoder().geocode(brest)

    assert (outcome.status, outcome.provider, outcome.from_cache) == (Status.FOUND, "insee", False)
    assert coordinates(brest) == (Decimal("48.408500"), Decimal("-4.499600"), "geocoded")
    assert len(fake_http.calls) == 1


def test_falls_back_to_nominatim_on_404(brest, fake_http, make_geocoder):
    fake_http.nominatim[BREST] = nominatim(48.3912324, -4.4851141)

    outcome = make_geocoder().geocode(brest)

    assert (outcome.status, outcome.provider) == (Status.FOUND, "nominatim")
    assert len(fake_http.calls) == 2


def test_falls_back_to_nominatim_on_insee_error(brest, fake_http, make_geocoder):
    fake_http.insee["29019"] = ServiceError("HTTP 503")
    fake_http.nominatim[BREST] = nominatim(48.39, -4.48)
    assert make_geocoder().geocode(brest).status == Status.FOUND


def test_without_insee_code_nominatim_only(brest, fake_http, make_geocoder):
    finistere = brest.parent
    fake_http.nominatim["Finistère, Bretagne, France"] = nominatim(48.2, -4.0)

    assert make_geocoder().geocode(finistere).provider == "nominatim"
    assert len(fake_http.calls) == 1


def test_coordinates_rounded_to_six_decimals(brest, fake_http, make_geocoder):
    fake_http.insee["29019"] = insee(48.12345649, -4.1234565)
    make_geocoder().geocode(brest)
    assert coordinates(brest)[:2] == (Decimal("48.123456"), Decimal("-4.123457"))


def test_not_found(brest, fake_http, make_geocoder):
    outcome = make_geocoder().geocode(brest)
    assert outcome.status == Status.NOT_FOUND
    assert coordinates(brest) == (None, None, "")


def test_error_when_nothing_found_and_a_service_failed(brest, fake_http, make_geocoder):
    fake_http.nominatim[BREST] = ServiceError("erreur réseau")
    outcome = make_geocoder().geocode(brest)
    assert outcome.status == Status.ERROR
    assert "nominatim" in outcome.reason
    # Une erreur n'est pas mise en cache : la requête sera retentée.
    assert not GeocodingCache.objects.filter(provider="nominatim").exists()


def test_refusal_propagates(brest, fake_http, make_geocoder):
    fake_http.insee["29019"] = ServiceRefused("HTTP 429")
    with pytest.raises(ServiceRefused):
        make_geocoder().geocode(brest)
    assert len(fake_http.calls) == 1


# Respect des coordonnées existantes


def test_imported_never_overwritten(brest, fake_http, make_geocoder):
    # Une coordonnée saisie à la main est protégée de même (Place.can_be_geocoded, testé
    # dans genealogy) : voir aussi les tests de la commande et de l'administration.
    source = "imported"
    Place.objects.filter(pk=brest.pk).update(
        latitude=Decimal(1), longitude=Decimal(2), coordinates_source=source
    )
    brest.refresh_from_db()
    fake_http.insee["29019"] = insee(48.4085, -4.4996)

    outcome = make_geocoder().geocode(brest, refresh=True)

    assert outcome.status == Status.SKIPPED
    assert coordinates(brest) == (Decimal(1), Decimal(2), source)
    assert fake_http.calls == []


def test_already_geocoded_only_on_request(brest, fake_http, make_geocoder):
    Place.objects.filter(pk=brest.pk).update(
        latitude=Decimal(1), longitude=Decimal(2), coordinates_source="geocoded"
    )
    brest.refresh_from_db()
    fake_http.insee["29019"] = insee(48.4085, -4.4996)
    coder = make_geocoder()

    assert coder.geocode(brest).status == Status.SKIPPED
    assert coder.geocode(brest, refresh=True).status == Status.FOUND
    assert coordinates(brest)[0] == Decimal("48.408500")


def test_dry_run_writes_nothing_but_fills_cache(brest, fake_http, make_geocoder):
    fake_http.insee["29019"] = insee(48.4085, -4.4996)
    assert make_geocoder(dry_run=True).geocode(brest).status == Status.FOUND
    assert coordinates(brest) == (None, None, "")
    assert GeocodingCache.objects.filter(provider="insee", query="29019").exists()


# Cache


def test_cached_answer_is_not_asked_again(brest, fake_http, make_geocoder, clock):
    fake_http.insee["29019"] = insee(48.4085, -4.4996)
    make_geocoder().geocode(brest)
    Place.objects.filter(pk=brest.pk).update(latitude=None, longitude=None, coordinates_source="")
    brest.refresh_from_db()

    outcome = make_geocoder().geocode(brest)

    assert (outcome.status, outcome.from_cache) == (Status.FOUND, True)
    assert len(fake_http.calls) == 1
    assert coordinates(brest)[2] == "geocoded"


def test_not_found_is_cached(brest, fake_http, make_geocoder):
    make_geocoder().geocode(brest)
    assert len(fake_http.calls) == 2
    assert set(GeocodingCache.objects.values_list("provider", "query", "found")) == {
        ("insee", "29019", False),
        ("nominatim", BREST.casefold(), False),
    }

    outcome = make_geocoder().geocode(brest)

    assert (outcome.status, outcome.from_cache) == (Status.NOT_FOUND, True)
    assert len(fake_http.calls) == 2


def test_cache_key_is_normalized(brest, fake_http, make_geocoder):
    GeocodingCache.objects.create(provider="insee", query="29019", found=False)
    GeocodingCache.objects.create(
        provider="nominatim",
        query="brest, finistère, bretagne, france",
        found=True,
        latitude=Decimal("48.1"),
        longitude=Decimal("-4.1"),
    )
    outcome = make_geocoder().geocode(brest)
    assert (outcome.status, outcome.provider, outcome.from_cache) == (
        Status.FOUND,
        "nominatim",
        True,
    )
    assert fake_http.calls == []


def test_ignore_cache_asks_again_and_updates(brest, fake_http, make_geocoder):
    GeocodingCache.objects.create(provider="insee", query="29019", found=False)
    fake_http.insee["29019"] = insee(48.4085, -4.4996)

    outcome = make_geocoder(use_cache=False).geocode(brest)

    assert (outcome.status, outcome.from_cache) == (Status.FOUND, False)
    assert GeocodingCache.objects.get(provider="insee").found


# Délai entre requêtes


def test_delay_only_between_real_calls(brest, fake_http, make_geocoder, clock):
    rennes = Place.objects.create(name="Rennes", insee_code="35238")
    fake_http.insee["29019"] = insee(48.4085, -4.4996)
    fake_http.insee["35238"] = insee(48.11, -1.68)
    coder = make_geocoder()

    coder.geocode(brest)
    coder.geocode(rennes)
    assert clock.sleeps == [1.0]  # pas d'attente avant le premier appel

    for place in (brest, rennes):
        Place.objects.filter(pk=place.pk).update(
            latitude=None, longitude=None, coordinates_source=""
        )
        place.refresh_from_db()
        coder.geocode(place)
    assert clock.sleeps == [1.0]  # réponses du cache : aucune attente


def test_throttle_waits_only_the_remaining_time(clock):
    throttle = Throttle(interval=1.0, sleep=clock.sleep, clock=clock.clock)
    throttle.wait()
    clock.now += 0.3
    throttle.wait()
    clock.now += 2
    throttle.wait()
    assert clock.sleeps == [pytest.approx(0.7)]
