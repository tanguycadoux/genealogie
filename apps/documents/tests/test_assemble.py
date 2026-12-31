"""Plusieurs images réunies en un PDF, à la saisie d'un document."""

import io

import pypdfium2
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image, ImageOps

from apps.documents import assemble
from apps.documents.models import Document

COLOURS = [(220, 0, 0), (0, 180, 0), (0, 0, 220), (250, 220, 0)]  # quatre quarts distincts


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def image_bytes(format="JPEG", orientation=None, size=(80, 40), mode="RGB"):
    image = Image.new("RGB", size)
    width, height = size
    for index, colour in enumerate(COLOURS):
        left, top = (index % 2) * width // 2, (index // 2) * height // 2
        image.paste(colour, (left, top, left + width // 2, top + height // 2))
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    output = io.BytesIO()
    image.convert(mode).save(output, format, exif=exif)
    return output.getvalue()


def render(content, index=0):
    pdf = pypdfium2.PdfDocument(content)
    page = pdf[index]
    return page.render(scale=80 / max(page.get_size())).to_pil().convert("RGB")


def quarters(image):
    width, height = image.size
    return [image.getpixel((width * x // 4, height * y // 4)) for y in (1, 3) for x in (1, 3)]


def close(found, expected):
    pairs = zip(found, expected, strict=True)
    return all(abs(a - b) <= 30 for p, q in pairs for a, b in zip(p, q, strict=True))


def pdf_of(*contents):
    return assemble.images_to_pdf([io.BytesIO(content) for content in contents])


@pytest.mark.parametrize("orientation", range(1, 9))
def test_jpeg_keeps_its_exif_orientation(orientation):
    content = image_bytes(orientation=orientation)
    with Image.open(io.BytesIO(content)) as image:
        expected = ImageOps.exif_transpose(image).convert("RGB")

    rendered = render(pdf_of(content))

    assert rendered.size == expected.size
    assert close(quarters(rendered), quarters(expected))


def test_jpeg_is_copied_without_recompression():
    first, second = image_bytes(), image_bytes(size=(40, 80))
    content = pdf_of(first, second)

    assert first in content
    assert second in content
    assert len(pypdfium2.PdfDocument(content)) == 2


@pytest.mark.parametrize(("format", "mode"), [("PNG", "RGB"), ("PNG", "P"), ("WEBP", "RGBA")])
def test_other_formats(format, mode):
    content = image_bytes(format, mode=mode)
    with Image.open(io.BytesIO(content)) as image:
        expected = image.convert("RGB")

    rendered = render(pdf_of(content))

    assert close(quarters(rendered), quarters(expected))


def test_transparency_becomes_white():
    output = io.BytesIO()
    Image.new("RGBA", (80, 40), (0, 0, 0, 0)).save(output, "PNG")

    assert render(pdf_of(output.getvalue())).getpixel((40, 20)) == (255, 255, 255)


def test_numbers_in_names_are_ordered_as_numbers():
    names = ["page10.jpg", "page2.jpg", "Page1.jpg"]

    assert sorted(names, key=assemble.page_order) == ["Page1.jpg", "page2.jpg", "page10.jpg"]
    assert assemble.page_order("acte.jpg") < assemble.page_order("acte (2).jpg")


def add(client, *uploads):
    data = {"title": "Acte", "kind": "civil_record", "_save": ""}
    for prefix in ("person_links", "evidences"):
        data |= {f"{prefix}-TOTAL_FORMS": 0, f"{prefix}-INITIAL_FORMS": 0}
    data["file"] = [SimpleUploadedFile(name, content) for name, content in uploads]
    return client.post(reverse("admin:documents_document_add"), data)


@pytest.mark.django_db
def test_several_images_make_one_document_ordered_by_name(admin_client):
    wide, tall = image_bytes(), image_bytes(size=(40, 80))

    response = add(admin_client, ("page2.jpg", tall), ("page1.jpg", wide))

    assert response.status_code == 302
    document = Document.objects.get()
    assert document.is_pdf
    pdf = pypdfium2.PdfDocument(document.file.read())
    assert [page.get_width() > page.get_height() for page in pdf] == [True, False]


@pytest.mark.django_db
def test_single_image_stays_an_image(admin_client):
    add(admin_client, ("page1.jpg", image_bytes()))

    assert Document.objects.get().file.name.endswith(".jpg")


@pytest.mark.django_db
def test_changing_a_document_without_choosing_a_file_keeps_it(admin_client):
    add(admin_client, ("page1.jpg", image_bytes()))
    document = Document.objects.get()
    data = {"title": "Nouveau titre", "kind": "civil_record", "source": ""}
    for prefix in ("person_links", "evidences"):
        data |= {f"{prefix}-TOTAL_FORMS": 0, f"{prefix}-INITIAL_FORMS": 0}
    url = reverse("admin:documents_document_change", args=[document.pk])

    assert admin_client.post(url, data).status_code == 302
    assert Document.objects.get().file.name == document.file.name


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("second", "message"),
    [
        (b"%PDF-1.7\n", "seules des images"),
        (b"GIF89a", "seules des images"),
        (b"\xff\xd8\xff abime", "illisible"),
    ],
)
def test_refused_files_create_nothing(admin_client, second, message):
    response = add(admin_client, ("a.jpg", image_bytes()), ("b.jpg", second))

    assert message in response.content.decode()
    assert not Document.objects.exists()


@pytest.mark.django_db
def test_total_size_is_limited(admin_client, settings):
    settings.DOCUMENT_MAX_SIZE_MB = 0

    response = add(admin_client, ("a.jpg", image_bytes()), ("b.jpg", image_bytes()))

    assert "en tout" in response.content.decode()
