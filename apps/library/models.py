from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.common.models import BaseModel


class LibraryItem(BaseModel):
    """One person's copy of a book: their details, cover, shelf and notes.

    In Phase 1 every book is local: the file stays on the user's device and
    the server keeps only its details, a cover thumbnail and a fingerprint
    (SHA-256 of the file). The fingerprint is how a second device, opening
    the same file, finds this item and its progress. Where the file lives on
    the device is never sent here.
    """

    class StorageMode(models.TextChoices):
        # The file stays on the device. "cloud" (uploaded) comes with the
        # cloud library, "manual" (paper or Kindle) with manual logging.
        LOCAL = "local", "On device"

    class Format(models.TextChoices):
        EPUB = "epub", "EPUB"
        PDF = "pdf", "PDF"

    class Shelf(models.TextChoices):
        WANT = "want", "Want to read"
        READING = "reading", "Reading"
        FINISHED = "finished", "Finished"
        ABANDONED = "abandoned", "Abandoned"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="library_items")

    title = models.CharField(max_length=500)
    subtitle = models.CharField(max_length=500, blank=True)
    authors = ArrayField(models.CharField(max_length=200), default=list, blank=True)
    publisher = models.CharField(max_length=200, blank=True)
    publish_date = models.DateField(null=True, blank=True)
    # For books that only state a year.
    publish_year = models.PositiveSmallIntegerField(null=True, blank=True)
    edition = models.CharField(max_length=100, blank=True)
    isbn = models.CharField(max_length=13, blank=True)
    language = models.CharField(max_length=35, blank=True)
    description = models.TextField(blank=True)
    tags = ArrayField(models.CharField(max_length=50), default=list, blank=True)
    cover_key = models.CharField(max_length=255, blank=True)

    shelf = models.CharField(max_length=10, choices=Shelf.choices, default=Shelf.WANT)
    rating = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    # Private to the owner.
    notes = models.TextField(blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    # When the book was last read on any device; "Continue reading" sorts by it.
    last_opened_at = models.DateTimeField(null=True, blank=True)

    storage_mode = models.CharField(max_length=10, choices=StorageMode.choices, default=StorageMode.LOCAL)
    fingerprint = models.CharField(max_length=64, blank=True)
    file_format = models.CharField(max_length=10, choices=Format.choices)
    file_size = models.PositiveBigIntegerField(null=True, blank=True)
    page_count = models.PositiveIntegerField(null=True, blank=True)
    # EPUBs have no fixed pages: characters / 1,800, worked out on the device.
    # Turns percent read into "pages read" so stats compare across formats.
    est_pages = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "fingerprint"], condition=~Q(fingerprint=""), name="library_item_user_fingerprint_unique"
            ),
        ]
        indexes = [models.Index(fields=["user", "shelf"]), models.Index(fields=["user", "-last_opened_at"])]

    def __str__(self):
        return self.title

    @property
    def pages(self) -> int | None:
        """Pages used for "pages read": the real count, else the estimate."""
        return self.page_count or self.est_pages
