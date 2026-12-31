"""Plusieurs images d'un même acte (recto et verso, deux pages d'un registre) réunies en un
PDF d'une page par image, puisqu'un document est un seul fichier.

Sans perte : un JPEG est recopié tel quel dans le PDF, son orientation (métadonnées) étant
rendue par le placement sur la page ; un PNG ou un WebP garde tous ses pixels.
"""

import io
import re
import threading
from pathlib import PurePosixPath

import pypdfium2
from PIL import Image, ImageOps

from apps.documents import files

# PDFium ne supporte pas les appels simultanés, et le serveur traite les requêtes en
# parallèle : tout appel passe par ce verrou.
pdfium_lock = threading.Lock()

# Plus grand côté d'une page, en points : celui d'une feuille A4. L'image garde sa définition.
PAGE_SIZE = 842

# Orientation EXIF → placement (a, b, c, d, e, f) de l'image sur une page de largeur W et de
# hauteur H.
_PLACEMENTS = {
    1: lambda w, h: (w, 0, 0, h, 0, 0),
    2: lambda w, h: (-w, 0, 0, h, w, 0),
    3: lambda w, h: (-w, 0, 0, -h, w, h),
    4: lambda w, h: (w, 0, 0, -h, 0, h),
    5: lambda w, h: (0, -h, -w, 0, w, h),
    6: lambda w, h: (0, -h, w, 0, 0, h),
    7: lambda w, h: (0, h, w, 0, 0, 0),
    8: lambda w, h: (0, h, -w, 0, w, 0),
}
_ORIENTATION_TAG = 0x0112


def page_order(name: str) -> list:
    """Clé de tri d'un nom de fichier, les nombres comptant comme tels : « page2 » précède
    « page10 », et « acte » précède « acte (2) »."""
    stem = PurePosixPath(name).stem.casefold()
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", stem)]


def images_to_pdf(images) -> bytes:
    """Le PDF des ``images`` (fichiers JPEG, PNG ou WebP), une par page, dans l'ordre donné.

    Lève une erreur (de types divers, venus de Pillow ou de PDFium) si une image est
    illisible.
    """
    with pdfium_lock:
        pdf = pypdfium2.PdfDocument.new()
        try:
            for file in images:
                _add_page(pdf, file)
            output = io.BytesIO()
            pdf.save(output)
            return output.getvalue()
        finally:
            pdf.close()


def _add_page(pdf, file) -> None:
    is_jpeg = files.detect_extension(file) == "jpg"
    file.seek(0)
    content = file.read()
    picture = pypdfium2.PdfImage.new(pdf)
    with Image.open(io.BytesIO(content)) as image:
        if is_jpeg:
            orientation = image.getexif().get(_ORIENTATION_TAG, 1)
            width, height = image.size
            # Décodage réduit, pour refuser un fichier tronqué : ses octets sont recopiés.
            image.draft(None, (1, 1))
            image.load()
            picture.load_jpeg(io.BytesIO(content), inline=True)
        else:
            orientation = 1
            upright = _flatten(ImageOps.exif_transpose(image))
            width, height = upright.size
            picture.set_bitmap(pypdfium2.PdfBitmap.from_pil(upright))
    if orientation not in _PLACEMENTS:
        orientation = 1
    if orientation >= 5:  # quart de tour : largeur et hauteur s'échangent
        width, height = height, width
    scale = PAGE_SIZE / max(width, height)
    size = width * scale, height * scale
    picture.set_matrix(pypdfium2.PdfMatrix(*_PLACEMENTS[orientation](*size)))
    page = pdf.new_page(*size)
    page.insert_obj(picture)
    page.gen_content()


def _flatten(image: Image.Image) -> Image.Image:
    """En gris ou en RVB ; la transparence devient blanche, comme du papier."""
    if image.mode.startswith("I;16"):  # scan en niveaux de gris sur 16 bits
        return image.point(lambda value: value / 256).convert("L")
    if image.mode in ("1", "L"):
        return image.convert("L")
    if not image.has_transparency_data:
        return image.convert("RGB")
    rgba = image.convert("RGBA")
    return Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
