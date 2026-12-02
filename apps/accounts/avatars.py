"""Profile pictures, stored privately as a JPEG of at most 512 px."""
from django.conf import settings

from apps.common import files


def save_avatar(user, upload) -> None:
    old_key = user.avatar_key
    user.avatar_key = files.save_image(upload, "avatars", max_side=512, max_mb=settings.AVATAR_MAX_MB)
    user.save(update_fields=["avatar_key", "updated_at"])
    files.delete(old_key)


def remove_avatar(user) -> None:
    if user.avatar_key:
        files.delete(user.avatar_key)
        user.avatar_key = ""
        user.save(update_fields=["avatar_key", "updated_at"])
