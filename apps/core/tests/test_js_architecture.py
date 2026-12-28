"""Règles d'architecture des modules JavaScript des affichages (docs/architecture.md).

Sous ``static/js/`` : un dossier par affichage (``reseau/``, puis ``arbre/``…) et le code
commun dans ``shared/``. Les affichages ne s'importent pas entre eux, et ``shared/``
n'importe aucun affichage ; tous peuvent importer le code tiers de ``static/vendor/``.
Les imports sont relatifs (modules ES natifs, sans outil de construction) : ni nom de
paquet npm, ni URL (tout est servi localement, sans CDN).

Le test lit les déclarations ``import … from "…"``, ``import "…"``, ``export … from "…"``
et ``import("…")`` de chaque fichier ``.js``.
"""

import hashlib
import re
from pathlib import Path

import pytest
from django.conf import settings

STATIC = Path(settings.BASE_DIR) / "static"
JS = STATIC / "js"
VENDOR = STATIC / "vendor"
SHARED = "shared"

# Spécificateur d'un import statique (import/export … from "x", import "x") ou dynamique.
IMPORT = re.compile(
    r"""(?:^|[;\s])(?:import|export)\s*(?:[\w$*{},\s]+?\s*from\s*)?["']([^"']+)["']"""
    r"""|\bimport\s*\(\s*["']([^"']+)["']\s*\)""",
    re.MULTILINE,
)
# Commentaires, retirés avant l'analyse (ils peuvent citer du code), sans toucher aux
# chaînes : « // » d'une URL n'ouvre pas un commentaire.
STRINGS_OR_COMMENTS = re.compile(
    r"""("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)|/\*.*?\*/|//[^\n]*""",
    re.DOTALL,
)


def imports(source: str) -> list[str]:
    source = STRINGS_OR_COMMENTS.sub(lambda match: match.group(1) or "", source)
    return [static or dynamic for static, dynamic in IMPORT.findall(source)]


def area(path: Path) -> str:
    """« vendor », « shared » ou le nom de l'affichage d'un fichier de static/."""
    if path.is_relative_to(VENDOR):
        return "vendor"
    if path.is_relative_to(JS):
        return path.relative_to(JS).parts[0]
    return "ailleurs"


def violations(path: Path) -> list[str]:
    """Imports interdits d'un fichier de static/js/."""
    own = area(path)
    problems = []
    for specifier in imports(path.read_text(encoding="utf-8")):
        if not specifier.startswith(("./", "../")):
            problems.append(f"{specifier} : import non relatif (paquet npm, URL ou chemin absolu)")
            continue
        target = (path.parent / specifier).resolve()
        if not target.is_file():
            problems.append(f"{specifier} : fichier introuvable")
            continue
        other = area(target)
        if other in ("vendor", own) or (other == SHARED and own != SHARED):
            continue
        if own == SHARED:
            problems.append(f"{specifier} : shared/ n'importe aucun affichage ({other})")
        else:
            problems.append(f"{specifier} : l'affichage {own} importe {other}")
    return problems


JS_FILES = sorted(JS.rglob("*.js"))


def test_there_are_js_modules_to_check():
    assert JS_FILES
    assert (JS / SHARED).is_dir()


@pytest.mark.parametrize("path", JS_FILES, ids=lambda p: str(p.relative_to(JS)))
def test_js_module_imports_follow_the_rules(path):
    assert violations(path) == []


def test_import_parser_finds_every_form():
    source = """
    import a from "./a.js";
    import { b, c as d } from '../shared/b.js';
    import * as e from "./e.js";
    import "../../vendor/d3/d3.min.js";
    export { f } from "./f.js";
    const g = await import("./g.js");
    // import x from "./commentaire.js";
    /* import y from "./bloc.js"; */
    const text = "important // pas un commentaire";
    """

    assert imports(source) == [
        "./a.js",
        "../shared/b.js",
        "./e.js",
        "../../vendor/d3/d3.min.js",
        "./f.js",
        "./g.js",
    ]


def test_forbidden_imports_are_reported(tmp_path, monkeypatch):
    """Garde-fou : un affichage qui en importe un autre, ou shared/ qui importe un
    affichage, est bien signalé."""
    js = tmp_path / "js"
    for folder in ("reseau", "arbre", SHARED):
        (js / folder).mkdir(parents=True)
    (tmp_path / "vendor" / "d3").mkdir(parents=True)
    (tmp_path / "vendor" / "d3" / "d3.min.js").write_text("")
    (js / "arbre" / "main.js").write_text("")
    (js / SHARED / "api.js").write_text('import "../arbre/main.js";')
    (js / "reseau" / "main.js").write_text(
        'import "../arbre/main.js";\n'
        'import "../shared/api.js";\n'
        'import "./absent.js";\n'
        'import "../../vendor/d3/d3.min.js";\n'
        'import * as d3 from "d3";\n'
        'import "https://cdn.example.org/d3.js";\n'
    )
    monkeypatch.setattr(f"{__name__}.JS", js)
    monkeypatch.setattr(f"{__name__}.VENDOR", tmp_path / "vendor")

    assert violations(js / SHARED / "api.js") == [
        "../arbre/main.js : shared/ n'importe aucun affichage (arbre)"
    ]
    assert violations(js / "reseau" / "main.js") == [
        "../arbre/main.js : l'affichage reseau importe arbre",
        "./absent.js : fichier introuvable",
        "d3 : import non relatif (paquet npm, URL ou chemin absolu)",
        "https://cdn.example.org/d3.js : import non relatif (paquet npm, URL ou chemin absolu)",
    ]


@pytest.mark.parametrize("name", ["d3", "leaflet", "leaflet.markercluster"])
def test_vendored_libraries_are_unchanged(name):
    """Les copies locales sont celles qu'ont vérifiées les scripts scripts/update-*.sh
    (empreintes notées dans SHA256SUMS) : elles ne se modifient pas à la main."""
    folder = VENDOR / name
    sums = [line.split() for line in (folder / "SHA256SUMS").read_text().splitlines()]

    assert sums
    for expected, file in sums:
        # « *nom » : marque du mode binaire, ajoutée par sha256sum sous Windows.
        content = (folder / file.removeprefix("*")).read_bytes()
        assert hashlib.sha256(content).hexdigest() == expected
    assert (folder / "LICENSE").is_file()
