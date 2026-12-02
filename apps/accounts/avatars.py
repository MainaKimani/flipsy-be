"""Profile pictures: checked and re-encoded with Pillow, stored privately
under avatars/<uuid>.jpg. The user row keeps only the storage key."""
import io
import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import status

from apps.common.exceptions import ApiError

SIZE = 512  # longest side, in pixels


def save_avatar(user, upload) -> None:
    if upload.size > settings.AVATAR_MAX_MB * 1024 * 1024:
        raise ApiError(
            "avatar_too_large",
            f"Choose an image under {settings.AVATAR_MAX_MB} MB.",
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )
    try:
        image = Image.open(upload)
        image = ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ApiError("avatar_invalid", "That file isn't an image we can use.")
    image.thumbnail((SIZE, SIZE))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85, optimize=True)

    old_key = user.avatar_key
    user.avatar_key = default_storage.save(f"avatars/{uuid.uuid4()}.jpg", ContentFile(out.getvalue()))
    user.save(update_fields=["avatar_key", "updated_at"])
    if old_key:
        default_storage.delete(old_key)


def remove_avatar(user) -> None:
    if user.avatar_key:
        default_storage.delete(user.avatar_key)
        user.avatar_key = ""
        user.save(update_fields=["avatar_key", "updated_at"])
