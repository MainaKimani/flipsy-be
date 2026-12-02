"""Helpers for tests across apps."""
import io

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APIClient


def signed_in(email="amani@example.com", platform="android", **user_fields):
    """(client, user, device) for a new user signed in on one device."""
    from apps.accounts.devices import start_session, tokens_for
    from apps.accounts.models import User

    user = User.objects.filter(email=email).first() or User.objects.create_user(email=email, **user_fields)
    request = type("Request", (), {"headers": {"X-App-Platform": platform}, "data": {}})()
    device = start_session(user, request)
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens_for(user, device)['access']}")
    return api, user, device


def image_upload(size=(800, 600), name="image.png"):
    out = io.BytesIO()
    Image.new("RGB", size, "purple").save(out, "PNG")
    return SimpleUploadedFile(name, out.getvalue(), content_type="image/png")
