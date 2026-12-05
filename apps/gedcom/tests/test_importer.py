"""Tests de l'import (conversion de l'arbre GEDCOM en objets du domaine).

Toutes les données sont fictives.
"""

from datetime import date
from decimal import Decimal

import pytest

from apps.gedcom import report as r
from apps.gedcom.importer import ImportRefused, import_gedcom
from apps.gedcom.reader import parse
from apps.genealogy.models import Citation, Event, Filiation, Person, Place, Source, Union

pytestmark = pytest.mark.django_db

FORM = "Lieudit, Commune, Code_INSEE, Code_Postal, Département, Région, Pays"
BRUMEVAL = ", Brumeval, 99001, 99100, , Région Imaginaire, Utopie"


def run(*lines, form=FORM, **options):
    """Importe un fichier fait d'un en-tête (avec ``FORM`` de lieux si donné) et des
    lignes données."""
    head = ["0 HEAD", "1 GEDC", "2 VERS 5.5.1", "1 CHAR UTF-8"]
    if form is not None:
        head += ["1 PLAC", f"2 FORM {form}"]
    return import_gedcom(parse("\n".join([*head, *lines, "0 TRLR"])), **options)


def categories(report):
    return {category: len(entries) for category, entries in report.warnings.items()}


# Personnes


def test_person_name_sex_and_gedcom_id():
    run("0 @I1@ INDI", "1 NAME Aimé Bernard /Étoilemont/", "1 SEX M")
    person = Person.objects.get()
    assert (person.given_names, person.surname, person.sex) == ("Aimé Bernard", "Étoilemont", "M")
    assert person.gedcom_id == "@I1@"


def test_givn_surn_take_precedence():
    run(
        "0 @I1@ INDI",
        "1 NAME Zénobe /Lunaris/",
        "2 GIVN Zénobe Marius",
        "2 SPFX de",
        "2 SURN Lunaris",
        "2 NICK Zézé",
    )
    person = Person.objects.get()
    assert (person.given_names, person.surname) == ("Zénobe Marius", "de Lunaris")
    assert person.notes == "Surnom : Zézé"


def test_name_without_slashes_is_warned():
    report = run("0 @I1@ INDI", "1 NAME Orphée Sansnom", "1 SEX X")
    person = Person.objects.get()
    assert (person.given_names, person.surname, person.sex) == ("Orphée Sansnom", "", "X")
    assert categories(report) == {r.NAMES_WITHOUT_SURNAME: 1}
    assert str(report.warnings[r.NAMES_WITHOUT_SURNAME][0]) == "ligne 8, @I1@ : NAME"


def test_other_names_go_to_notes_and_unknown_sex_is_warned():
    report = run("0 @I1@ INDI", "1 NAME Céleste /Lunaris/", "1 NAME Céleste /Vega/", "1 SEX Z")
    person = Person.objects.get()
    assert person.notes == "Autre nom : Céleste Vega"
    assert person.sex == Person.Sex.UNKNOWN
    assert categories(report) == {r.UNKNOWN_VALUES: 1}


def test_notes_by_pointer_and_inline():
    run(
        "0 @I1@ INDI",
        "1 NAME A /B/",
        "1 NOTE @N1@",
        "1 NOTE Note directe",
        "2 CONC  en deux morceaux",
        "2 CONT seconde ligne",
        "0 @N1@ NOTE Première",
        "1 CONT ligne",
    )
    assert Person.objects.get().notes == (
        "Première\nligne\n\nNote directe en deux morceaux\nseconde ligne"
    )


def test_missing_note_is_warned():
    report = run("0 @I1@ INDI", "1 NOTE @N9@")
    assert Person.objects.get().notes == ""
    assert categories(report) == {r.MISSING_REFERENCES: 1}


# Événements et dates


def test_birth_with_date_place_and_time():
    run(
        "0 @I1@ INDI",
        "1 BIRT",
        "2 DATE 12 MAR 1850",
        "3 TIME 08:30",
        f"2 PLAC {BRUMEVAL}",
    )
    birth = Event.objects.get()
    assert birth.kind == Event.Kind.BIRTH
    assert birth.person.gedcom_id == "@I1@"
    assert str(birth.date) == "12 mars 1850"
    assert birth.notes == "Heure : 08:30"
    assert birth.place.name == "Brumeval"


