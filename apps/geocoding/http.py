"""Couche HTTP du géocodage, en Python pur (bibliothèque standard, sans Django).

Un client HTTP n'a qu'une méthode, ``get_json(url)``, qui renvoie le JSON décodé ou
lève l'une des exceptions ci-dessous. Les fournisseurs ne connaissent que cette
interface : les tests la remplacent par un faux client, sans aucun appel réseau.
"""

import json
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

# Générique : ni nom, ni adresse, ni URL personnelle (conditions d'usage de Nominatim).
USER_AGENT = "genealogie-geocodage/1.0"
TIMEOUT = 10  # secondes


class ServiceError(Exception):
    """Le service n'a pas donné de réponse exploitable (réseau, 5xx, JSON illisible…).
    Passagère : le lieu est compté en erreur, le traitement continue."""


class ServiceRefused(ServiceError):
    """Le service refuse nos requêtes (429 : trop de requêtes, 403 : accès bloqué).
    Insister aggraverait les choses : le traitement s'arrête."""


class NotFound(ServiceError):
    """Le service répond 404. Un fournisseur pour qui 404 signifie « rien trouvé »
    l'intercepte ; pour les autres, c'est une erreur comme une autre."""


class UrllibClient:
    """Client HTTP réel, par ``urllib.request``, avec délai d'attente."""

    def __init__(self, user_agent=USER_AGENT, timeout=TIMEOUT):
        self.user_agent = user_agent
        self.timeout = timeout

    def get_json(self, url):
        request = Request(
            url, headers={"User-Agent": self.user_agent, "Accept": "application/json"}
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                body = response.read()
        except HTTPError as error:
            if error.code == 404:
                raise NotFound(url) from None
            if error.code in (403, 429):
                raise ServiceRefused(f"refus du service (HTTP {error.code})") from None
            raise ServiceError(f"erreur du service (HTTP {error.code})") from None
        except (OSError, HTTPException) as error:  # URLError, délai dépassé, connexion coupée
            reason = error.reason if isinstance(error, URLError) else error
            raise ServiceError(f"erreur réseau ({reason})") from None
        try:
            return json.loads(body)
        except ValueError:
            raise ServiceError("réponse illisible (JSON invalide)") from None
