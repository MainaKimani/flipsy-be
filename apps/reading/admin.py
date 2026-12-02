from django.contrib import admin

from .models import ReadingSession


@admin.register(ReadingSession)
class ReadingSessionAdmin(admin.ModelAdmin):
    list_display = ("library_item", "started_at", "ended_at", "active_seconds", "pages_read", "start_percent", "end_percent")
    raw_id_fields = ("library_item", "device")
    search_fields = ("library_item__title", "library_item__user__email")