def test_bulk_created_events_have_derived_date_columns():
    run("0 @I1@ INDI", "1 BIRT", "2 DATE ABT 1850", "1 DEAT", "2 DATE BET 1900 AND 1905")
    birth, death = Event.objects.order_by("pk")
    assert (birth.date_min, birth.date_max) == (date(1845, 1, 1), date(1855, 12, 31))
    assert birth.date_sort is not None
    assert (death.date_min, death.date_max) == (date(1900, 1, 1), date(1905, 12, 31))
    assert death.date_sort > birth.date_sort
    # Les colonnes sont bien en base, pas seulement sur les objets en mémoire.
    assert Event.objects.filter(date_min__isnull=True).count() == 0


@pytest.mark.parametrize(
    ("raw", "shown"),
    [
        ("12 MAR 1850", "12 mars 1850"),
        ("1 MAR 1850", "1er mars 1850"),
        ("1850", "1850"),
        ("MAR 1850", "mars 1850"),
        ("AFT 1850", "après 1850"),
    ],
)
def test_readable_dates(raw, shown):
    report = run("0 @I1@ INDI", "1 BIRT", f"2 DATE {raw}")
    assert str(Event.objects.get().date) == shown
    assert report.warnings == {}


def test_unreadable_date_is_kept_and_warned():
    report = run(
        "0 @I1@ INDI",
        "1 BIRT",
        "2 DATE @#DJULIAN@ 1 JAN 1700",
        "1 DEAT",
        "2 DATE vers la fin du siècle",
    )
    birth, death = Event.objects.order_by("pk")
    assert not birth.date.is_interpreted
    assert birth.date.text == "@#DJULIAN@ 1 JAN 1700"
    assert death.date.text == "vers la fin du siècle"
    assert birth.date_sort is None
    assert categories(report) == {r.UNINTERPRETED_DATES: 2}
    # Le rapport localise sans citer la date.
    assert [str(e) for e in report.warnings[r.UNINTERPRETED_DATES]] == [
        "ligne 9, @I1@ : DATE sous BIRT",
        "ligne 11, @I1@ : DATE sous DEAT",
    ]


def test_birth_y_creates_an_undated_event():
    report = run("0 @I1@ INDI", "1 BIRT Y", "1 DEAT")
    birth, death = Event.objects.order_by("pk")
    assert (birth.kind, birth.date, birth.description) == (Event.Kind.BIRTH, None, "")
    assert death.kind == Event.Kind.DEATH
    assert report.created[r.EVENTS] == 2


def test_other_person_events():
    run(
        "0 @I1@ INDI",
        "1 CHR",
        "1 BURI",
        "2 CAUS épidémie fictive",
        "1 OCCU Tisserande",
        "2 DATE FROM 1900 TO 1910",
        "1 RESI",
        "2 ADDR 1 rue Imaginaire",
        "3 CITY Brumeval",
        "1 EVEN Engagé",
        "2 TYPE Service militaire",
        "1 CREM",
    )
    events = list(Event.objects.order_by("pk").values_list("kind", "description", "notes"))
    assert events == [
        ("baptism", "", ""),
        ("burial", "", "Cause : épidémie fictive"),
        ("occupation", "Tisserande", ""),
        ("residence", "", "Adresse : 1 rue Imaginaire, Brumeval"),
        ("other", "Service militaire, Engagé", ""),
        ("other", "Crémation", ""),
    ]


def test_union_events_partners_and_kind():
    run(
        "0 @I1@ INDI",
        "0 @I2@ INDI",
        "0 @F1@ FAM",
        "1 HUSB @I1@",
        "1 WIFE @I2@",
        "1 MARB",
        "1 MARC",
        "1 MARR",
        "2 DATE 5 JUN 1878",
        "1 DIV",
        "1 ENGA",
    )
    union = Union.objects.get()
    assert union.gedcom_id == "@F1@"
    assert (union.partner1.gedcom_id, union.partner2.gedcom_id) == ("@I1@", "@I2@")
    assert union.kind == Union.Kind.MARRIAGE
    kinds = list(union.events.order_by("pk").values_list("kind", "description"))
    assert kinds == [
        ("marriage_banns", ""),
        ("marriage_contract", ""),
        ("marriage", ""),
        ("divorce", ""),
        ("other", "Fiançailles"),
    ]


