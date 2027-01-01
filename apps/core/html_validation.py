"""Validation du HTML produit par les gabarits avec le Nu Html Checker (vnu) du W3C.

Le validateur tourne **uniquement en local** : le service en ligne recevrait le
contenu des pages, donc des données familiales. Il est écrit en Java :
`python manage.py install_validator` le télécharge avec un Java à lui, dans `.vnu/` à la
racine du projet. Rien d'autre à installer.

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


@dataclass(frozen=True)
class Archive:
    """Un fichier à télécharger, et l'empreinte qui dit que c'est bien celui attendu."""

    url: str
    sha256: str


# Versions épinglées, à des adresses dont le contenu ne change jamais. Le projet vnu ne
# publie ses versions autonomes que sous « latest », où chacune remplace la précédente : on
# prend donc son paquet npm, qui garde toutes les versions, et Java à part, chez Adoptium
# (Eclipse Temurin). Pour monter de version : changer le numéro et l'empreinte (`sha256sum`
# du fichier, à recouper avec `npm view vnu-jar@<version> dist.integrity`, ou avec le
# `.sha256.txt` publié à côté de l'archive de Java), puis relancer les tests.
VNU_VERSION = "26.12.22"
VNU_ARCHIVE = Archive(
    f"https://registry.npmjs.org/vnu-jar/-/vnu-jar-{VNU_VERSION}.tgz",
    "1350f94d396a5efef624a887a7292737e37eb9b68fcdb4e09fcd32eec4ee984f",
)
JAVA_VERSION = "25.0.5.1+2"
_JAVA_URL = (
    "https://github.com/adoptium/temurin25-binaries/releases/download/"
    f"jdk-{JAVA_VERSION.replace('+', '%2B')}/"
    f"OpenJDK25U-jre_{{platform}}_hotspot_{JAVA_VERSION.replace('+', '_')}.{{extension}}"
)
# Plateformes prises en charge : (système, architecture).
JAVA_ARCHIVES = {
    ("Linux", "x86_64"): Archive(
        _JAVA_URL.format(platform="x64_linux", extension="tar.gz"),
        "2edef9e4f81ec5ee426d023336d4cfbd7b4644e99884e7a73a6a867b70b17acf",
    ),
    ("Windows", "x86_64"): Archive(
        _JAVA_URL.format(platform="x64_windows", extension="zip"),
        "3260a1b9899f30ac80d737daafc053042c525249f52d066101fbf81d78d73f25",
    ),
}

# Chemins dans le dossier d'installation, où les deux archives sont décompressées.
VNU_JAR = Path("package", "build", "dist", "vnu.jar")
JAVA_EXECUTABLE = Path(
    f"jdk-{JAVA_VERSION}-jre", "bin", "java.exe" if platform.system() == "Windows" else "java"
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


def java_archive():
    """Archive de Java pour la plateforme courante, ou None si non prise en charge."""
    machine = platform.machine().lower()
    machine = {"amd64": "x86_64"}.get(machine, machine)
    return JAVA_ARCHIVES.get((platform.system(), machine))


def vnu_command(directory):
    """La commande qui lance le validateur installé dans `directory`."""
    return [str(directory / JAVA_EXECUTABLE), "-jar", str(directory / VNU_JAR)]


def find_vnu():
    """Commande du validateur : `VNU_PATH` s'il est défini, sinon celui de `.vnu/`.

    Lève ValidatorNotFound, avec la raison, s'il n'est pas utilisable.
    """
    override = os.environ.get("VNU_PATH")
    if override:
        path = Path(override)
        if not (path.is_file() and os.access(path, os.X_OK)):
            raise ValidatorNotFound(f"VNU_PATH={override} n'est pas un exécutable.")
        return [str(path)]
    directory = install_dir()
    if not ((directory / JAVA_EXECUTABLE).is_file() and (directory / VNU_JAR).is_file()):
        raise ValidatorNotFound(
            f"validateur HTML absent ({directory}) : lancer `python manage.py install_validator`."
        )
    return vnu_command(directory)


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
            [*vnu, "--format", "json", "--stdout", str(page)],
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
