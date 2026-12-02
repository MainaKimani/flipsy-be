import re
from datetime import timedelta
from unittest import mock

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Device, OtpCode, User

# transaction=True so on_commit callbacks (the emails) really run.
pytestmark = pytest.mark.django_db(transaction=True)

EMAIL = "Amani@Example.com"


@pytest.fixture
def api():
    return APIClient()


def request_code(api, email=EMAIL):
    return api.post("/api/v1/auth/otp/request", {"email": email}, format="json")


def last_code():
    return re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)


def sign_in(api, email=EMAIL, **meta):
    assert request_code(api, email).status_code == 202
    return api.post("/api/v1/auth/otp/verify", {"email": email, "code": last_code()}, format="json", **meta)


def bearer(api, access):
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    return api


# --- Emailed code ---


def test_first_code_sign_in_creates_account_and_sends_welcome(api):
    res = sign_in(api)

    assert res.status_code == 201
    assert res.data["created"] is True
    assert res.data["user"]["email"] == "amani@example.com"
    assert set(res.data["tokens"]) == {"access", "refresh"}
    assert [m.subject for m in mail.outbox] == [mail.outbox[0].subject, "Welcome to Flipsy"]
    assert "sign-in code" in mail.outbox[0].subject
    user = User.objects.get()
    assert not user.has_usable_password()
    assert user.timezone == "Africa/Nairobi"


def test_second_sign_in_returns_same_account(api):
    first = sign_in(api)
    second = sign_in(api, email="amani@example.com")

    assert second.status_code == 200
    assert second.data["created"] is False
    assert second.data["user"]["id"] == first.data["user"]["id"]
    assert User.objects.count() == 1


def test_code_is_stored_hashed(api):
    request_code(api)
    row = OtpCode.objects.get()
    assert last_code() not in row.code_hash


def test_wrong_code_counts_down_then_locks(api):
    request_code(api)
    good = last_code()
    bad = "000000" if good != "000000" else "111111"

    for left in (4, 3, 2, 1):
        res = api.post("/api/v1/auth/otp/verify", {"email": EMAIL, "code": bad}, format="json")
        assert res.status_code == 400
        assert res.data["error"]["code"] == "otp_wrong_code"
        assert res.data["error"]["attempts_left"] == left

    res = api.post("/api/v1/auth/otp/verify", {"email": EMAIL, "code": bad}, format="json")
    assert res.data["error"]["code"] == "otp_too_many_attempts"
    res = api.post("/api/v1/auth/otp/verify", {"email": EMAIL, "code": good}, format="json")
    assert res.data["error"]["code"] == "otp_too_many_attempts"


def test_expired_code_is_refused(api):
    request_code(api)
    code = last_code()
    OtpCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))

    res = api.post("/api/v1/auth/otp/verify", {"email": EMAIL, "code": code}, format="json")
    assert res.data["error"]["code"] == "otp_expired"


def test_new_code_cancels_the_old_one(api):
    request_code(api)
    old = last_code()
    request_code(api)
    new = last_code()

    if old != new:
        res = api.post("/api/v1/auth/otp/verify", {"email": EMAIL, "code": old}, format="json")
        assert res.data["error"]["code"] == "otp_wrong_code"
    res = api.post("/api/v1/auth/otp/verify", {"email": EMAIL, "code": new}, format="json")
    assert res.status_code == 201


def test_code_can_be_used_once(api):
    request_code(api)
    code = last_code()
    assert api.post("/api/v1/auth/otp/verify", {"email": EMAIL, "code": code}, format="json").status_code == 201

    res = api.post("/api/v1/auth/otp/verify", {"email": EMAIL, "code": code}, format="json")
    assert res.data["error"]["code"] == "otp_not_found"


def test_codes_per_address_are_limited(api):
    for _ in range(3):
        assert request_code(api).status_code == 202

    res = request_code(api)
    assert res.status_code == 429
    assert res.data["error"]["code"] == "otp_too_many_requests"
    assert 0 < res.data["error"]["retry_after"] <= 600
    assert len(mail.outbox) == 3


def test_disabled_account_cannot_sign_in(api):
    User.objects.create_user(email="amani@example.com", is_active=False)
    request_code(api)
    res = api.post("/api/v1/auth/otp/verify", {"email": EMAIL, "code": last_code()}, format="json")
    assert res.status_code == 403
    assert res.data["error"]["code"] == "account_disabled"


def test_validation_errors_use_the_error_shape(api):
    res = request_code(api, email="not-an-email")
    assert res.status_code == 400
    assert res.data["error"]["code"] == "invalid"
    assert "email" in res.data["error"]["fields"]


# --- Google ---


def _google(claims=None, error=None):
    target = "apps.accounts.google.id_token.verify_oauth2_token"
    if error:
        return mock.patch(target, side_effect=error)
    return mock.patch(target, return_value=claims)