def test_union_with_missing_partner():
    report = run("0 @I1@ INDI", "0 @F1@ FAM", "1 WIFE @I1@", "0 @F2@ FAM", "1 HUSB @I9@")
    first, second = Union.objects.order_by("pk")
    assert (first.partner1, first.partner2.gedcom_id) == (None, "@I1@")
    assert first.kind == Union.Kind.UNKNOWN
    assert (second.partner1, second.partner2) == (None, None)
    assert categories(report) == {r.MISSING_REFERENCES: 1}


# Filiations


def test_filiations_from_chil_and_famc_with_pedigree():
    report = run(
        "0 @I1@ INDI",
        "0 @I2@ INDI",
        "1 FAMC @F1@",
        "0 @I3@ INDI",
        "1 FAMC @F1@",
        "2 PEDI adopted",
        "0 @I4@ INDI",
        "1 FAMC @F1@",
        "2 PEDI foster",
        "0 @F1@ FAM",
        "1 HUSB @I1@",
        "1 CHIL @I2@",
        "1 CHIL @I3@",
        "1 CHIL @I9@",
    )
    kinds = dict(Filiation.objects.values_list("child__gedcom_id", "kind"))
    assert kinds == {"@I2@": "biological", "@I3@": "adopted", "@I4@": "foster"}
    assert report.created[r.FILIATIONS] == 3
    assert categories(report) == {r.MISSING_REFERENCES: 1}


def test_inconsistent_family_links_are_skipped():
    report = run(
        "0 @I1@ INDI",
        "1 FAMC @F9@",
        "0 @F1@ FAM",
        "1 HUSB @I1@",
        "1 WIFE @I1@",
        "1 CHIL @I1@",
    )
    union = Union.objects.get()
    assert (union.partner1.gedcom_id, union.partner2) == ("@I1@", None)
    assert not Filiation.objects.exists()
    assert categories(report) == {r.INCONSISTENT_FAMILIES: 2, r.MISSING_REFERENCES: 1}


# Lieux et coordonnées


def test_places_with_header_form():
    report = run(
        "0 @I1@ INDI",
        "1 BIRT",
        f"2 PLAC {BRUMEVAL}",
        "1 DEAT",
        "2 PLAC Les Granges, Hautcourt, 99002, 99200, Val-Fictif, Région Imaginaire, Utopie",
    )
    places = {place.name: place for place in Place.objects.all()}
    assert set(places) == {
        "Utopie",
        "Région Imaginaire",
        "Brumeval",
        "Val-Fictif",
        "Hautcourt",
        "Les Granges",
    }
    assert places["Utopie"].kind == Place.Kind.COUNTRY
    assert places["Utopie"].parent is None
    assert places["Brumeval"].parent == places["Région Imaginaire"]
    assert places["Brumeval"].kind == Place.Kind.MUNICIPALITY
    assert places["Val-Fictif"].kind == Place.Kind.DEPARTMENT
    assert places["Les Granges"].kind == Place.Kind.LOCALITY
    assert (
        str(places["Les Granges"])
        == "Les Granges, Hautcourt, Val-Fictif, Région Imaginaire, Utopie"
    )
    assert report.created[r.PLACES] == 6
    assert report.ignored[r.IGNORED_PLACE_CODES] == 2  # les codes postaux
    assert places["Brumeval"].insee_code == "99001"
    # Le code va sur la commune, pas sur le lieu-dit ni sur les niveaux au-dessus.
    assert places["Hautcourt"].insee_code == "99002"
    assert places["Les Granges"].insee_code == ""
    assert places["Utopie"].insee_code == ""
    birth = Event.objects.get(kind=Event.Kind.BIRTH)
    assert birth.place == places["Brumeval"]


def test_insee_code_of_corsica_is_kept_in_upper_case():
    run("0 @I1@ INDI", "1 BIRT", "2 PLAC , Brumeval, 2a004, , , , Utopie")
    assert Place.objects.get(name="Brumeval").insee_code == "2A004"


@pytest.mark.parametrize(
    "plac",
    [
        ", Brumeval, 9900, , , , Utopie",  # mal formé
        ", , 99001, , , Région Imaginaire, Utopie",  # pas de commune où le mettre
    ],
)
def test_unusable_insee_code_is_warned(plac):
    report = run("0 @I1@ INDI", "1 BIRT", f"2 PLAC {plac}")
    assert not Place.objects.exclude(insee_code="").exists()
    assert categories(report) == {r.INSEE_CODES: 1}


