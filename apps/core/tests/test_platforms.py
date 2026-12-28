"""Fonctionnement identique sous Linux et Windows : types MIME et installation de Tailwind."""

import importlib.util
import mimetypes
from pathlib import Path

import pytest
from django.conf import settings


@pytest.fixture(scope="module")
def tailwind():
    """Le script scripts/tailwind.py, qui n'est pas dans un paquet importable."""
    path = Path(settings.BASE_DIR) / "scripts" / "tailwind.py"
    spec = importlib.util.spec_from_file_location("tailwind_script", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_static_files_have_the_type_browsers_require():
    """Django sert les fichiers statiques avec ces types, fixés dans les réglages."""
    assert mimetypes.guess_type("main.js")[0] == "text/javascript"
    assert mimetypes.guess_type("app.css")[0] == "text/css"


@pytest.mark.parametrize(
    ("system", "machine", "asset"),
    [
        ("Linux", "x86_64", "tailwindcss-linux-x64"),
        ("Linux", "aarch64", "tailwindcss-linux-arm64"),
        ("Windows", "AMD64", "tailwindcss-windows-x64.exe"),
        ("Windows", "ARM64", "tailwindcss-windows-x64.exe"),
        ("FreeBSD", "amd64", None),
    ],
)
def test_tailwind_asset_for_each_platform(tailwind, system, machine, asset):
    assert tailwind.asset_name(system, machine) == asset


def test_tailwind_checksum_is_read_for_the_exact_file(tailwind):
    sums = "aaa  ./tailwindcss-linux-x64-musl\nbbb  ./tailwindcss-linux-x64\n"

    assert tailwind.expected_sha256(sums, "tailwindcss-linux-x64") == "bbb"
    assert tailwind.expected_sha256(sums, "tailwindcss-windows-x64.exe") is None
