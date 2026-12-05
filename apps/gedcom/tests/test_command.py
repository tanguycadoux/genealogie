"""Tests de bout en bout de la commande ``import_gedcom`` sur le fichier fictif
``data/exemple.ged`` (UTF-8 avec BOM, FORM de lieux à sept parties, comme un export
Ancestris pour Geneanet)."""

from io import StringIO
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command

from apps.genealogy.models import Citation, Event, Filiation, Person, Place, Source, Union

pytestmark = pytest.mark.django_db

EXAMPLE = Path(__file__).parent / "data" / "exemple.ged"


def import_example(*options):
    out = StringIO()
    call_command("import_gedcom", str(EXAMPLE), *options, stdout=out)
    return out.getvalue()


def test_example_file_starts_with_a_bom():
    assert EXAMPLE.read_bytes().startswith(b"\xef\xbb\xbf")


def test_import_example():
    output = import_example()

    assert Person.objects.count() == 5
    assert Union.objects.count() == 2
    assert Filiation.objects.count() == 2
    assert Place.objects.count() == 5
    assert Event.objects.count() == 10
    assert Source.objects.count() == 3
    assert Citation.objects.count() == 5

    aime = Person.objects.get(gedcom_id="@I1@")
    assert (aime.given_names, aime.surname, aime.sex) == ("Aimé Bernard", "Étoilemont", "M")
    assert aime.notes == "Première ligne de la note\nseconde ligne"
    birth = aime.birth
    assert str(birth.date) == "12 mars 1850"
    assert birth.notes == "Heure : 08:30"
    assert str(birth.place) == "Brumeval, Région Imaginaire, Utopie"
    assert birth.citations.get().source.title == "Registre des naissances de Brumeval (fictif)"
    assert str(aime.death.date) == "vers 1910"

    celeste = Person.objects.get(gedcom_id="@I2@")
    assert celeste.birth is not None
    assert celeste.birth.date is None
    assert celeste.notes == "Note directe en deux morceaux\nseconde ligne"

    adopted = Filiation.objects.get(child__gedcom_id="@I4@")
    assert adopted.kind == Filiation.Kind.ADOPTED
    assert adopted.union.gedcom_id == "@F1@"

    brumeval = Place.objects.get(name="Brumeval")
    assert brumeval.coordinates_source == Place.CoordinatesSource.IMPORTED
    assert str(brumeval.latitude) == "45.123450"
    hautcourt = Place.objects.get(name="Hautcourt")
    assert str(hautcourt.longitude) == "-0.500000"
    assert not Place.objects.filter(name__startswith="99").exists()

    marriage = Union.objects.get(gedcom_id="@F1@").events.get()
    assert marriage.citations.get().page == "acte 12"

    assert "  personnes : 5\n" in output
    assert "  enregistrements média (OBJE), repris par #20 : 2\n" in output
    assert "  renvois vers un média (OBJE), repris par #20 : 3\n" in output
    assert "  codes de lieux (INSEE, code postal…) : 8\n" in output
    assert "Avertissements (8) :" in output
    assert "  Dates non interprétées (conservées telles quelles) : 2\n" in output
    assert "    - ligne 107, @F2@ : CHIL\n" in output
    assert "Import terminé." in output


def test_report_contains_no_file_content():
    output = import_example("--exemples", "100")
    for word in ("Étoilemont", "Brumeval", "1850", "Utopie", "julian", "scan", "Tisserande"):
        assert word.lower() not in output.lower()


def test_dry_run():
    output = import_example("--dry-run")
    assert "  personnes : 5\n" in output
    assert "rien n'a été enregistré" in output
    assert not Person.objects.exists()
    assert not Place.objects.exists()


def test_refuses_a_non_empty_database():
    Person.objects.create(given_names="Déjà", surname="Là")
    with pytest.raises(CommandError, match="--force"):
        import_example()
    assert Person.objects.count() == 1


def test_force():
    Person.objects.create(given_names="Déjà", surname="Là")
    import_example("--force")
    assert Person.objects.count() == 6


def test_missing_file(tmp_path):
    with pytest.raises(CommandError, match="Lecture impossible"):
        call_command("import_gedcom", str(tmp_path / "absent.ged"))


def test_non_utf8_file(tmp_path):
    path = tmp_path / "latin1.ged"
    path.write_bytes("0 HEAD\n1 NOTE été\n".encode("latin-1"))
    with pytest.raises(CommandError, match="UTF-8"):
        call_command("import_gedcom", str(path))