def test_conflicting_insee_codes_keep_the_first():
    report = run(
        "0 @I1@ INDI",
        "1 BIRT",
        f"2 PLAC {BRUMEVAL}",
        "1 DEAT",
        "2 PLAC , Brumeval, 99009, , , Région Imaginaire, Utopie",
    )
    assert Place.objects.get(name="Brumeval").insee_code == "99001"
    assert categories(report) == {r.INSEE_CODES: 1}


def test_insee_code_completes_an_existing_place_without_replacing_one():
    utopie = Place.objects.create(name="Utopie")
    region = Place.objects.create(name="Région Imaginaire", parent=utopie)
    brumeval = Place.objects.create(name="Brumeval", parent=region)
    hautcourt = Place.objects.create(name="Hautcourt", parent=region, insee_code="99777")
    report = run(
        "0 @I1@ INDI",
        "1 BIRT",
        f"2 PLAC {BRUMEVAL}",
        "1 DEAT",
        "2 PLAC , Hautcourt, 99002, , , Région Imaginaire, Utopie",
    )
    brumeval.refresh_from_db()
    hautcourt.refresh_from_db()
    assert (brumeval.insee_code, hautcourt.insee_code) == ("99001", "99777")
    assert categories(report) == {r.INSEE_CODES: 1}


def test_places_without_header_form():
    report = run("0 @I1@ INDI", "1 BIRT", "2 PLAC Brumeval, , Utopie", form=None)
    brumeval = Place.objects.get(name="Brumeval")
    assert str(brumeval) == "Brumeval, Utopie"
    assert brumeval.kind == ""
    assert report.warnings == {}


def test_place_not_matching_form_is_warned():
    report = run("0 @I1@ INDI", "1 BIRT", "2 PLAC Bourg-Perdu")
    assert Place.objects.get().name == "Bourg-Perdu"
    assert categories(report) == {r.PLACE_FORMAT: 1}


def test_same_place_is_created_once_and_existing_places_are_reused():
    utopie = Place.objects.create(name="Utopie", kind=Place.Kind.COUNTRY)
    report = run(
        "0 @I1@ INDI",
        "1 BIRT",
        f"2 PLAC {BRUMEVAL}",
        "1 DEAT",
        f"2 PLAC {BRUMEVAL}",
    )
    assert Place.objects.count() == 3
    assert Place.objects.get(name="Région Imaginaire").parent == utopie
    assert report.created[r.PLACES] == 2
    assert Event.objects.filter(place__name="Brumeval").count() == 2


def test_coordinates_go_to_the_finest_place():
    run(
        "0 @I1@ INDI",
        "1 BIRT",
        f"2 PLAC {BRUMEVAL}",
        "3 MAP",
        "4 LATI N45.12345",
        "4 LONG W0.5",
    )
    brumeval = Place.objects.get(name="Brumeval")
    assert (brumeval.latitude, brumeval.longitude) == (Decimal("45.12345"), Decimal("-0.5"))
    assert brumeval.coordinates_source == Place.CoordinatesSource.IMPORTED
    assert not Place.objects.get(name="Utopie").has_coordinates


def test_conflicting_coordinates_keep_the_first():
    report = run(
        "0 @I1@ INDI",
        "1 BIRT",
        f"2 PLAC {BRUMEVAL}",
        "3 MAP",
        "4 LATI N45.1",
        "4 LONG E3.1",
        "1 DEAT",
        f"2 PLAC {BRUMEVAL}",
        "3 MAP",
        "4 LATI N45.2",
        "4 LONG E3.1",
        "1 BURI",
        f"2 PLAC {BRUMEVAL}",
        "3 MAP",
        "4 LATI N45.10",
        "4 LONG E3.1000",
    )
    brumeval = Place.objects.get(name="Brumeval")
    assert brumeval.latitude == Decimal("45.1")
    assert categories(report) == {r.CONFLICTING_COORDINATES: 1}
    assert str(report.warnings[r.CONFLICTING_COORDINATES][0]) == "ligne 15, @I1@ : MAP"


def test_coordinates_on_an_existing_place():
    Place.objects.create(name="Utopie", latitude=1, longitude=2, coordinates_source="manual")
    Place.objects.create(name="Atlantide")
    report = run(
        "0 @I1@ INDI",
        "1 BIRT",
        "2 PLAC Utopie",
        "3 MAP",
        "4 LATI N10",
        "4 LONG E10",
        "1 DEAT",
        "2 PLAC Atlantide",
        "3 MAP",
        "4 LATI S10",
        "4 LONG W10",
        form=None,
    )
    utopie, atlantide = Place.objects.get(name="Utopie"), Place.objects.get(name="Atlantide")
    assert (utopie.latitude, utopie.coordinates_source) == (Decimal(1), "manual")
    assert (atlantide.latitude, atlantide.coordinates_source) == (Decimal(-10), "imported")
    assert categories(report) == {r.CONFLICTING_COORDINATES: 1}


