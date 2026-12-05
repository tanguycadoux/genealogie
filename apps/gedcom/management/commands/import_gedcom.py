"""Commande ``python manage.py import_gedcom <fichier>`` : importe un fichier GEDCOM.

L'import se fait en une transaction (tout ou rien) et affiche un rapport : éléments
créés, éléments ignorés, avertissements par catégorie avec quelques exemples localisés
(numéro de ligne, xref), sans contenu du fichier.

- Base non vide (au moins une personne) : refus, sauf ``--force``, qui **ajoute** le
  fichier aux données existantes sans rien supprimer ni fusionner.
- ``--dry-run`` : fait tout l'import puis l'annule, pour lire le rapport.
"""

from django.core.management.base import BaseCommand, CommandError

from apps.gedcom.importer import ImportRefused, import_gedcom
from apps.gedcom.reader import GedcomReadError, read_file


class Command(BaseCommand):
    help = (
        "Importe un fichier GEDCOM 5.5.1 (UTF-8) : personnes, unions, filiations, "
        "événements, lieux, sources et citations. Refuse une base qui contient déjà des "
        "personnes, sauf --force."
    )

    def add_arguments(self, parser):
        parser.add_argument("fichier", help="Chemin du fichier .ged à importer.")
        parser.add_argument(
            "--force",
            action="store_true",
            help=(
                "Importer même si la base contient déjà des personnes : le fichier s'ajoute "
                "aux données existantes, sans suppression ni fusion."
            ),
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Faire l'import puis tout annuler, pour lire le rapport sans rien enregistrer.",
        )
        parser.add_argument(
            "--exemples",
            type=int,
            default=3,
            help="Nombre d'exemples affichés par catégorie d'avertissement (3 par défaut).",
        )

    def handle(self, *args, fichier, force, dry_run, exemples, **options):
        try:
            gedcom = read_file(fichier)
        except OSError as error:
            raise CommandError(f"Lecture impossible : {error.strerror or error}.") from None
        except GedcomReadError as error:
            raise CommandError(str(error)) from None
        try:
            report = import_gedcom(gedcom, allow_existing=force, dry_run=dry_run)
        except ImportRefused as error:
            raise CommandError(str(error)) from None
        self.stdout.write(report.format(examples=exemples))
        if dry_run:
            self.stdout.write(
                self.style.WARNING("Simulation (--dry-run) : rien n'a été enregistré.")
            )
        else:
            self.stdout.write(self.style.SUCCESS("Import terminé."))
