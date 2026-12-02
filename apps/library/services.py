from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.common import files

from .models import LibraryItem

COVER_SIDE = 600  # longest side, in pixels


def get_owned(user, pk) -> LibraryItem:
    """The user's own library item, or 404 (never "exists but not yours")."""
    item = LibraryItem.objects.filter(pk=pk, user=user).first()
    if item is None:
        raise NotFound("No such book in your library.")
    return item


def create_local_book(user, details: dict, cover=None) -> tuple[LibraryItem, bool]:
    """Add a book whose file stays on the device. Returns (item, created).

    If the user already has a book with this fingerprint, that one is
    returned unchanged: the same file added twice is the same book.
    """
    fingerprint = details.get("fingerprint", "")
    if fingerprint:
        existing = LibraryItem.objects.filter(user=user, fingerprint=fingerprint).first()
        if existing:
            return existing, False

    if details.get("shelf") == LibraryItem.Shelf.FINISHED:
        details = {**details, "finished_at": timezone.now()}
    cover_key = files.save_image(cover, "covers", max_side=COVER_SIDE, max_mb=settings.COVER_MAX_MB) if cover else ""
    try:
        with transaction.atomic():
            item = LibraryItem.objects.create(
                user=user, storage_mode=LibraryItem.StorageMode.LOCAL, cover_key=cover_key, **details
            )
    except IntegrityError:
        # The same file added from two devices at once: the other request won.
        files.delete(cover_key)
        return LibraryItem.objects.get(user=user, fingerprint=fingerprint), False
    return item, True


def update_details(item: LibraryItem, changes: dict) -> LibraryItem:
    """Apply edits from the owner. Moving a book to Finished stamps when."""
    shelf = changes.get("shelf")
    if shelf == LibraryItem.Shelf.FINISHED and item.shelf != shelf:
        item.finished_at = timezone.now()
    elif shelf and shelf != LibraryItem.Shelf.FINISHED:
        item.finished_at = None
    for field, value in changes.items():
        setattr(item, field, value)
    item.save()
    return item


def set_cover(item: LibraryItem, upload) -> None:
    old_key = item.cover_key
    item.cover_key = files.save_image(upload, "covers", max_side=COVER_SIDE, max_mb=settings.COVER_MAX_MB)
    item.save(update_fields=["cover_key", "updated_at"])
    files.delete(old_key)


def remove_cover(item: LibraryItem) -> None:
    if item.cover_key:
        files.delete(item.cover_key)
        item.cover_key = ""
        item.save(update_fields=["cover_key", "updated_at"])


def delete_item(item: LibraryItem) -> None:
    """Remove the book and everything recorded about reading it."""
    cover_key = item.cover_key
    item.delete()
    files.delete(cover_key)


def delete_all_for(user) -> None:
    """Account deletion: every book, its cover and its reading history."""
    for key in LibraryItem.objects.filter(user=user).exclude(cover_key="").values_list("cover_key", flat=True):
        files.delete(key)
    LibraryItem.objects.filter(user=user).delete()
