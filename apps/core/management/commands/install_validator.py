"""Commande `python manage.py install_validator` : installe le validateur HTML local.

Télécharge la version autonome du Nu Html Checker (vnu) épinglée dans
`apps.core.html_validation`, vérifie sa SHA-256, la décompresse dans
`.vnu/<version>/` (non versionné) et vérifie qu'elle se lance. Idempotente :
ne retélécharge rien si la bonne version est déjà installée.
"""

import hashlib
import os
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.core.html_validation import (
    VNU_BUILD,
    VNU_DOWNLOAD_URL,
    VNU_EXECUTABLE,
    VNU_VERSION,
    install_dir,
    platform_archive,
)

MARKER = ".installed"  # écrit en dernier : contient la SHA-256 de l'archive installée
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
        archive = platform_archive()
        if options["pin"]:
            sha256 = archive[1] if archive else "non-pris-en-charge"
            self.stdout.write(f"{VNU_VERSION}-{sha256[:16]}")
            return
        if archive is None:
            raise CommandError(
                "Plateforme non prise en charge : seules les versions Linux et Windows x86_64 du "
                "validateur sont épinglées. Installer vnu autrement (ex. vnu.jar avec Java) et "
                "indiquer l'exécutable dans la variable d'environnement VNU_PATH."
            )
        archive_name, sha256 = archive

        target = install_dir()
        executable = target / VNU_EXECUTABLE
        marker = target / MARKER
        if executable.is_file() and marker.is_file() and marker.read_text().strip() == sha256:
            self.stdout.write(f"Validateur vnu {VNU_VERSION} déjà installé : {executable}")
            return

        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent, prefix=".tmp-") as tmp:
            zip_path = Path(tmp, archive_name)
            self._download(VNU_DOWNLOAD_URL.format(archive=archive_name), zip_path, sha256)
            extracted = Path(tmp, "extrait")
            self._extract(zip_path, extracted)
            self._check_version(extracted / VNU_EXECUTABLE)
            (extracted / MARKER).write_text(sha256 + "\n")
            if target.exists():
                shutil.rmtree(target)
            extracted.rename(target)

        self.stdout.write(
            self.style.SUCCESS(f"Validateur vnu {VNU_VERSION} installé : {executable}")
        )

    def _download(self, url, destination, expected_sha256):
        self.stdout.write(f"Téléchargement de {url} (environ 65 Mo)…")
        digest = hashlib.sha256()
        try:
            with urllib.request.urlopen(url, timeout=60) as response, destination.open("wb") as f:
                while chunk := response.read(CHUNK_SIZE):
                    digest.update(chunk)
                    f.write(chunk)
        except OSError as exc:
            raise CommandError(f"Échec du téléchargement de {url} : {exc}") from exc
        if digest.hexdigest() != expected_sha256:
            raise CommandError(
                "Somme de contrôle inattendue pour l'archive téléchargée :\n"
                f"  attendue : {expected_sha256}\n"
                f"  obtenue  : {digest.hexdigest()}\n"
                "Le projet vnu a probablement publié une nouvelle version sous « latest » : "
                "mettre à jour la version épinglée dans apps/core/html_validation.py "
                "après vérification de la nouvelle archive."
            )
        self.stdout.write("Somme de contrôle SHA-256 vérifiée.")

    def _extract(self, zip_path, destination):
        """Décompresse en refusant les chemins qui sortiraient du dossier.

        zipfile ne restaure pas les permissions : on remet les bits d'exécution
        enregistrés dans l'archive (exécutables de l'image Java).
        """
        destination.mkdir()
        root = destination.resolve()
        with zipfile.ZipFile(zip_path) as archive:
            for member in archive.infolist():
                path = (destination / member.filename).resolve()
                if not path.is_relative_to(root):
                    raise CommandError(f"Chemin suspect dans l'archive : {member.filename}")
                archive.extract(member, destination)
                mode = (member.external_attr >> 16) & 0o777
                # Inutile sous Windows, où chmod peut rendre le fichier non supprimable.
                if mode and not member.is_dir() and os.name != "nt":
                    path.chmod(mode)

    def _check_version(self, executable):
        if not executable.is_file():
            raise CommandError(f"Exécutable introuvable dans l'archive : {VNU_EXECUTABLE}")
        result = subprocess.run(
            [str(executable), "--version"], capture_output=True, text=True, check=False
        )
        version = (result.stdout or result.stderr).strip()
        expected = f"{VNU_VERSION} ({VNU_BUILD})"
        if result.returncode != 0 or version != expected:
            raise CommandError(
                f"Le validateur installé ne répond pas comme attendu "
                f"(code {result.returncode}, version « {version} », attendue « {expected} »)."
            )
        self.stdout.write(f"Version vérifiée : {version}")
