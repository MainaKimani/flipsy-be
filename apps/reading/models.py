from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.accounts.models import Device
from apps.common.models import BaseModel
from apps.library.models import LibraryItem

PERCENT = [MinValueValidator(0), MaxValueValidator(100)]


class ReadingPosition(models.Model):
    """Where the reader is in a book: one row per library item.

    The latest position wins (by the time the client reached it), even when
    it is behind; the furthest point ever reached is kept alongside, so a
    device that is behind can offer "You were further on another device".
    """

    library_item = models.OneToOneField(LibraryItem, on_delete=models.CASCADE, primary_key=True, related_name="position")
    # EPUB CFI, or "page:N" for PDF.
    locator = models.TextField()
    percent = models.DecimalField(max_digits=5, decimal_places=2, validators=PERCENT)
    page = models.PositiveIntegerField(null=True, blank=True)
    device = models.ForeignKey(Device, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # When the client reached this position (clamped to the server's clock).
    updated_at = models.DateTimeField()
    furthest_locator = models.TextField()
    furthest_percent = models.DecimalField(max_digits=5, decimal_places=2, validators=PERCENT)

    def __str__(self):
        return f"{self.library_item} at {self.percent}%"


class ReadingSession(BaseModel):
    """One stretch of reading, reported by the reader: started, kept alive by
    heartbeats with the active seconds so far, and ended by the client (or
    by close_stale_sessions when heartbeats stop). Keyed by a client-made
    id, so a client can safely resend it from its offline outbox."""

    class Source(models.TextChoices):
        READER = "reader", "Reader"

    library_item = models.ForeignKey(LibraryItem, on_delete=models.CASCADE, related_name="sessions")
    client_session_id = models.UUIDField(unique=True)
    device = models.ForeignKey(Device, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.READER)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    last_heartbeat_at = models.DateTimeField(default=timezone.now)
    start_percent = models.DecimalField(max_digits=5, decimal_places=2, validators=PERCENT)
    end_percent = models.DecimalField(max_digits=5, decimal_places=2, validators=PERCENT)
    active_seconds = models.PositiveIntegerField(default=0)
    pages_read = models.PositiveIntegerField(default=0)

    class Meta:
        indexes = [
            models.Index(fields=["library_item", "started_at"]),
            models.Index(fields=["ended_at", "last_heartbeat_at"]),
        ]

    def __str__(self):
        return f"{self.library_item} from {self.started_at:%Y-%m-%d %H:%M}"


class Bookmark(BaseModel):
    library_item = models.ForeignKey(LibraryItem, on_delete=models.CASCADE, related_name="bookmarks")
    locator = models.TextField()
    percent = models.DecimalField(max_digits=5, decimal_places=2, validators=PERCENT)
    label = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ("percent", "created_at")

    def __str__(self):
        return self.label or self.locator
