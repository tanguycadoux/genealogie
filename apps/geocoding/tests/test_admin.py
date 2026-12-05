"""Géocodage depuis l'administration : action sur la liste, bouton sur la fiche."""

from decimal import Decimal

import pytest
from django.contrib import admin
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.urls import reverse

from apps.genealogy.admin import PlaceAdmin
from apps.genealogy.models import Place
from apps.geocoding import admin as geocoding_admin
from apps.geocoding.http import ServiceRefused

from .conftest import insee

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("patched_default")]

CHANGELIST = reverse("admin:genealogy_place_changelist")


def messages(response):
    return [str(message) for message in response.context["messages"]]


def run_action(client, places):
    return client.post(
        CHANGELIST,
        {"action": "geocode_selected", ACTION_CHECKBOX_NAME: [place.pk for place in places]},
        follow=True,
    )


def test_place_admin_extended_not_replaced():
    model_admin = admin.site.get_model_admin(Place)
    assert isinstance(model_admin, PlaceAdmin)
    assert "geocode_selected" in model_admin.actions


def test_action_geocodes_and_skips_protected(admin_client, fake_http):
    brest = Place.objects.create(name="Brest", insee_code="29019")
    manual = Place.objects.create(
        name="Paris", latitude=Decimal(3), longitude=Decimal(4), coordinates_source="manual"
    )
    fake_http.insee["29019"] = insee(48.4085, -4.4996)

    response = run_action(admin_client, [brest, manual])

    assert response.status_code == 200
    texts = messages(response)
    assert "Géocodage : 1 trouvé(s), 0 introuvable(s), 1 ignoré(s), 0 erreur(s)" in texts[0]
    assert "1 lieu(x) ignoré(s)" in texts[1]
    brest.refresh_from_db()
    manual.refresh_from_db()
    assert (brest.latitude, brest.coordinates_source) == (Decimal("48.408500"), "geocoded")
    assert manual.latitude == Decimal(3)


def test_action_is_limited(admin_client, fake_http, monkeypatch):
    monkeypatch.setattr(geocoding_admin, "MAX_PLACES_PER_ACTION", 2)
    places = [Place.objects.create(name=f"Lieu {index}") for index in range(3)]

    response = run_action(admin_client, places)

    assert len(fake_http.calls) == 2
    texts = messages(response)
    assert "0 trouvé(s), 2 introuvable(s)" in texts[0]
    assert "1 lieu(x) non traité(s)" in texts[1]
    assert "python manage.py geocode_places" in texts[1]


def test_action_refreshes_already_geocoded(admin_client, fake_http):
    brest = Place.objects.create(
        name="Brest",
        insee_code="29019",
        latitude=Decimal(1),
        longitude=Decimal(2),
        coordinates_source="geocoded",
    )
    fake_http.insee["29019"] = insee(48.4085, -4.4996)
    run_action(admin_client, [brest])
    brest.refresh_from_db()
    assert brest.latitude == Decimal("48.408500")


def test_action_stops_when_refused(admin_client, fake_http):
    places = [Place.objects.create(name=f"Lieu {index}", insee_code="29019") for index in range(3)]
    fake_http.insee["29019"] = ServiceRefused("refus du service (HTTP 429)")

    texts = messages(run_action(admin_client, places))

    assert len(fake_http.calls) == 1
    assert any("Géocodage interrompu : refus du service (HTTP 429)" in text for text in texts)


# Bouton de la fiche


def geocode_url(place):
    return reverse("admin:genealogy_place_geocode", args=[place.pk])


def change_url(place):
    return reverse("admin:genealogy_place_change", args=[place.pk])


def test_button_shown_only_when_geocodable(admin_client):
    brest = Place.objects.create(name="Brest")
    manual = Place.objects.create(
        name="Paris", latitude=Decimal(3), longitude=Decimal(4), coordinates_source="manual"
    )
    assert geocode_url(brest) in admin_client.get(change_url(brest)).content.decode()
    assert geocode_url(manual) not in admin_client.get(change_url(manual)).content.decode()


def test_button_geocodes(admin_client, fake_http):
    brest = Place.objects.create(name="Brest", insee_code="29019")
    fake_http.insee["29019"] = insee(48.4085, -4.4996)

    response = admin_client.post(geocode_url(brest), follow=True)

    assert response.redirect_chain[-1][0] == change_url(brest)
    assert "Lieu géocodé : 48.408500, -4.499600." in messages(response)


def test_button_not_found(admin_client, fake_http):
    place = Place.objects.create(name="Nullepart")
    response = admin_client.post(geocode_url(place), follow=True)
    assert "Aucune coordonnée trouvée pour ce lieu." in messages(response)


def test_button_refuses_manual_and_get(admin_client, fake_http):
    manual = Place.objects.create(
        name="Paris", latitude=Decimal(3), longitude=Decimal(4), coordinates_source="manual"
    )
    response = admin_client.post(geocode_url(manual), follow=True)
    assert "jamais remplacées" in messages(response)[0]

    place = Place.objects.create(name="Brest")
    admin_client.get(geocode_url(place))
    assert fake_http.calls == []


def test_cache_admin_is_read_only(admin_client):
    response = admin_client.get(reverse("admin:geocoding_geocodingcache_changelist"))
    assert response.status_code == 200
    assert admin_client.get(reverse("admin:geocoding_geocodingcache_add")).status_code == 403
