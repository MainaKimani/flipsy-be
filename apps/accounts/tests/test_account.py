import io

import pytest
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.devices import start_session, tokens_for
from apps.accounts.models import Device, OtpCode, User

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def private_storage(settings, tmp_path):
    settings.STORAGES = {
        **settings.STORAGES,
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage", "OPTIONS": {"location": str(tmp_path)}},
    }


def signed_in(email="amani@example.com", **user_fields):
    user = User.objects.create_user(email=email, **user_fields)
    request = type("R", (), {"headers": {"X-App-Platform": "android"}, "data": {}})()
    device = start_session(user, request)
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens_for(user, device)['access']}")
    return api, user, device


def png(size=(800, 600), fmt="PNG"):
    out = io.BytesIO()
    Image.new("RGB", size, "purple").save(out, fmt)
    return SimpleUploadedFile("me.png", out.getvalue(), content_type="image/png")


# --- Avatar ---


def test_avatar_upload_is_resized_jpeg_and_served():
    api, user, _ = signed_in()

    res = api.post("/api/v1/me/avatar", {"image": png()}, format="multipart")
    assert res.status_code == 200
    user.refresh_from_db()
    assert res.data["avatar_url"] == f"/api/v1/users/{user.pk}/avatar"
    with default_storage.open(user.avatar_key) as f:
        stored = Image.open(f)
        assert (stored.format, max(stored.size)) == ("JPEG", 512)

    other, _, _ = signed_in("wanjiku@example.com")
    res = other.get(res.data["avatar_url"])
    assert res.status_code == 200
    assert res["Content-Type"] == "image/jpeg"


def test_new_avatar_replaces_old_file():
    api, user, _ = signed_in()
    api.post("/api/v1/me/avatar", {"image": png()}, format="multipart")
    user.refresh_from_db()
    first = user.avatar_key

    api.post("/api/v1/me/avatar", {"image": png()}, format="multipart")
    user.refresh_from_db()
    assert user.avatar_key != first
    assert not default_storage.exists(first)


def test_avatar_rejects_non_images_and_large_files(settings):
    api, _, _ = signed_in()
    junk = SimpleUploadedFile("me.png", b"not an image", content_type="image/png")
    res = api.post("/api/v1/me/avatar", {"image": junk}, format="multipart")
    assert res.data["error"]["code"] == "avatar_invalid"

    settings.AVATAR_MAX_MB = 0
    res = api.post("/api/v1/me/avatar", {"image": png()}, format="multipart")
    assert res.status_code == 413
    assert res.data["error"]["code"] == "avatar_too_large"


def test_avatar_delete():
    api, user, _ = signed_in()
    api.post("/api/v1/me/avatar", {"image": png()}, format="multipart")
    user.refresh_from_db()
    key = user.avatar_key

    assert api.delete("/api/v1/me/avatar").status_code == 204
    assert not default_storage.exists(key)
    assert api.get(f"/api/v1/users/{user.pk}/avatar").status_code == 404


# --- Push tokens ---


def test_push_token_moves_to_the_device_that_registers_it():
    api, user, device = signed_in()
    old = Device.objects.create(user=user, platform="android", push_token="fcm-1")

    assert api.post("/api/v1/me/devices", {"push_token": "fcm-1"}, format="json").status_code == 204
    device.refresh_from_db()
    old.refresh_from_db()
    assert (device.push_token, old.push_token) == ("fcm-1", None)

    assert api.delete("/api/v1/me/devices").status_code == 204
    device.refresh_from_db()
    assert device.push_token is None


# --- Export and deletion ---


def test_export_contains_profile_and_devices():
    api, _, _ = signed_in(display_name="Amani", yearly_goal=24)

    res = api.get("/api/v1/me/export")
    assert res.status_code == 200
    assert res.data["profile"]["email"] == "amani@example.com"
    assert res.data["profile"]["yearly_goal"] == 24
    assert [d["platform"] for d in res.data["devices"]] == ["android"]


def test_delete_requires_typing_own_email():
    api, user, _ = signed_in()
    res = api.delete("/api/v1/me", {"email": "someone@else.com"}, format="json")
    assert res.status_code == 400
    user.refresh_from_db()
    assert user.is_active


def test_delete_erases_details_signs_out_and_frees_email():
    api, user, device = signed_in(username="amani", display_name="Amani", phone="+254712345678")
    api.post("/api/v1/me/avatar", {"image": png()}, format="multipart")
    Device.objects.filter(pk=device.pk).update(push_token="fcm-1")
    OtpCode.objects.create(email="amani@example.com", code_hash="x", expires_at=device.created_at)
    user.refresh_from_db()
    avatar_key = user.avatar_key

    assert api.delete("/api/v1/me", {"email": "Amani@example.com"}, format="json").status_code == 204

    user.refresh_from_db()
    device.refresh_from_db()
    assert not user.is_active
    assert user.email.endswith("@deleted.invalid")
    assert (user.username, user.display_name, user.phone, user.avatar_key) == (None, "", None, "")
    assert not default_storage.exists(avatar_key)
    assert device.signed_out_at is not None and device.push_token is None
    assert not OtpCode.objects.exists()
    assert api.get("/api/v1/me").status_code == 401
    # The address is free for a new account.
    User.objects.create_user(email="amani@example.com")