def test_invalid_coordinates_are_ignored():
    report = run("0 @I1@ INDI", "1 BIRT", f"2 PLAC {BRUMEVAL}", "3 MAP", "4 LATI E3", "4 LONG E3")
    assert not Place.objects.filter(latitude__isnull=False).exists()
    assert categories(report) == {r.INVALID_COORDINATES: 1}


# Sources et citations


def test_sources_and_pointer_citations():
    report = run(
        "0 @S1@ SOUR",
        "1 TITL Registre des naissances",
        "2 CONC  de Brumeval",
        "1 AUTH Mairie fictive",
        "1 REPO @R1@",
        "2 CALN 3 E 99",
        "0 @R1@ REPO",
        "1 NAME Archives imaginaires",
        "0 @S2@ SOUR",
        "0 @I1@ INDI",
        "1 SOUR @S2@",
        "1 BIRT",
        "2 SOUR @S1@",
        "3 PAGE acte 12",
        "3 QUAY 3",
        "3 DATA",
        "4 DATE 13 MAR 1850",
        "4 TEXT Transcription",
        "5 CONT fictive",
        "1 DEAT",
        "2 SOUR @S9@",
    )
    s1, s2 = Source.objects.order_by("gedcom_id")
    assert (s1.gedcom_id, s1.title, s1.author) == (
        "@S1@",
        "Registre des naissances de Brumeval",
        "Mairie fictive",
    )
    assert (s1.repository, s1.call_number) == ("Archives imaginaires", "3 E 99")
    assert (s2.gedcom_id, s2.title) == ("@S2@", "(source sans titre)")
    on_birth = Citation.objects.get(event__kind=Event.Kind.BIRTH)
    assert (on_birth.source, on_birth.page, on_birth.confidence) == (s1, "acte 12", 3)
    assert on_birth.text == "Transcription\nfictive"
    assert on_birth.notes == "Date de l'acte : 13 MAR 1850"
    on_person = Citation.objects.get(person__isnull=False)
    assert on_person.source == s2
    assert report.created[r.CITATIONS] == 2
    assert categories(report) == {r.SOURCES_WITHOUT_TITLE: 1, r.MISSING_REFERENCES: 1}


def test_text_citations_become_sources():
    report = run(
        "0 @I1@ INDI",
        "1 SOUR Registre fictif",
        "2 PAGE folio 3",
        "2 QUAY 9",
        "2 TEXT Extrait",
        "0 @I2@ INDI",
        "1 SOUR Registre fictif",
        "0 @F1@ FAM",
        "1 SOUR Témoignage",
        "2 CONT oral",
    )
    sources = dict(Source.objects.values_list("title", "notes"))
    assert sources == {"Registre fictif": "", "Témoignage": "Témoignage\noral"}
    assert Source.objects.filter(gedcom_id="").count() == 2
    first = Citation.objects.get(person__gedcom_id="@I1@")
    assert (first.page, first.text, first.confidence) == ("folio 3", "Extrait", None)
    assert Citation.objects.get(union__isnull=False).source.title == "Témoignage"
    assert report.created[r.SOURCES] == 2
    assert categories(report) == {r.UNKNOWN_VALUES: 1}


# Éléments ignorés


def test_media_are_counted_not_imported():
    report = run(
        "0 @S1@ SOUR",
        "1 TITL Registre",
        "1 OBJE @O1@",
        "0 @I1@ INDI",
        "1 OBJE @O2@",
        "1 BIRT",
        "2 OBJE @O1@",
        "0 @O1@ OBJE",
        "1 FILE /chemin/fictif/scan.jpg",
        "2 FORM jpg",
        "0 @O2@ OBJE",
        "1 FILE /chemin/fictif/scan.pdf",
    )
    assert report.ignored[r.IGNORED_MEDIA_RECORDS] == 2
    assert report.ignored[r.IGNORED_MEDIA_LINKS] == 3
    assert report.warnings == {}
    # Les identifiants GEDCOM permettront de rattacher les médias plus tard (#20).
    assert Source.objects.get().gedcom_id == "@S1@"
    assert Person.objects.get().gedcom_id == "@I1@"


