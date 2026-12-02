import uuid

from django.db import transaction
from django.utils import timezone
from rest_framework import status

from apps.common.exceptions import ApiError
from apps.notifications.email import send_email

from . import avatars
from .models import Device, OtpCode, User, normalize_email


def sign_in_user(email: str) -> tuple[User, bool]:
    """The account for an email address the caller has proven is the user's,
    created on first sign-in. Returns (user, created).

    Shared by the emailed-code and Google sign-ins. Call inside a transaction
    so the welcome email goes out only if the sign-in commits.
    """
    email = normalize_email(email)
    user = User.objects.filter(email=email).first()
    if user is None:
        user = User.objects.create_user(email=email)
        send_email("welcome", email, {"email": email})
        return user, True
    if not user.is_active:
        raise ApiError("account_disabled", "This account has been disabled.", status_code=status.HTTP_403_FORBIDDEN)
    return user, False


def export_data(user) -> dict:
    """Everything stored about the user. Grows as each app adds its data;
    returned directly for now, emailed as a file once exports get large."""
    return {
        "exported_at": timezone.now().isoformat(),
        "profile": {
            "id": str(user.id),
            "email": user.email,
            "username": user.username,
            "display_name": user.display_name,
            "phone": user.phone,
            "yearly_goal": user.yearly_goal,
            "timezone": user.timezone,
            "has_avatar": bool(user.avatar_key),
            "created_at": user.created_at.isoformat(),
        },
        "devices": [
            {
                "platform": d.platform,
                "name": d.name,
                "app_version": d.app_version,
                "signed_in_at": d.created_at.isoformat(),
                "last_seen_at": d.last_seen_at.isoformat(),
                "signed_out_at": d.signed_out_at.isoformat() if d.signed_out_at else None,
            }
            for d in user.devices.order_by("created_at")
        ],
    }


def erase_account(user) -> None:
    """Delete the person, keep the row: their details and avatar are removed
    and the account can't sign in, but the row stays so later records that
    point at it (messages, track events) can show "deleted user" instead of
    vanishing. The email is freed, so the person can sign up again later.
    Each app that stores personal data adds its clean-up here."""
    with transaction.atomic():
        OtpCode.objects.filter(email=user.email).delete()
        Device.objects.filter(user=user).update(signed_out_at=timezone.now(), push_token=None)
        avatars.remove_avatar(user)
        user.email = f"deleted-{uuid.uuid4().hex}@deleted.invalid"
        user.username = None
        user.display_name = ""
        user.phone = None
        user.yearly_goal = None
        user.is_active = False
        user.set_unusable_password()
        user.save()
