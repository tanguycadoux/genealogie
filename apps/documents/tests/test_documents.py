"""Modèle Document : formats, taille, nom généré, suppression, et la vue du fichier."""

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.documents.models import Document
from apps.genealogy.models import Source

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.7\n%fictif\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"fictif"
JPEG = b"\xff\xd8\xff\xe0fictif"
WEBP = b"RIFF\x00\x00\x00\x00WEBPfictif"


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


def create(content=PDF, name="Acte Dupont.pdf", **fields):
    document = Document(
        file=SimpleUploadedFile(name, content), **{"title": "Acte de mariage", **fields}
    )
    document.full_clean()
    document.save()
    return document


def stored(media):
    return sorted(path.name for path in media.rglob("*") if path.is_file())


@pytest.mark.parametrize(
    ("content", "extension"), [(PDF, "pdf"), (PNG, "png"), (JPEG, "jpg"), (WEBP, "webp")]
)
def test_accepted_formats_get_a_generated_name(content, extension):
    # L'extension vient du contenu, pas du nom d'origine.
    document = create(content, name="Dupont Jean.txt")

    assert document.file.name.startswith("documents/")
    assert document.file.name.endswith(f".{extension}")
    assert "Dupont" not in document.file.name


@pytest.mark.parametrize("content", [b"GIF89a...", b"<svg></svg>", b"texte"])
def test_other_formats_are_refused_whatever_their_name(content, media):
    with pytest.raises(ValidationError, match="Format refusé"):
        create(content, name="acte.pdf")
    with pytest.raises(ValidationError, match="Format refusé"):
        Document.objects.create(title="x", file=SimpleUploadedFile("acte.pdf", content))
    assert stored(media) == []


def test_file_too_large_is_refused(settings):
    settings.DOCUMENT_MAX_SIZE_MB = 1
    with pytest.raises(ValidationError, match="1 Mo au maximum"):
        create(PDF + b"0" * 1024 * 1024)


def test_saved_document_stays_editable_when_the_limit_drops_or_the_file_is_missing(settings, media):
    document = create()
    (media / document.file.name).unlink()
    settings.DOCUMENT_MAX_SIZE_MB = 0

    document.title = "Nouveau titre"
    document.full_clean()
    document.save()


def test_date_range():
    document = create(date="1900-1909")

    assert str(document.date) == "de 1900 à 1909"
    assert (document.date_min.year, document.date_max.year) == (1900, 1909)


@pytest.mark.parametrize("bulk", [False, True])
def test_deleting_a_document_deletes_its_file(bulk, media, django_capture_on_commit_callbacks):
    document = create()
    assert len(stored(media)) == 1

    with django_capture_on_commit_callbacks(execute=True):
        Document.objects.all().delete() if bulk else document.delete()

    assert stored(media) == []


def test_replacing_the_file_deletes_the_old_one(media, django_capture_on_commit_callbacks):
    document = create()

    with django_capture_on_commit_callbacks(execute=True):
        document.file = SimpleUploadedFile("nouveau.png", PNG)
        document.save()

    assert stored(media) == [document.file.name.removeprefix("documents/")]


def test_deleting_the_source_keeps_the_document():
    source = Source.objects.create(title="Registre fictif")
    document = create(source=source)

    source.delete()

    document.refresh_from_db()
    assert document.source is None


def test_file_is_served_by_the_application_only(client):
    document = create(title="Acte de mariage Le Goël")
    url = reverse("core:document_file", args=[document.pk])

    response = client.get(url)

    assert b"".join(response.streaming_content) == PDF
    assert response["Content-Type"] == "application/pdf"
    assert response["Content-Disposition"] == 'inline; filename="acte-de-mariage-le-goel.pdf"'
    assert response["X-Frame-Options"] == "SAMEORIGIN"
    assert client.get(f"/media/{document.file.name}").status_code == 404


def test_unknown_document_or_missing_file_is_not_found(client, media):
    document = create()
    (media / document.file.name).unlink()

    for pk in (document.pk, document.pk + 1):
        assert client.get(reverse("core:document_file", args=[pk])).status_code == 404
