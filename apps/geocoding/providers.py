"""Fournisseurs de coordonnées, en Python pur (sans Django ni domaine).

Chaque fournisseur a la même interface :

- ``name`` : identifiant court, enregistré dans le cache ;
- ``query(place)`` : la requête à envoyer pour ce lieu (une chaîne), ou ``None`` si
  le fournisseur ne sait pas traiter ce lieu. ``place`` est lu « à la canard » :
  ``insee_code`` et ``str(place)`` (« Brest, Finistère, Bretagne, France ») ;
- ``lookup(query, http)`` : les coordonnées ``(latitude, longitude)`` en ``float``, ou
  ``None`` si le service ne trouve rien. Lève :class:`~apps.geocoding.http.ServiceError`
  (ou :class:`~apps.geocoding.http.ServiceRefused`) si le service ne répond pas comme
  prévu. Le résultat ne dépend que de la requête : il peut donc être mis en cache.

Ajouter ou retirer un fournisseur revient à modifier la liste :data:`DEFAULT_PROVIDERS`.
Seuls des noms de lieux et des codes INSEE sont envoyés à l'extérieur.
"""

import re
from urllib.parse import quote, urlencode

from apps.geocoding.http import NotFound, ServiceError

INSEE_CODE = re.compile(r"^(\d{2}|2[AB])\d{3}$")


def _coordinates(latitude, longitude):
    """Valide et convertit une paire de coordonnées, ou lève ServiceError."""
    try:
        latitude, longitude = float(latitude), float(longitude)
    except (TypeError, ValueError):
        raise ServiceError("réponse inattendue (coordonnées illisibles)") from None
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ServiceError("réponse inattendue (coordonnées hors limites)")
    return latitude, longitude


class InseeCommuneProvider:
    """API Découpage administratif (geo.api.gouv.fr) : centre d'une commune française
    d'après son code INSEE. Gratuite, sans clé, exacte pour le code.

    Une commune ancienne, fusionnée depuis, répond 404 : le lieu passe alors au
    fournisseur suivant.
    """

    name = "insee"
    url = "https://geo.api.gouv.fr/communes/{code}?fields=centre,nom"

    def query(self, place):
        code = (getattr(place, "insee_code", "") or "").strip().upper()
        return code if INSEE_CODE.match(code) else None

    def lookup(self, query, http):
        try:
            data = http.get_json(self.url.format(code=quote(query)))
        except NotFound:
            return None
        # Forme attendue : {"centre": {"type": "Point", "coordinates": [lon, lat]}, …}
        try:
            longitude, latitude = data["centre"]["coordinates"]
        except (KeyError, TypeError, ValueError):
            raise ServiceError("réponse inattendue de geo.api.gouv.fr") from None
        return _coordinates(latitude, longitude)


# Pays reconnus en fin de hiérarchie, pour restreindre la recherche Nominatim
# (``countrycodes``) et éviter un homonyme à l'autre bout du monde. Un pays absent de
# cette liste n'est simplement pas restreint.
COUNTRY_CODES = {
    "france": "fr",
    "belgique": "be",
    "suisse": "ch",
    "luxembourg": "lu",
    "monaco": "mc",
    "allemagne": "de",
    "italie": "it",
    "espagne": "es",
    "portugal": "pt",
    "pays-bas": "nl",
    "royaume-uni": "gb",
    "angleterre": "gb",
    "irlande": "ie",
    "pologne": "pl",
    "autriche": "at",
    "algérie": "dz",
    "maroc": "ma",
    "tunisie": "tn",
    "canada": "ca",
    "états-unis": "us",
}


class NominatimProvider:
    """Nominatim (OpenStreetMap) : recherche par le nom complet du lieu, avec sa
    hiérarchie (« Brest, Finistère, Bretagne, France »).

    Conditions d'usage : au plus une requête par seconde, User-Agent explicite, réponses
    mises en cache (voir :mod:`apps.geocoding.geocoder`).
    """

    name = "nominatim"
    url = "https://nominatim.openstreetmap.org/search"

    def query(self, place):
        text = " ".join(str(place).split())
        return text or None

    def lookup(self, query, http):
        params = {"format": "jsonv2", "limit": 1, "q": query}
        country = COUNTRY_CODES.get(query.rsplit(",", 1)[-1].strip().casefold())
        if country:
            params["countrycodes"] = country
        data = http.get_json(f"{self.url}?{urlencode(params)}")
        if not isinstance(data, list):
            raise ServiceError("réponse inattendue de Nominatim")
        if not data:
            return None
        first = data[0]
        if not isinstance(first, dict):
            raise ServiceError("réponse inattendue de Nominatim")
        return _coordinates(first.get("lat"), first.get("lon"))


# Ordre de consultation : le code INSEE, exact, d'abord ; le nom ensuite.
DEFAULT_PROVIDERS = (InseeCommuneProvider(), NominatimProvider())
