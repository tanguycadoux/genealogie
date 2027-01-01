"""Jusqu'où l'on parcourt l'arbre : valeurs par défaut et maximums, définis une seule fois.

L'API (:mod:`apps.api.api`) s'en sert pour valider ses paramètres, les pages
(:mod:`apps.core.views`) pour borner leurs réglages. Les modules JavaScript n'en écrivent
aucun : ils les reçoivent de la page, par les attributs ``data-*`` de leur point de montage
et les bornes des curseurs.

Ce qui ne sert qu'à l'API ou qu'à une page reste défini chez elle.
"""

#: Degrés du graphe en réseau centré sur une personne.
DEFAULT_DEGREES = 2
MAX_DEGREES = 10

#: Générations d'ascendants ou de descendants (arbre, frise, carte).
DEFAULT_GENERATIONS = 3
MAX_GENERATIONS = 10

#: Ascendants de l'arbre au plus : assez pour les demander tous (l'éventail, #69). Le
#: parcours s'arrête à la dernière génération connue.
MAX_ANCESTORS = 50

#: Événements avec un lieu examinés au plus par la carte.
MAX_MAP_EVENTS = 10_000