def test_custom_and_unsupported_tags_are_reported_and_chan_is_silent():
    report = run(
        "0 @I1@ INDI",
        "1 _FICTIF valeur",
        "1 ASSO @I2@",
        "1 CHAN",
        "2 DATE 1 JAN 2026",
        "3 TIME 12:00:00",
        "0 @U1@ SUBM",
        "1 NAME Auteur",
        "0 _LIEU",
        "0 @S1@ SOUR",
        "1 TITL Titre",
        "1 CHAN",
        "2 DATE 1 JAN 2026",
    )
    assert categories(report) == {r.CUSTOM_TAGS: 2, r.UNSUPPORTED_TAGS: 1}
    assert [str(e) for e in report.warnings[r.CUSTOM_TAGS]] == [
        "ligne 15 : _LIEU",
        "ligne 8, @I1@ : _FICTIF",
    ]


def test_header_warnings():
    gedcom = parse("0 HEAD\n1 GEDC\n2 VERS 7.0\n1 CHAR ANSEL\n0 TRLR")
    report = import_gedcom(gedcom)
    assert len(report.warnings[r.HEADER]) == 2


def test_unreadable_lines_are_reported():
    report = run("0 @I1@ INDI", "ligne cassée")
    assert categories(report) == {r.UNREADABLE_LINES: 1}


# Base cible, transaction, simulation


def test_refuses_a_database_with_persons():
    Person.objects.create(given_names="Déjà", surname="Là")
    with pytest.raises(ImportRefused, match="1 personne"):
        run("0 @I1@ INDI")
    assert Person.objects.count() == 1


def test_force_adds_to_existing_data():
    Person.objects.create(given_names="Déjà", surname="Là")
    report = run("0 @I1@ INDI", allow_existing=True)
    assert Person.objects.count() == 2
    assert report.created[r.PERSONS] == 1


def test_force_still_refuses_an_already_imported_file():
    run("0 @I1@ INDI", "0 @S1@ SOUR")
    with pytest.raises(ImportRefused, match="déjà importé"):
        run("0 @I1@ INDI", "0 @S1@ SOUR", allow_existing=True)
    assert Person.objects.count() == 1


def test_dry_run_creates_nothing_but_reports():
    report = run(
        "0 @I1@ INDI", "1 BIRT", f"2 PLAC {BRUMEVAL}", "0 @S1@ SOUR", "1 TITL T", dry_run=True
    )
    assert report.created[r.PERSONS] == 1
    assert report.created[r.PLACES] == 3
    assert not Person.objects.exists()
    assert not Place.objects.exists()
    assert not Source.objects.exists()


def test_import_is_all_or_nothing(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("panne simulée")

    monkeypatch.setattr(Citation.objects, "bulk_create", fail)
    with pytest.raises(RuntimeError):
        run("0 @S1@ SOUR", "1 TITL T", "0 @I1@ INDI", "1 SOUR @S1@")
    assert not Person.objects.exists()
    assert not Source.objects.exists()


# Performances


def test_query_count_does_not_depend_on_the_number_of_persons(django_assert_max_num_queries):
    lines = []
    for i in range(300):
        lines += [
            f"0 @I{i}@ INDI",
            f"1 NAME Prénom{i} /Nom{i % 7}/",
            "1 BIRT",
            f"2 DATE {i % 28 + 1} MAR {1800 + i % 100}",
            f"2 PLAC , Commune{i % 20}, 99{i:03d}, , , Région{i % 3}, Utopie",
            "3 MAP",
            "4 LATI N45.1",
            "4 LONG E3.1",
            "2 SOUR @S1@",
            f"1 FAMC @F{i // 3}@",
        ]
    for f in range(100):
        lines += [f"0 @F{f}@ FAM", "1 MARR", "2 DATE 1850"]
    lines += ["0 @S1@ SOUR", "1 TITL Registre"]
    # Environ 15 requêtes : une par type d'objet et une par niveau de lieux, quel que
    # soit le nombre de personnes (bulk_create découpe lui-même en lots si besoin).
    with django_assert_max_num_queries(20):
        report = run(*lines)
    assert report.created[r.PERSONS] == 300
    assert report.created[r.EVENTS] == 400
    assert report.created[r.PLACES] == 1 + 3 + 60  # pays, régions, communes
