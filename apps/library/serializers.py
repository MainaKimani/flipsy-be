import re
from decimal import Decimal

from django.urls import reverse
from rest_framework import serializers

from .models import LibraryItem

ISBN_RE = re.compile(r"^(\d{9}[\dX]|\d{13})$")
FINGERPRINT_RE = re.compile(r"^[0-9a-f]{64}$")


class BookSerializer(serializers.ModelSerializer):
    """A book in the owner's library. Everything a reader edits is writable;
    the file facts (format, size, fingerprint) are fixed when it's added."""

    authors = serializers.ListField(child=serializers.CharField(max_length=200), max_length=20, required=False)
    tags = serializers.ListField(child=serializers.CharField(max_length=50), max_length=30, required=False)
    # Typed with hyphens or spaces; stored as the 10 or 13 characters alone.
    isbn = serializers.CharField(max_length=20, required=False, allow_blank=True)
    cover_url = serializers.SerializerMethodField(help_text="Path of the cover image, or null when there is none.")
    progress = serializers.SerializerMethodField(help_text="Percent read, 0 to 100, from the latest position.")

    class Meta:
        model = LibraryItem
        fields = (
            "id", "title", "subtitle", "authors", "publisher", "publish_date", "publish_year", "edition", "isbn",
            "language", "description", "tags", "cover_url",
            "shelf", "rating", "notes", "progress", "finished_at", "last_opened_at",
            "storage_mode", "file_format", "file_size", "fingerprint", "page_count", "est_pages",
            "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "cover_url", "progress", "finished_at", "last_opened_at",
            "storage_mode", "file_format", "file_size", "fingerprint", "created_at", "updated_at",
        )

    def get_cover_url(self, item) -> str | None:
        return reverse("book-cover", args=[item.pk]) if item.cover_key else None

    def get_progress(self, item) -> str:
        """A decimal string ("12.50"), like every percent in the API."""
        position = getattr(item, "position", None)
        return f"{position.percent if position else Decimal('0'):.2f}"

    def validate_title(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("A book needs a title.")
        return value

    def validate_isbn(self, value):
        value = re.sub(r"[\s-]", "", value or "").upper()
        if value and not ISBN_RE.match(value):
            raise serializers.ValidationError("An ISBN has 10 or 13 digits.")
        return value

    def validate_authors(self, value):
        return [a.strip() for a in value if a.strip()]

    def validate_tags(self, value):
        return list(dict.fromkeys(t.strip().lower() for t in value if t.strip()))

    def validate_publish_year(self, value):
        if value is not None and not 1000 <= value <= 2100:
            raise serializers.ValidationError("Enter a four-digit year.")
        return value


class LocalBookCreateSerializer(BookSerializer):
    """Add a book from the device: its details as read from the file (and
    reviewed by the user), facts about the file, and optionally a cover."""

    fingerprint = serializers.CharField(help_text="SHA-256 of the file, lower-case hex.")
    file_format = serializers.ChoiceField(choices=LibraryItem.Format.choices)
    file_size = serializers.IntegerField(min_value=1)
    page_count = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    est_pages = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    cover = serializers.FileField(required=False, write_only=True, help_text="An image; shrunk to 600 px JPEG.")

    class Meta(BookSerializer.Meta):
        fields = (*BookSerializer.Meta.fields, "cover")
        read_only_fields = ("id", "cover_url", "progress", "finished_at", "last_opened_at", "storage_mode",
                            "created_at", "updated_at")

    def validate_fingerprint(self, value):
        value = value.strip().lower()
        if not FINGERPRINT_RE.match(value):
            raise serializers.ValidationError("Expected a SHA-256 hash as 64 hex characters.")
        return value


class CoverUploadSerializer(serializers.Serializer):
    image = serializers.FileField()
