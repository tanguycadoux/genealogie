"""Vignettes : images, PDF, fichiers corrompus, commande de gestion et vue (données fictives)."""

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse
from PIL import Image

from apps.documents import files, thumbnails
from apps.documents.models import Document

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


def image(file_format="PNG", size=(1200, 600), mode="RGB", color="red", **options):
    buffer = io.BytesIO()
    Image.new(mode, size, color).save(buffer, file_format, **options)
    return buffer.getvalue()


def pdf():
    """Deux pages (600 x 300 points) : la première est rouge, la seconde bleue."""
    pages = [Image.new("RGB", (600, 300), color) for color in ("red", "blue")]
    buffer = io.BytesIO()
    pages[0].save(buffer, "PDF", save_all=True, append_images=pages[1:])
    return buffer.getvalue()


CORRUPTED = [b"%PDF-1.7\n%tronque", b"\x89PNG\r\n\x1a\ntronque", b"\xff\xd8\xfftronque"]


@pytest.fixture
def add(django_capture_on_commit_callbacks):
    """Enregistre un document et exécute ce qui suit la transaction."""

    def add(content, document=None):
        document = document or Document(title="Acte fictif")
        with django_capture_on_commit_callbacks(execute=True):
            document.file = SimpleUploadedFile("acte", content)
            document.save()
        return document

    return add


def thumbnail(media, document):
    return media / files.thumbnail_name(document.file.name)


def assert_red(path, size):
    with Image.open(path) as result:
        assert (result.format, result.size) == ("JPEG", size)
        red, green, blue = result.getpixel((size[0] // 2, size[1] // 2))
    assert red > 200
    assert max(green, blue) < 60


@pytest.mark.parametrize(
    "content",
    [image("PNG"), image("JPEG"), image("WEBP"), image(mode="P"), pdf()],
    ids=["png", "jpeg", "webp", "png-palette", "pdf-premiere-page"],
)
def test_thumbnail_is_generated_on_save(content, add, media):
    assert_red(thumbnail(media, add(content)), (400, 200))


def test_small_image_is_not_enlarged_and_transparency_turns_white(add, media):
    document = add(image(size=(40, 20), mode="RGBA", color=(0, 0, 0, 0)))

    with Image.open(thumbnail(media, document)) as result:
        assert result.size == (40, 20)
        assert min(result.getpixel((5, 5))) > 250


def test_photo_is_turned_according_to_its_orientation(add, media):
    exif = Image.Exif()
    exif[0x0112] = 6  # à tourner d'un quart de tour

    document = add(image("JPEG", exif=exif))

    assert_red(thumbnail(media, document), (200, 400))


def test_16_bit_scan_keeps_its_grey_levels(add, media):
    document = add(image(mode="I;16", color=128 * 256))

    with Image.open(thumbnail(media, document)) as result:
        assert 120 < result.getpixel((10, 10))[0] < 136


@pytest.mark.parametrize("content", CORRUPTED, ids=["pdf", "png", "jpeg"])
def test_corrupted_file_is_saved_without_thumbnail(content, add, media, client, caplog):
    document = add(content)

    assert Document.objects.filter(pk=document.pk).exists()
    assert list(media.rglob("*.jpg.tmp")) == []
    assert not thumbnail(media, document).exists()
    assert "Vignette non générée" in caplog.text
    response = client.get(reverse("core:document_thumbnail", args=[document.pk]))
    assert response.status_code == 302
    assert response["Location"].endswith("/static/img/document-sans-vignette.svg")


def test_view_serves_the_thumbnail(add, media, client):
    document = add(pdf())

    response = client.get(reverse("core:document_thumbnail", args=[document.pk]))

    assert response["Content-Type"] == "image/jpeg"
    assert b"".join(response.streaming_content) == thumbnail(media, document).read_bytes()
    assert client.get(reverse("core:document_thumbnail", args=[document.pk + 1])).status_code == 404


def test_thumbnail_follows_the_file(add, media, django_capture_on_commit_callbacks):
    document = add(image())
    first = thumbnail(media, document)

    add(pdf(), document)
    second = thumbnail(media, document)
    assert not first.exists()
    assert second.exists()

    with django_capture_on_commit_callbacks(execute=True):
        document.delete()
    assert not second.exists()


def test_command_creates_missing_thumbnails_and_reports_failures(add, media, capsys):
    good, broken = add(pdf()), add(CORRUPTED[0])
    thumbnail(media, good).unlink()

    call_command("generate_thumbnails")
    assert_red(thumbnail(media, good), (400, 200))
    assert capsys.readouterr().out == (
        f"Vignettes : 1 créée(s), 0 déjà là, 1 en échec.\nDocuments en échec : {broken.pk}\n"
    )

    thumbnail(media, good).write_bytes(b"ancienne")
    call_command("generate_thumbnails")
    assert thumbnail(media, good).read_bytes() == b"ancienne"

    call_command("generate_thumbnails", "--refresh")
    assert_red(thumbnail(media, good), (400, 200))


def test_document_without_file_has_no_thumbnail():
    assert thumbnails.generate(Document(title="x")) is False