def test_google_sign_in_creates_account(api):
    with _google({"email": "Wanjiku@gmail.com", "email_verified": True}) as verify:
        res = api.post("/api/v1/auth/google", {"id_token": "t"}, format="json")

    assert res.status_code == 201
    assert res.data["user"]["email"] == "wanjiku@gmail.com"
    assert verify.call_args.kwargs["audience"] == ["test-web-client.apps.googleusercontent.com"]


def test_google_links_to_existing_code_account(api):
    first = sign_in(api, email="wanjiku@gmail.com")
    with _google({"email": "wanjiku@gmail.com", "email_verified": True}):
        res = api.post("/api/v1/auth/google", {"id_token": "t"}, format="json")

    assert res.status_code == 200
    assert res.data["user"]["id"] == first.data["user"]["id"]


def test_google_unverified_email_is_refused(api):
    with _google({"email": "x@gmail.com", "email_verified": False}):
        res = api.post("/api/v1/auth/google", {"id_token": "t"}, format="json")
    assert res.status_code == 401
    assert res.data["error"]["code"] == "google_email_unverified"
    assert not User.objects.exists()


def test_google_bad_token_is_refused(api):
    with _google(error=ValueError("bad signature")):
        res = api.post("/api/v1/auth/google", {"id_token": "t"}, format="json")
    assert res.status_code == 401
    assert res.data["error"]["code"] == "google_token_invalid"


# --- Tokens and devices ---


def test_app_sign_in_records_the_device(api):
    sign_in(api, HTTP_X_APP_PLATFORM="android", HTTP_X_APP_VERSION="1.0.0")
    device = Device.objects.get()
    assert (device.platform, device.name, device.app_version) == ("android", "Android", "1.0.0")


def test_portal_sign_in_is_a_web_device(api):
    sign_in(api, HTTP_USER_AGENT="Mozilla/5.0 (Windows NT 10.0) Chrome/130.0")
    device = Device.objects.get()
    assert (device.platform, device.name) == ("web", "Chrome on Windows")


def test_refresh_rotates_and_old_refresh_stops_working(api):
    tokens = sign_in(api).data["tokens"]

    res = api.post("/api/v1/auth/refresh", {"refresh": tokens["refresh"]}, format="json")
    assert res.status_code == 200
    assert res.data["refresh"] != tokens["refresh"]
    assert bearer(APIClient(), res.data["access"]).get("/api/v1/me").status_code == 200

    again = api.post("/api/v1/auth/refresh", {"refresh": tokens["refresh"]}, format="json")
    assert again.status_code == 401


def test_logout_ends_every_token_of_that_device_only(api):
    phone = sign_in(api).data["tokens"]
    laptop = sign_in(api).data["tokens"]

    assert bearer(APIClient(), phone["access"]).post("/api/v1/auth/logout").status_code == 204

    res = bearer(APIClient(), phone["access"]).get("/api/v1/me")
    assert res.status_code == 401
    assert res.data["error"]["code"] == "session_revoked"
    res = APIClient().post("/api/v1/auth/refresh", {"refresh": phone["refresh"]}, format="json")
    assert res.status_code == 401
    assert res.data["error"]["code"] == "session_revoked"
    assert bearer(APIClient(), laptop["access"]).get("/api/v1/me").status_code == 200


def test_idle_device_is_signed_out(api):
    tokens = sign_in(api).data["tokens"]
    Device.objects.update(last_seen_at=timezone.now() - timedelta(days=31))

    res = bearer(api, tokens["access"]).get("/api/v1/me")
    assert res.data["error"]["code"] == "session_revoked"


def test_me_requires_sign_in(api):
    res = api.get("/api/v1/me")
    assert res.status_code == 401
    assert res.data["error"]["code"] == "not_authenticated"


# --- Profile ---


def test_profile_update(api):
    bearer(api, sign_in(api).data["tokens"]["access"])

    res = api.patch(
        "/api/v1/me",
        {"username": "Amani.Reads", "display_name": "Amani", "yearly_goal": 24, "timezone": "Europe/London", "email": "x@y.z"},
        format="json",
    )
    assert res.status_code == 200
    assert res.data["username"] == "amani.reads"
    assert res.data["yearly_goal"] == 24
    assert res.data["email"] == "amani@example.com"


def test_profile_rejects_taken_username_and_bad_values(api):
    User.objects.create_user(email="other@example.com", username="taken")
    bearer(api, sign_in(api).data["tokens"]["access"])

    res = api.patch("/api/v1/me", {"username": "TAKEN", "timezone": "Mars/Base", "phone": "abc"}, format="json")
    assert res.status_code == 400
    assert set(res.data["error"]["fields"]) == {"username", "timezone", "phone"}


def test_health(api):
    res = api.get("/api/v1/health")
    assert res.status_code == 200
    assert res.data == {"status": "ok"}
