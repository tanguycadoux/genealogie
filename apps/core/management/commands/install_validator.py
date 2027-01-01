"""Commande `python manage.py install_validator` : installe le validateur HTML local.

Télécharge le Nu Html Checker (vnu) et le Java qui le fait tourner, aux versions épinglées
dans `apps.core.html_validation`, vérifie leurs SHA-256, les décompresse dans
`.vnu/<version>/` (non versionné) et vérifie que le validateur se lance. Idempotente :
ne retélécharge rien si les bonnes versions sont déjà installées.
"""

import hashlib
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.core.html_validation import (
    VNU_ARCHIVE,
    VNU_VERSION,
    install_dir,
    java_archive,
    vnu_command,
)

MARKER = ".installed"  # écrit en dernier : contient les SHA-256 des archives installées
CHUNK_SIZE = 1024 * 1024


class Command(BaseCommand):
    help = (
        f"Installe localement le validateur HTML du W3C (vnu {VNU_VERSION}) dans .vnu/ "
        "pour le test de validation des pages."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--pin",
            action="store_true",
            help="Affiche seulement l'identifiant de la version épinglée (clé de cache de la CI).",
        )

    def handle(self, *args, **options):
        java = java_archive()
        if options["pin"]:
            self.stdout.write(f"{VNU_VERSION}-{java.sha256[:16] if java else 'non-pris-en-charge'}")
            return
        if java is None:
            raise CommandError(
                "Plateforme non prise en charge : seuls les Java pour Linux et Windows x86_64 "
                "sont épinglés. Installer vnu autrement (ex. vnu.jar avec Java) et indiquer "
                "l'exécutable dans la variable d'environnement VNU_PATH."
            )
        archives = [java, VNU_ARCHIVE]
        pin = "\n".join(archive.sha256 for archive in archives)

        target = install_dir()
        marker = target / MARKER
        if marker.is_file() and marker.read_text().strip() == pin:
            self.stdout.write(f"Validateur vnu {VNU_VERSION} déjà installé : {target}")
            return

        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent, prefix=".tmp-") as tmp:
            extracted = Path(tmp, "extrait")
            extracted.mkdir()
            for archive in archives:
                path = Path(tmp, archive.url.rpartition("/")[2])
                self._download(archive, path)
                self._extract(path, extracted)
            self._check_version(vnu_command(extracted))
            (extracted / MARKER).write_text(pin + "\n")
            if target.exists():
                shutil.rmtree(target)
            extracted.rename(target)

        self.stdout.write(self.style.SUCCESS(f"Validateur vnu {VNU_VERSION} installé : {target}"))

    def _download(self, archive, destination):
        self.stdout.write(f"Téléchargement de {archive.url}…")
        digest = hashlib.sha256()
        try:
            with (
                urllib.request.urlopen(archive.url, timeout=60) as response,
                destination.open("wb") as f,
            ):
                while chunk := response.read(CHUNK_SIZE):
                    digest.update(chunk)
                    f.write(chunk)
        except OSError as exc:
            raise CommandError(f"Échec du téléchargement de {archive.url} : {exc}") from exc
        if digest.hexdigest() != archive.sha256:
            raise CommandError(
                "Somme de contrôle inattendue pour l'archive téléchargée :\n"
                f"  attendue : {archive.sha256}\n"
                f"  obtenue  : {digest.hexdigest()}\n"
                "Le contenu de cette adresse ne devrait jamais changer : ne pas l'installer "
                "avant d'avoir compris pourquoi."
            )
        self.stdout.write("Somme de contrôle SHA-256 vérifiée.")

    def _extract(self, path, destination):
        """Décompresse, sans jamais écrire hors de `destination` (les deux modules y veillent)."""
        if path.suffix == ".zip":
            with zipfile.ZipFile(path) as archive:
                archive.extractall(destination)
        else:
            with tarfile.open(path) as archive:
                archive.extractall(destination, filter="data")

    def _check_version(self, command):
        try:
            result = subprocess.run(
                [*command, "--version"], capture_output=True, text=True, check=False
            )
        except OSError as exc:
            raise CommandError(f"Le validateur installé ne se lance pas : {exc}") from exc
        version = result.stdout.strip()
        if result.returncode != 0 or version.split(" ")[0] != VNU_VERSION:
            raise CommandError(
                f"Le validateur installé ne répond pas comme attendu (code {result.returncode}, "
                f"version « {version} », attendue « {VNU_VERSION} »).\n{result.stderr}"
            )
        self.stdout.write(f"Version vérifiée : {version}")
