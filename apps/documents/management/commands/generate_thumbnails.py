"""Commande ``python manage.py generate_thumbnails`` : (re)crée les vignettes des documents.

Par défaut, seulement celles qui manquent ; ``--refresh`` les refait toutes. Les échecs
sont désignés par l'identifiant du document, jamais par son titre.
"""

from django.core.management.base import BaseCommand

from apps.documents import thumbnails
from apps.documents.models import Document


class Command(BaseCommand):
    help = "Crée les vignettes manquantes des documents (--refresh : les refait toutes)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--refresh", action="store_true", help="Refaire aussi les vignettes existantes."
        )

    def handle(self, *args, refresh, **options):
        created, kept, failed = 0, 0, []
        for document in Document.objects.order_by("pk").iterator():
            if not refresh and thumbnails.exists(document):
                kept += 1
            elif thumbnails.generate(document):
                created += 1
            else:
                failed.append(document.pk)
        self.stdout.write(
            f"Vignettes : {created} créée(s), {kept} déjà là, {len(failed)} en échec."
        )
        if failed:
            self.stdout.write("Documents en échec : " + ", ".join(map(str, failed)))
