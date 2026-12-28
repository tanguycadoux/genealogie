"""Validation du HTML produit par les gabarits avec le Nu Html Checker (vnu) du W3C.

Le validateur tourne **uniquement en local** : le service en ligne recevrait le
contenu des pages, donc des données familiales. On utilise sa version autonome
(image d'exécution Java embarquée, aucun Java à installer), téléchargée par
`python manage.py install_validator` dans `.vnu/` à la racine du projet.

La variable d'environnement `VNU_PATH` permet d'utiliser un autre exécutable
`vnu` (installation existante, autre plateforme…).
"""

import json
import os
import platform
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings

# Version épinglée. Le projet vnu ne publie plus de binaires sous un tag
# numéroté : seule la release « latest » en porte, et ses fichiers sont
# remplacés à chaque nouvelle version. On télécharge donc depuis « latest »
# mais on vérifie une SHA-256 écrite ici : si l'amont change, l'installation
# échoue au lieu d'installer une version non vérifiée. Pour monter de version :
# changer VNU_VERSION, VNU_BUILD et la SHA-256 de VNU_ARCHIVES (à recouper avec
# le fichier `.sha1` publié à côté de l'archive), puis relancer les tests.
VNU_VERSION = "26.12.22"
VNU_BUILD = "f695b15"  # commit affiché par `vnu --version`

# Plateformes prises en charge : (système, architecture) -> (archive, SHA-256).
VNU_ARCHIVES = {
    ("Linux", "x86_64"): (
        "vnu.linux.zip",
        "3b43462f997404c67e1d8f2f0c7e86029fbe7bed9c065f35617237165b25f6e8",
    ),
    ("Windows", "x86_64"): (
        "vnu.windows.zip",
        "746813bd47db2ddfc265cc2747900af691c1a92994dc6b2ee016ea12d7833783",
    ),
}
VNU_DOWNLOAD_URL = "https://github.com/validator/validator/releases/download/latest/{archive}"

# Chemin de l'exécutable à l'intérieur de l'archive décompressée.
VNU_EXECUTABLE = Path(
    "vnu-runtime-image", "bin", "vnu.bat" if platform.system() == "Windows" else "vnu"
)

# Messages du validateur volontairement ignorés : (type, sous-type).
# - ("info", None) : simples informations (ex. « barre oblique finale sur un
#   élément vide »), qui ne signalent aucun problème.
# Les avertissements (`info` / `warning`) restent des échecs : l'accueil a été
# validé sans aucun avertissement à la clôture de M1 et ils pointent presque
# toujours un vrai défaut (titre manquant, attribut obsolète, rôle ARIA
# redondant…). Si un avertissement s'avère non pertinent, l'ajouter ici avec
# sa justification plutôt que d'abandonner les avertissements en bloc.
IGNORED_MESSAGE_KINDS = {("info", None)}


class ValidatorNotFound(Exception):
    """Le validateur n'est pas installé (ou `VNU_PATH` est invalide)."""


@dataclass(frozen=True)
class ValidationMessage:
    """Un message du validateur, réduit à ce qui sert à corriger le gabarit."""

    kind: str  # « error » ou « warning »
    line: int | None
    column: int | None
    message: str
    extract: str

    def __str__(self):
        position = f"ligne {self.line}, colonne {self.column}" if self.line else "document"
        text = f"[{self.kind}] {position} : {self.message}"
        if self.extract:
            text += f"\n    {self.extract.strip()!r}"
        return text


def install_dir():
    """Dossier d'installation (non versionné) de la version épinglée."""
    return Path(settings.BASE_DIR) / ".vnu" / VNU_VERSION


def platform_archive():
    """Archive et SHA-256 pour la plateforme courante, ou None si non prise en charge."""
    machine = platform.machine().lower()
    machine = {"amd64": "x86_64"}.get(machine, machine)
    return VNU_ARCHIVES.get((platform.system(), machine))


def find_vnu():
    """Chemin de l'exécutable `vnu` : `VNU_PATH` s'il est défini, sinon `.vnu/`.

    Lève ValidatorNotFound, avec la raison, s'il n'est pas utilisable.
    """
    override = os.environ.get("VNU_PATH")
    if override:
        path = Path(override)
        if not (path.is_file() and os.access(path, os.X_OK)):
            raise ValidatorNotFound(f"VNU_PATH={override} n'est pas un exécutable.")
        return path
    path = install_dir() / VNU_EXECUTABLE
    if not path.is_file():
        raise ValidatorNotFound(
            f"validateur HTML absent ({path}) : lancer `python manage.py install_validator`."
        )
    return path


def validate_html(html, vnu=None):
    """Valide une page HTML complète et renvoie la liste des messages retenus.

    Une liste vide signifie : ni erreur ni avertissement. Le HTML est écrit
    dans un fichier temporaire local ; rien ne quitte la machine.
    """
    vnu = vnu or find_vnu()
    with tempfile.TemporaryDirectory(prefix="vnu-") as tmp:
        page = Path(tmp, "page.html")
        page.write_text(html, encoding="utf-8")
        result = subprocess.run(
            [str(vnu), "--format", "json", "--stdout", str(page)],
            capture_output=True,
            encoding="utf-8",  # et non l'encodage du système (cp1252 sous Windows)
            check=False,
        )
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Sortie illisible du validateur (code {result.returncode}) :\n"
            f"{result.stdout}\n{result.stderr}"
        ) from exc
    return [
        _to_message(raw)
        for raw in report.get("messages", [])
        if (raw.get("type"), raw.get("subType")) not in IGNORED_MESSAGE_KINDS
    ]


def _to_message(raw):
    kind = raw.get("subType") or raw.get("type", "?")
    return ValidationMessage(
        kind=kind,
        line=raw.get("lastLine"),
        column=raw.get("firstColumn") or raw.get("lastColumn"),
        message=raw.get("message", ""),
        extract=raw.get("extract", ""),
    )
