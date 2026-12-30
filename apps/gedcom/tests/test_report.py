"""Tests du rapport d'import (Python pur)."""

from apps.gedcom import report as r


def test_format_without_warnings():
    report = r.ImportReport()
    report.add_created(r.PERSONS, 2)
    assert report.format() == (
        "Éléments créés :\n"
        "  personnes : 2\n"
        "  unions : 0\n"
        "  filiations : 0\n"
        "  lieux : 0\n"
        "  événements : 0\n"
        "  sources : 0\n"
        "  citations : 0\n"
        "Aucun avertissement."
    )


def test_format_groups_warnings_and_limits_examples():
    report = r.ImportReport()
    report.ignore(r.IGNORED_MEDIA_RECORDS, 45)
    for line in (10, 20, 30, 40):
        report.warn(r.UNSUPPORTED_TAGS, "ASSO", line=line, xref="@I1@")
    report.warn(r.HEADER, "pas d'en-tête HEAD")
    assert report.warning_count == 5
    text = report.format(examples=2)
    assert text.endswith(
        "Ignorés :\n"
        "  enregistrements média (OBJE), à ajouter comme documents : 45\n"
        "Avertissements (5) :\n"
        "  Balises non prises en charge, ignorées : 4\n"
        "    - ligne 10, @I1@ : ASSO\n"
        "    - ligne 20, @I1@ : ASSO\n"
        "    … et 2 autre(s)\n"
        "  En-tête : 1\n"
        "    - pas d'en-tête HEAD"
    )
