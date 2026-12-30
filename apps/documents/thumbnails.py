"""Vignettes des documents (#23) : une petite image JPEG de l'image ou de la 1re page du PDF.

La vignette n'est pas enregistrée en base : son nom découle de celui du fichier
(``documents/<nom>.pdf`` → ``thumbnails/<nom>.jpg``). Une génération qui échoue ne fait
rien échouer : le document reste sans vignette, et une image de repli est montrée.
"""

import io
import logging
import os
import tempfile
import threading
from pathlib import Path

import pypdfium2
from PIL import Image, ImageOps

from apps.documents import files

logger = logging.getLogger(__name__)

# Plus grand côté d'une vignette, en pixels (le double de la taille affichée, pour les
# écrans à haute densité).
SIZE = 400
CONTENT_TYPE = "image/jpeg"

# PDFium ne supporte pas les appels simultanés, et le serveur traite les requêtes en
# parallèle.
_pdfium_lock = threading.Lock()


def exists(document) -> bool:
    return document.file.storage.exists(files.thumbnail_name(document.file.name))


def generate(document) -> bool:
    """(Re)crée la vignette de ``document`` ; ``False`` si ce n'est pas possible (fichier
    absent, illisible, corrompu…), sans lever d'erreur."""
    if not document.file:
        return False
    storage, name = document.file.storage, document.file.name
    try:
        with storage.open(name, "rb") as file:
            content = file.read()
        render = _render_pdf if name.endswith(".pdf") else _render_image
        _write(Path(storage.path(files.thumbnail_name(name))), render(content))
    except Exception:  # Pillow et PDFium lèvent des erreurs très diverses
        logger.warning("Vignette non générée : %s", name, exc_info=True)
        return False
    return True


def _render_pdf(content: bytes) -> Image.Image:
    with _pdfium_lock:
        pdf = pypdfium2.PdfDocument(content)
        try:
            page = pdf[0]
            # L'échelle part de la page : un grand format n'est pas rendu en entier.
            bitmap = page.render(scale=SIZE / max(page.get_size()))
            # La copie détache l'image de la mémoire de PDFium, libérée ensuite.
            return bitmap.to_pil().copy()
        finally:
            pdf.close()


def _render_image(content: bytes) -> Image.Image:
    with Image.open(io.BytesIO(content)) as image:
        image.draft("RGB", (SIZE, SIZE))  # JPEG : décodage réduit, bien plus rapide
        # Photo prise au téléphone : l'orientation est dans les métadonnées.
        upright = ImageOps.exif_transpose(image)
        if upright.mode.startswith("I;16"):  # scan en niveaux de gris sur 16 bits
            upright = upright.point(lambda value: value / 256).convert("L")
        upright.thumbnail((SIZE, SIZE))
        # Le JPEG n'a pas de transparence : elle devient blanche, comme du papier.
        rgba = upright.convert("RGBA")
        return Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba)


def _write(path: Path, image: Image.Image) -> None:
    """Écrit à côté puis renomme : une vignette à moitié écrite n'est jamais servie."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(descriptor, "wb") as file:
            image.convert("RGB").save(file, "JPEG", quality=85)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
