"""Commande ``python manage.py geocode_places`` : cherche les coordonnées des lieux.

Par défaut, traite les lieux sans coordonnées. Les coordonnées saisies à la main ou
importées ne sont jamais remplacées ; un lieu déjà géocodé ne l'est à nouveau qu'avec
``--refresh``. Seuls des noms de lieux et des codes INSEE sont envoyés à l'extérieur
(geo.api.gouv.fr, puis Nominatim), au plus une requête par seconde et par service ;
les réponses sont gardées en cache.

Une erreur passagère (réseau, erreur du service) est comptée et le traitement continue,
sauf après plusieurs erreurs d'affilée ; un refus du service (429, 403) arrête tout.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from apps.genealogy.models import Place
from apps.geocoding import geocoder
from apps.geocoding.http import ServiceRefused
from apps.geocoding.models import GeocodingCache

# Au-delà, le réseau ou le service est probablement indisponible : inutile d'insister.
MAX_CONSECUTIVE_ERRORS = 5


class Command(BaseCommand):
    help = (
        "Cherche les coordonnées des lieux qui n'en ont pas (code INSEE par geo.api.gouv.fr, "
        "sinon nom complet par Nominatim/OpenStreetMap). Ne remplace jamais une coordonnée "
        "saisie à la main ou importée."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Chercher sans enregistrer les coordonnées (les réponses vont dans le cache).",
        )
        parser.add_argument("--limit", type=int, metavar="N", help="Traiter au plus N lieux.")
        parser.add_argument(
            "--refresh",
            action="store_true",
            help="Géocoder à nouveau les lieux déjà géocodés.",
        )
        parser.add_argument(
            "--niveau",
            choices=Place.Kind.values,
            action="append",
            help="Ne traiter que ce niveau de lieu (option répétable).",
        )
        parser.add_argument(
            "--no-cache",
            action="store_true",
            help="Ignorer les réponses en cache et interroger à nouveau les services.",
        )
        parser.add_argument(
            "--purge-cache",
            action="store_true",
            help="Vider le cache avant de commencer.",
        )

    def handle(self, *args, dry_run, limit, refresh, niveau, no_cache, purge_cache, **options):
        if limit is not None and limit < 1:
            raise CommandError("--limit doit être un entier positif.")
        if purge_cache:
            deleted, _ = GeocodingCache.objects.all().delete()
            self.stdout.write(f"Cache vidé ({deleted} réponse(s)).")

        sources = Q(coordinates_source="")
        if refresh:
            sources |= Q(coordinates_source=Place.CoordinatesSource.GEOCODED)
        places = Place.objects.filter(sources).with_hierarchy().order_by("pk")
        if niveau:
            places = places.filter(kind__in=niveau)
        if limit is not None:
            places = places[:limit]
        places = list(places)

        coder = geocoder.default_geocoder(use_cache=not no_cache, dry_run=dry_run)
        summary, consecutive_errors, stopped = geocoder.Summary(), 0, None
        total = len(places)
        self.stdout.write(f"{total} lieu(x) à traiter.")
        for index, place in enumerate(places, start=1):
            try:
                outcome = coder.geocode(place, refresh=refresh)
            except ServiceRefused as error:
                stopped = f"Arrêt : {error}. Réessayer plus tard."
                break
            summary.add(outcome)
            self.stdout.write(f"[{index}/{total}] {place} : {self.describe(outcome)}")
            if outcome.status == geocoder.Status.ERROR:
                consecutive_errors += 1
                if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                    stopped = (
                        f"Arrêt après {consecutive_errors} erreurs d'affilée : "
                        "service ou réseau indisponible ?"
                    )
                    break
            else:
                consecutive_errors = 0

        self.stdout.write(f"Résumé : {summary}.")
        if dry_run:
            self.stdout.write(
                self.style.WARNING("Simulation (--dry-run) : aucune coordonnée enregistrée.")
            )
        if stopped:
            raise CommandError(stopped)
        self.stdout.write(self.style.SUCCESS("Géocodage terminé."))

    def describe(self, outcome):
        match outcome.status:
            case geocoder.Status.FOUND:
                origin = outcome.provider + (", cache" if outcome.from_cache else "")
                return self.style.SUCCESS(
                    f"trouvé ({outcome.latitude}, {outcome.longitude}) [{origin}]"
                )
            case geocoder.Status.NOT_FOUND:
                return "introuvable" + (" [cache]" if outcome.from_cache else "")
            case geocoder.Status.SKIPPED:
                return f"ignoré ({outcome.reason})"
            case _:
                return self.style.ERROR(f"erreur ({outcome.reason})")
