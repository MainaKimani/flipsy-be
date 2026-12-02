"""Private files (avatars, covers; book files later), stored through Django's
storage API under a storage key. Rows keep the key, never a URL."""
import io
import uuid

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.http import FileResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import status
from rest_framework.exceptions import NotFound

from .exceptions import ApiError


def save_image(upload, folder: str, *, max_side: int, max_mb: int) -> str:
    """Check an uploaded image, shrink it to fit max_side and store it as JPEG.

    Re-encoding means nothing but pixels reaches storage (no scripts, no
    EXIF location). Returns the new storage key.
    """
    if upload.size > max_mb * 1024 * 1024:
        raise ApiError(
            "image_too_large", f"Choose an image under {max_mb} MB.", status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
        )
    try:
        image = Image.open(upload)
        image = ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ApiError("image_invalid", "That file isn't an image we can use.")
    image.thumbnail((max_side, max_side))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=82, optimize=True)
    return default_storage.save(f"{folder}/{uuid.uuid4()}.jpg", ContentFile(out.getvalue()))


def delete(key: str) -> None:
    if key:
        default_storage.delete(key)


def serve_image(key: str) -> FileResponse:
    """Stream a stored JPEG. The caller has already checked access."""
    if not key or not default_storage.exists(key):
        raise NotFound("No image.")
    response = FileResponse(default_storage.open(key), content_type="image/jpeg")
    response["Cache-Control"] = "private, max-age=3600"
    return response
