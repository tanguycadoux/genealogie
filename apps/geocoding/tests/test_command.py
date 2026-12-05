"""Commande ``geocode_places`` et ses options, sur le faux client HTTP."""

from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import CommandError, call_command

from apps.genealogy.models import Place
from apps.geocoding.http import ServiceError, ServiceRefused
from apps.geocoding.models import GeocodingCache

from .conftest import insee, nominatim

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("patched_default")]


def geocode(*options):
    out = StringIO()
    call_command("geocode_places", *options, stdout=out)
    return out.getvalue()


@pytest.fixture
def places(fake_http):
    """Une commune (INSEE), un département (Nominatim), un lieu introuvable, un lieu
    déjà géocodé, un lieu saisi à la main."""
    france = Place.objects.create(name="France", kind=Place.Kind.COUNTRY)
    brest = Place.objects.create(
        name="Brest", kind=Place.Kind.MUNICIPALITY, parent=france, insee_code="29019"
    )
    finistere = Place.objects.create(name="Finistère", kind=Place.Kind.DEPARTMENT, parent=france)
    nowhere = Place.objects.create(name="Nullepart", kind=Place.Kind.LOCALITY, parent=france)
    geocoded = Place.objects.create(
        name="Lyon",
        parent=france,
        latitude=Decimal(1),
        longitude=Decimal(2),
        coordinates_source="geocoded",
    )
    manual = Place.objects.create(
        name="Paris",
        parent=france,
        latitude=Decimal(3),
        longitude=Decimal(4),
        coordinates_source="manual",
    )
    fake_http.insee["29019"] = insee(48.4085, -4.4996)
    fake_http.nominatim["France"] = nominatim(46.6, 1.88)
    fake_http.nominatim["Finistère, France"] = nominatim(48.2, -4.0)
    fake_http.nominatim["Lyon, France"] = nominatim(45.75, 4.83)
    return {
        "france": france,
        "brest": brest,
        "finistere": finistere,
        "nowhere": nowhere,
        "geocoded": geocoded,
        "manual": manual,
    }


def source(place):
    place.refresh_from_db()
    return place.coordinates_source


def test_default_geocodes_places_without_coordinates(places, fake_http):
    output = geocode()

    assert "4 lieu(x) à traiter." in output
    assert "[2/4] Brest, France : trouvé (48.408500, -4.499600) [insee]" in output
    assert "Nullepart, France : introuvable" in output
    assert "Résumé : 3 trouvé(s), 1 introuvable(s), 0 ignoré(s), 0 erreur(s)" in output
    assert "Géocodage terminé." in output
    assert [source(places[name]) for name in ("brest", "finistere", "nowhere")] == [
        "geocoded",
        "geocoded",
        "",
    ]
    places["geocoded"].refresh_from_db()
    assert places["geocoded"].latitude == Decimal(1)
    assert source(places["manual"]) == "manual"


def test_second_run_uses_cache(places, fake_http):
    geocode()
    calls = len(fake_http.calls)

    output = geocode()

    assert "1 lieu(x) à traiter." in output
    assert "introuvable [cache]" in output
    assert "1 réponse(s) depuis le cache" in output
    assert len(fake_http.calls) == calls


def test_no_cache_and_purge(places, fake_http):
    geocode()
    calls = len(fake_http.calls)
    geocode("--no-cache")
    assert len(fake_http.calls) == calls + 1  # Nullepart, redemandé à Nominatim

    output = geocode("--purge-cache", "--dry-run")
    assert "Cache vidé" in output
    assert GeocodingCache.objects.count() == 1  # la seule requête de cette simulation


def test_refresh(places, fake_http):
    output = geocode("--refresh")
    assert "5 lieu(x) à traiter." in output
    places["geocoded"].refresh_from_db()
    assert places["geocoded"].latitude == Decimal("45.750000")
    assert source(places["manual"]) == "manual"


def test_dry_run(places):
    output = geocode("--dry-run")
    assert "3 trouvé(s)" in output
    assert "aucune coordonnée enregistrée" in output
    assert source(places["brest"]) == ""


def test_limit_and_level(places, fake_http):
    output = geocode("--limit", "1")
    assert "1 lieu(x) à traiter." in output
    assert source(places["france"]) == "geocoded"
    assert source(places["brest"]) == ""

    output = geocode("--niveau", "municipality", "--niveau", "locality")
    assert "2 lieu(x) à traiter." in output
    assert source(places["brest"]) == "geocoded"
    assert source(places["finistere"]) == ""


def test_invalid_limit():
    with pytest.raises(CommandError, match="--limit"):
        geocode("--limit", "0")


def test_error_is_counted_and_processing_continues(places, fake_http):
    fake_http.nominatim["France"] = ServiceError("erreur réseau (délai dépassé)")
    output = geocode()
    assert "France : erreur (nominatim : erreur réseau (délai dépassé))" in output
    assert "2 trouvé(s), 1 introuvable(s), 0 ignoré(s), 1 erreur(s)" in output
    assert source(places["brest"]) == "geocoded"


def test_stops_after_consecutive_errors(fake_http):
    for index in range(7):
        Place.objects.create(name=f"Lieu {index}")
        fake_http.nominatim[f"Lieu {index}"] = ServiceError("erreur réseau")
    with pytest.raises(CommandError, match="5 erreurs d'affilée"):
        geocode()
    assert len(fake_http.calls) == 5


def test_stops_cleanly_when_refused(places, fake_http):
    fake_http.insee["29019"] = ServiceRefused("refus du service (HTTP 429)")
    out = StringIO()
    with pytest.raises(CommandError, match="HTTP 429"):
        call_command("geocode_places", stdout=out)
    assert "Résumé : 1 trouvé(s)" in out.getvalue()
    # Rien n'est relancé après le refus.
    assert fake_http.calls[-1].startswith("https://geo.api.gouv.fr/")
    assert source(places["finistere"]) == ""
