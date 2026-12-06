"""Disposition des affichages : où chaque personne est dessinée.

Un état d'affichage, pas le domaine : effacer ces données ne perd aucune information
généalogique, seulement la façon de la montrer. Le domaine ne connaît pas cette
application ; elle se contente de désigner les personnes.
"""

from django.db import models

#: Coordonnée la plus grande acceptée, en valeur absolue (unités du dessin).
MAX_COORDINATE = 1_000_000


class NetworkPosition(models.Model):
    """La place d'une personne dans le graphe en réseau.

    Un seul plan pour tout le réseau, quelle que soit la personne centrale : une
    personne a au plus une position. ``pinned`` : placée à la main (elle reste où on l'a
    posée) ; sinon, calculée par les forces et gardée pour repartir de la même
    disposition au chargement suivant.
    """

    person = models.OneToOneField(
        "genealogy.Person",
        on_delete=models.CASCADE,
        related_name="network_position",
        verbose_name="personne",
    )
    x = models.FloatField("abscisse")
    y = models.FloatField("ordonnée")
    pinned = models.BooleanField("épinglée", default=False)
    updated_at = models.DateTimeField("mise à jour", auto_now=True)

    class Meta:
        verbose_name = "position dans le graphe en réseau"
        verbose_name_plural = "positions dans le graphe en réseau"
        ordering = ["person"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    x__gte=-MAX_COORDINATE,
                    x__lte=MAX_COORDINATE,
                    y__gte=-MAX_COORDINATE,
                    y__lte=MAX_COORDINATE,
                ),
                name="network_position_bounded",
            ),
        ]

    def __str__(self):
        return f"{self.person_id} : ({self.x:g}, {self.y:g}){' épinglée' if self.pinned else ''}"
