#!/usr/bin/env python3
"""Installe et lance le CLI autonome de Tailwind CSS (sans Node), sous Linux, macOS et Windows.

Usage : python scripts/tailwind.py install   # télécharge le CLI dans bin/ (une seule fois)
        python scripts/tailwind.py build     # compilation unique, minifiée
        python scripts/tailwind.py watch     # recompile à chaque modification des gabarits

La feuille compilée est static/css/app.css, à partir de static/src/app.css.
Le script n'utilise que la bibliothèque standard de Python.

Variables facultatives pour `install` : TAILWIND_VERSION, et TAILWIND_ASSET (nom du fichier
de la release, par défaut selon le système).
"""

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

DEFAULT_VERSION = "v4.3.5"
RELEASE_URL = "https://github.com/tailwindlabs/tailwindcss/releases/download/{version}/{name}"

# (système, architecture) -> fichier de la release.
ASSETS = {
    ("Linux", "x86_64"): "tailwindcss-linux-x64",
    ("Linux", "arm64"): "tailwindcss-linux-arm64",
    ("Darwin", "x86_64"): "tailwindcss-macos-x64",
    ("Darwin", "arm64"): "tailwindcss-macos-arm64",
    ("Windows", "x86_64"): "tailwindcss-windows-x64.exe",
    # Pas de version ARM pour Windows, qui sait exécuter la version x64.
    ("Windows", "arm64"): "tailwindcss-windows-x64.exe",
}
MACHINES = {"amd64": "x86_64", "aarch64": "arm64"}

ROOT = Path(__file__).resolve().parent.parent
INPUT = ROOT / "static" / "src" / "app.css"
OUTPUT = ROOT / "static" / "css" / "app.css"


def asset_name(system, machine):
    """Fichier de la release pour un système, ou None s'il n'est pas pris en charge."""
    machine = machine.lower()
    return ASSETS.get((system, MACHINES.get(machine, machine)))


def executable_path(system):
    """Emplacement du CLI (non versionné) : Windows exige l'extension .exe."""
    return ROOT / "bin" / ("tailwindcss.exe" if system == "Windows" else "tailwindcss")


def expected_sha256(sums, name):
    """Somme de contrôle d'un fichier dans le contenu de sha256sums.txt, ou None."""
    for line in sums.splitlines():
        digest, _, filename = line.partition(" ")
        if filename.strip().lstrip("*").removeprefix("./") == name:
            return digest
    return None


def install():
    system, machine = platform.system(), platform.machine()
    version = os.environ.get("TAILWIND_VERSION") or DEFAULT_VERSION
    name = os.environ.get("TAILWIND_ASSET") or asset_name(system, machine)
    if name is None:
        sys.exit(f"Système non reconnu : {system}-{machine}. Définir TAILWIND_ASSET.")

    destination = executable_path(system)
    destination.parent.mkdir(exist_ok=True)
    print(f"Téléchargement de {name} ({version}, environ 110 Mo)…", flush=True)
    # Dans bin/, pour que le déplacement final reste sur le même disque.
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".tmp-") as tmp:
        downloaded = Path(tmp, name)
        digest = hashlib.sha256()
        try:
            url = RELEASE_URL.format(version=version, name="sha256sums.txt")
            with urllib.request.urlopen(url, timeout=60) as response:
                expected = expected_sha256(response.read().decode(), name)
            if expected is None:
                sys.exit(f"Aucune somme trouvée pour {name} dans sha256sums.txt.")
            url = RELEASE_URL.format(version=version, name=name)
            with (
                urllib.request.urlopen(url, timeout=60) as response,
                downloaded.open("wb") as file,
            ):
                while chunk := response.read(1024 * 1024):
                    digest.update(chunk)
                    file.write(chunk)
        except OSError as error:
            sys.exit(f"Échec du téléchargement de {url} : {error}")
        if digest.hexdigest() != expected:
            sys.exit(
                f"Somme de contrôle invalide (attendue {expected}, obtenue {digest.hexdigest()})."
            )
        downloaded.chmod(0o755)
        shutil.move(downloaded, destination)
    print(f"Somme de contrôle vérifiée. Installé : {destination}")


def compile_styles(mode):
    executable = executable_path(platform.system())
    if not executable.is_file():
        sys.exit("CLI Tailwind introuvable : lancer d'abord `python scripts/tailwind.py install`.")
    option = "--minify" if mode == "build" else "--watch"
    command = [str(executable), "-i", str(INPUT), "-o", str(OUTPUT), option]
    try:
        sys.exit(subprocess.run(command, cwd=ROOT, check=False).returncode)
    except KeyboardInterrupt:  # Ctrl+C : façon normale d'arrêter `watch`
        sys.exit(130)


def main():
    parser = argparse.ArgumentParser(description="CLI Tailwind CSS du projet.")
    parser.add_argument("action", choices=["install", "build", "watch"])
    action = parser.parse_args().action
    if action == "install":
        install()
    else:
        compile_styles(action)


if __name__ == "__main__":
    main()
