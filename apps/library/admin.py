from django.contrib import admin

from .models import LibraryItem


@admin.register(LibraryItem)
class LibraryItemAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "shelf", "file_format", "storage_mode", "last_opened_at", "created_at")
    list_filter = ("shelf", "file_format", "storage_mode")
    search_fields = ("title", "isbn", "user__email", "fingerprint")
    raw_id_fields = ("user",)
