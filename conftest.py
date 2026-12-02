import pytest


@pytest.fixture(autouse=True)
def private_storage(settings, tmp_path):
    """Stored files (avatars, covers) go to a temp folder per test."""
    settings.STORAGES = {
        **settings.STORAGES,
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage", "OPTIONS": {"location": str(tmp_path)}},
    }
