import uuid

from django.db import transaction
from django.utils import timezone
from rest_framework import status

from apps.common.exceptions import ApiError
from apps.library.services import delete_all_for as delete_library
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
        "books": [_export_book(item) for item in user.library_items.select_related("position").order_by("created_at")],
    }


def _iso(value):
    return value.isoformat() if value else None


def _export_book(item) -> dict:
    position = getattr(item, "position", None)
    return {
        "title": item.title,
        "subtitle": item.subtitle,
        "authors": item.authors,
        "publisher": item.publisher,
        "publish_date": _iso(item.publish_date),
        "publish_year": item.publish_year,
        "edition": item.edition,
        "isbn": item.isbn,
        "language": item.language,
        "description": item.description,
        "tags": item.tags,
        "shelf": item.shelf,
        "rating": item.rating,
        "notes": item.notes,
        "file_format": item.file_format,
        "fingerprint": item.fingerprint,
        "added_at": _iso(item.created_at),
        "finished_at": _iso(item.finished_at),
        "position": {"locator": position.locator, "percent": str(position.percent), "updated_at": _iso(position.updated_at)}
        if position
        else None,
        "sessions": [
            {
                "started_at": _iso(s.started_at),
                "ended_at": _iso(s.ended_at),
                "start_percent": str(s.start_percent),
                "end_percent": str(s.end_percent),
                "active_seconds": s.active_seconds,
                "pages_read": s.pages_read,
            }
            for s in item.sessions.order_by("started_at")
        ],
        "bookmarks": [{"locator": b.locator, "percent": str(b.percent), "label": b.label} for b in item.bookmarks.all()],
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
        delete_library(user)
        user.email = f"deleted-{uuid.uuid4().hex}@deleted.invalid"
        user.username = None
        user.display_name = ""
        user.phone = None
        user.yearly_goal = None
        user.is_active = False
        user.set_unusable_password()
        user.save()
