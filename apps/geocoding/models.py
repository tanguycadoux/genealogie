"""Cache des réponses des fournisseurs de coordonnées.

Une requête déjà posée à un fournisseur n'est jamais renvoyée : sa réponse, y compris
« rien trouvé », est lue ici (conditions d'usage de Nominatim). La commande
``geocode_places`` permet d'ignorer (``--no-cache``) ou de vider (``--purge-cache``)
ce cache.
"""

from django.db import models


def normalize_query(query):
    """Clé de cache d'une requête : espaces réduits, casse ignorée."""
    return " ".join(query.split()).casefold()


class GeocodingCache(models.Model):
    provider = models.CharField("fournisseur", max_length=30)
    query = models.CharField("requête normalisée", max_length=500)
    found = models.BooleanField("trouvé")
    latitude = models.DecimalField(
        "latitude", max_digits=8, decimal_places=6, null=True, blank=True
    )
    longitude = models.DecimalField(
        "longitude", max_digits=9, decimal_places=6, null=True, blank=True
    )
    fetched_at = models.DateTimeField("date de la réponse", auto_now=True)

    class Meta:
        verbose_name = "réponse en cache"
        verbose_name_plural = "réponses en cache"
        ordering = ["provider", "query"]
        constraints = [
            models.UniqueConstraint(fields=["provider", "query"], name="geocoding_cache_unique"),
            models.CheckConstraint(
                condition=models.Q(found=True, latitude__isnull=False, longitude__isnull=False)
                | models.Q(found=False, latitude__isnull=True, longitude__isnull=True),
                name="geocoding_cache_coordinates_if_found",
            ),
        ]

    def __str__(self):
        return f"{self.provider} : {self.query}"
