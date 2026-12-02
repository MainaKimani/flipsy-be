from rest_framework import serializers

from .models import Bookmark, ReadingPosition, ReadingSession

percent_field = dict(max_digits=5, decimal_places=2, min_value=0, max_value=100)


class PositionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReadingPosition
        fields = ("locator", "percent", "page", "updated_at")


class PositionWriteSerializer(serializers.Serializer):
    locator = serializers.CharField(max_length=2000, help_text='EPUB CFI, or "page:N" for PDF.')
    percent = serializers.DecimalField(**percent_field)
    page = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    updated_at = serializers.DateTimeField(
        required=False, help_text="When the reader got here (defaults to now). An older save than the stored one is ignored."
    )


class PositionResponseSerializer(PositionSerializer):
    furthest_locator = serializers.SerializerMethodField(
        help_text="Set when this position is more than 2% behind the furthest point reached: offer to jump there."
    )
    furthest_percent = serializers.SerializerMethodField()
    finished = serializers.SerializerMethodField(help_text="True on the save that finished the book: show the finish screen.")

    class Meta(PositionSerializer.Meta):
        fields = (*PositionSerializer.Meta.fields, "furthest_locator", "furthest_percent", "finished")

    def get_furthest_locator(self, position) -> str | None:
        return position.furthest_locator if self.context.get("behind") else None

    def get_furthest_percent(self, position) -> str | None:
        return f"{position.furthest_percent:.2f}" if self.context.get("behind") else None

    def get_finished(self, position) -> bool:
        return bool(self.context.get("finished_now"))


class SessionSerializer(serializers.ModelSerializer):
    book_id = serializers.UUIDField(source="library_item_id", read_only=True)

    class Meta:
        model = ReadingSession
        fields = (
            "client_session_id", "book_id", "started_at", "ended_at", "start_percent", "end_percent",
            "active_seconds", "pages_read",
        )


class SessionStartSerializer(serializers.Serializer):
    client_session_id = serializers.UUIDField()
    book_id = serializers.UUIDField()
    start_percent = serializers.DecimalField(**percent_field)
    started_at = serializers.DateTimeField(required=False)


class SessionUpdateSerializer(serializers.Serializer):
    active_seconds = serializers.IntegerField(min_value=0, required=False, help_text="Active reading time so far.")
    end_percent = serializers.DecimalField(required=False, **percent_field)
    ended = serializers.BooleanField(default=False, help_text="True when the reader closes.")


class SessionUpdateResponseSerializer(serializers.Serializer):
    session = SessionSerializer(allow_null=True)
    discarded = serializers.BooleanField(help_text="True when the ended session was too short to count and was dropped.")


class BookmarkSerializer(serializers.ModelSerializer):
    percent = serializers.DecimalField(**percent_field)

    class Meta:
        model = Bookmark
        fields = ("id", "locator", "percent", "label", "created_at")
        read_only_fields = ("id", "created_at")
