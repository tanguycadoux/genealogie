"""Géocodage d'un lieu : choix du fournisseur, cache, délai entre requêtes, écriture.

Pour chaque lieu, les fournisseurs sont consultés dans l'ordre (code INSEE, puis nom
complet) jusqu'au premier qui trouve. Chaque requête est d'abord cherchée dans le
cache ; seule une requête absente du cache part sur le réseau, après le délai imposé
par le fournisseur (une requête par seconde).

Les coordonnées ne sont écrites que si ``place.can_be_geocoded`` : jamais par-dessus
une saisie à la main ou une coordonnée importée. Un lieu déjà géocodé n'est regéocodé
que sur demande (``refresh=True``).
"""

import time
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from apps.genealogy.models import Place
from apps.geocoding.http import ServiceError, ServiceRefused, UrllibClient
from apps.geocoding.models import GeocodingCache, normalize_query
from apps.geocoding.providers import DEFAULT_PROVIDERS

MIN_INTERVAL = 1.0  # secondes entre deux requêtes réelles à un même fournisseur
SIX_DECIMALS = Decimal("0.000001")


class Throttle:
    """Impose un délai minimal entre deux appels réels. ``sleep`` et ``clock`` sont
    injectables : les tests les remplacent pour rester instantanés."""

    def __init__(self, interval=MIN_INTERVAL, sleep=time.sleep, clock=time.monotonic):
        self.interval = interval
        self.sleep = sleep
        self.clock = clock
        self.last = None

    def wait(self):
        if self.last is not None:
            remaining = self.interval - (self.clock() - self.last)
            if remaining > 0:
                self.sleep(remaining)
        self.last = self.clock()


# Un délai par fournisseur, partagé par tout le processus : deux actions de
# l'administration lancées coup sur coup le respectent aussi.
_THROTTLES = {provider.name: Throttle() for provider in DEFAULT_PROVIDERS}


class Status(StrEnum):
    FOUND = "trouvé"
    NOT_FOUND = "introuvable"
    SKIPPED = "ignoré"
    ERROR = "erreur"


@dataclass
class Outcome:
    """Résultat du géocodage d'un lieu."""

    status: Status
    provider: str = ""  # fournisseur qui a trouvé
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    from_cache: bool = False  # réponse obtenue sans aucun appel réseau
    reason: str = ""  # pourquoi ignoré, ou message d'erreur


def round6(value):
    return Decimal(str(value)).quantize(SIX_DECIMALS, rounding=ROUND_HALF_UP)


class Geocoder:
    """Géocode des lieux.

    - ``providers`` : fournisseurs, dans l'ordre de consultation ;
    - ``http`` : client HTTP (``get_json(url)``) ;
    - ``throttles`` : un :class:`Throttle` par nom de fournisseur ;
    - ``use_cache`` : ``False`` ignore les réponses en cache (elles sont tout de même
      mises à jour) ;
    - ``dry_run`` : ne rien écrire sur les lieux (le cache, lui, est rempli : une
      simulation relancée ne refait pas les mêmes requêtes).
    """

    def __init__(self, providers, http, throttles=None, use_cache=True, dry_run=False):
        self.providers = providers
        self.http = http
        self.throttles = throttles if throttles is not None else {}
        self.use_cache = use_cache
        self.dry_run = dry_run

    def geocode(self, place, refresh=False):
        """Cherche et écrit les coordonnées d'un lieu. Lève :class:`ServiceRefused` si un
        fournisseur refuse nos requêtes : l'appelant doit alors s'arrêter."""
        if not place.can_be_geocoded:
            return Outcome(Status.SKIPPED, reason="coordonnées saisies ou importées")
        if place.has_coordinates and not refresh:
            return Outcome(Status.SKIPPED, reason="déjà géocodé")

        from_cache, errors = True, []
        for provider in self.providers:
            query = provider.query(place)
            if query is None:
                continue
            try:
                coordinates, cached = self._lookup(provider, query)
            except ServiceRefused:
                raise
            except ServiceError as error:
                errors.append(f"{provider.name} : {error}")
                from_cache = False
                continue
            from_cache = from_cache and cached
            if coordinates is not None:
                latitude, longitude = coordinates
                self._write(place, latitude, longitude)
                return Outcome(Status.FOUND, provider.name, latitude, longitude, from_cache)
        if errors:
            return Outcome(Status.ERROR, reason=" ; ".join(errors))
        return Outcome(Status.NOT_FOUND, from_cache=from_cache)

    def _lookup(self, provider, query):
        """Coordonnées arrondies (ou ``None``) et vrai si elles viennent du cache."""
        key = normalize_query(query)
        if self.use_cache:
            entry = GeocodingCache.objects.filter(provider=provider.name, query=key).first()
            if entry is not None:
                coordinates = (entry.latitude, entry.longitude) if entry.found else None
                return coordinates, True
        throttle = self.throttles.get(provider.name)
        if throttle is not None:
            throttle.wait()
        result = provider.lookup(query, self.http)
        coordinates = None if result is None else (round6(result[0]), round6(result[1]))
        GeocodingCache.objects.update_or_create(
            provider=provider.name,
            query=key,
            defaults={
                "found": coordinates is not None,
                "latitude": coordinates and coordinates[0],
                "longitude": coordinates and coordinates[1],
            },
        )
        return coordinates, False

    def _write(self, place, latitude, longitude):
        if self.dry_run:
            return
        place.latitude, place.longitude = latitude, longitude
        place.coordinates_source = Place.CoordinatesSource.GEOCODED
        place.save(update_fields=["latitude", "longitude", "coordinates_source"])


def default_geocoder(**options):
    """Le géocodeur réel : fournisseurs par défaut, client ``urllib``, délais partagés.
    Les tests remplacent cette fonction pour ne faire aucun appel réseau."""
    return Geocoder(DEFAULT_PROVIDERS, UrllibClient(), throttles=_THROTTLES, **options)


class Summary:
    """Décompte des résultats, pour la commande et l'administration."""

    def __init__(self):
        self.counts = dict.fromkeys(Status, 0)
        self.from_cache = 0

    def add(self, outcome):
        self.counts[outcome.status] += 1
        if outcome.from_cache and outcome.status in (Status.FOUND, Status.NOT_FOUND):
            self.from_cache += 1

    def __str__(self):
        return (
            f"{self.counts[Status.FOUND]} trouvé(s), {self.counts[Status.NOT_FOUND]} "
            f"introuvable(s), {self.counts[Status.SKIPPED]} ignoré(s), "
            f"{self.counts[Status.ERROR]} erreur(s) ; {self.from_cache} réponse(s) "
            "depuis le cache"
        )
