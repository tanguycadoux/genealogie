"""Tests du lecteur GEDCOM (Python pur, sans base de données)."""

import codecs

import pytest

from apps.gedcom.reader import GedcomReadError, decode, parse, read_file


def test_levels_build_a_tree():
    gedcom = parse("0 @I1@ INDI\n1 BIRT\n2 DATE 1850\n2 PLAC Brumeval\n1 SEX F\n0 TRLR\n")
    person, trailer = gedcom.records
    assert (person.xref, person.tag, person.line) == ("@I1@", "INDI", 1)
    assert [child.tag for child in person.children] == ["BIRT", "SEX"]
    birth = person.first("BIRT")
    assert [(c.tag, c.value, c.line) for c in birth.children] == [
        ("DATE", "1850", 3),
        ("PLAC", "Brumeval", 4),
    ]
    assert person.value_of("SEX") == "F"
    assert person.value_of("DEAT", "absent") == "absent"
    assert trailer.tag == "TRLR"
    assert gedcom.problems == []


def test_bom_is_removed():
    data = codecs.BOM_UTF8 + b"0 HEAD\n1 CHAR UTF-8\n0 TRLR\n"
    gedcom = parse(decode(data))
    assert gedcom.head is not None
    assert gedcom.head.value_of("CHAR") == "UTF-8"


def test_bom_in_text_is_removed():
    assert parse("﻿0 HEAD\n").head is not None


@pytest.mark.parametrize("newline", ["\r\n", "\r", "\n"])
def test_line_endings(newline):
    gedcom = parse(newline.join(["0 @N1@ NOTE Début", "1 CONT suite", "0 TRLR", ""]))
    assert gedcom.records[0].value == "Début\nsuite"
    assert gedcom.records[1].line == 3


def test_cont_and_conc():
    gedcom = parse(
        "0 @N1@ NOTE Pre\n"
        "1 CONC mière ligne\n"
        "1 CONT \n"
        "1 CONT troisième\n"
        "1 CONC  ligne\n"
        "1 SOUR @S1@\n"
    )
    note = gedcom.records[0]
    assert note.value == "Première ligne\n\ntroisième ligne"
    # Les CONT et CONC disparaissent de l'arbre ; la ligne suivante reste rattachée.
    assert [child.tag for child in note.children] == ["SOUR"]


def test_cont_under_a_sub_line():
    gedcom = parse("0 @I1@ INDI\n1 NOTE a\n2 CONT b\n1 SEX M\n")
    person = gedcom.records[0]
    assert person.value_of("NOTE") == "a\nb"
    assert [child.tag for child in person.children] == ["NOTE", "SEX"]


def test_value_spaces_are_kept_and_at_signs_unescaped():
    gedcom = parse("0 @N1@ NOTE  deux espaces @@ arobase \n1 SOUR @S1@\n")
    note = gedcom.records[0]
    assert note.value == " deux espaces @ arobase "
    assert note.first("SOUR").is_pointer
    assert not note.is_pointer


def test_problems_are_reported_and_reading_continues():
    gedcom = parse("1 SEX M\n0 @I1@ INDI\nn'importe quoi\n1 SEX F\n3 DATE 1850\n1 CONC x\n")
    assert [(p.line, p.message) for p in gedcom.problems] == [
        (1, "ligne hors de tout enregistrement"),
        (3, "ligne illisible"),
        (5, "niveau 3 sauté : rattachée à la ligne de niveau 1"),
    ]
    person = gedcom.records[0]
    # La ligne de niveau 3 est rattachée à la dernière ligne lue ; le CONC qui suit
    # prolonge la valeur de l'enregistrement.
    assert person.first("SEX").first("DATE").value == "1850"
    assert person.value == "x"


def test_cont_without_parent():
    gedcom = parse("0 HEAD\n2 CONT perdu\n")
    assert [p.message for p in gedcom.problems] == ["CONT sans ligne à prolonger"]


def test_blank_lines_and_leading_spaces_are_tolerated():
    gedcom = parse("\n  0 HEAD\n\n   1 CHAR UTF-8\n")
    assert gedcom.head.value_of("CHAR") == "UTF-8"
    assert gedcom.problems == []


def test_utf16_with_bom():
    data = "0 HEAD\n1 NOTE été\n".encode("utf-16")
    assert parse(decode(data)).head.value_of("NOTE") == "été"


def test_non_utf8_is_refused():
    with pytest.raises(GedcomReadError, match="pas en UTF-8"):
        decode("0 HEAD\n1 NOTE été\n".encode("latin-1"))


def test_read_file(tmp_path):
    path = tmp_path / "fichier.ged"
    path.write_bytes(codecs.BOM_UTF8 + b"0 HEAD\r\n0 TRLR\r\n")
    assert [record.tag for record in read_file(path).records] == ["HEAD", "TRLR"]
