"""Les fichiers des documents : formats acceptés, taille maximale, nom et suppression.

Le format est reconnu **au contenu** (les premiers octets), jamais à l'extension ni au
type annoncé par le navigateur.
"""

import logging
import uuid
from pathlib import PurePosixPath

from django.conf import settings
from django.core.exceptions import ValidationError

logger = logging.getLogger(__name__)

# Dossier des documents, sous MEDIA_ROOT.
FOLDER = "documents"
# Dossier de leurs vignettes (voir apps.documents.thumbnails).
THUMBNAIL_FOLDER = "thumbnails"

# Extension donnée au fichier enregistré → type MIME servi.
CONTENT_TYPES = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}


def detect_extension(file) -> str | None:
    """Extension correspondant au contenu du fichier, ou ``None`` s'il n'est pas accepté."""
    position = file.tell()
    file.seek(0)
    head = file.read(12)
    file.seek(position)
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


def validate_file(file) -> None:
    """Refuse un fichier trop lourd ou d'un autre format.

    Un fichier déjà enregistré n'est pas relu : on peut modifier un document dont le
    fichier manque sur cette machine, ou dépasse une limite abaissée depuis.
    """
    if getattr(file, "_committed", False):
        return
    limit = settings.DOCUMENT_MAX_SIZE_MB
    if file.size > limit * 1024 * 1024:
        raise ValidationError(f"Fichier trop lourd : {limit} Mo au maximum.", code="file_too_large")
    if detect_extension(file) is None:
        raise ValidationError(
            "Format refusé : seuls les fichiers PDF, JPEG, PNG et WebP sont acceptés.",
            code="file_format",
        )


def upload_to(document, filename: str) -> str:
    """Nom généré : le nom d'origine (souvent parlant, donc privé) n'est pas gardé."""
    extension = detect_extension(document.file)
    if extension is None:  # enregistrement sans full_clean()
        validate_file(document.file)
    return f"{FOLDER}/{uuid.uuid4().hex}.{extension}"


def thumbnail_name(name: str) -> str:
    """Nom de la vignette du fichier ``name``."""
    return f"{THUMBNAIL_FOLDER}/{PurePosixPath(name).stem}.jpg"


def delete_file(storage, name: str) -> None:
    """Supprime un fichier devenu inutile et sa vignette, sans faire échouer l'opération
    en cours.

    Sous Windows, un fichier encore ouvert (en cours de lecture) ne peut pas être
    supprimé : il reste alors sur le disque, et le journal le signale.
    """
    for target in (name, thumbnail_name(name)):
        try:
            storage.delete(target)
        except OSError:
            logger.warning("Fichier de document non supprimé : %s", target, exc_info=True)
