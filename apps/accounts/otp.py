"""Sign-in with a 6-digit code emailed to the user.

request_code() emails a new code to any address, with or without an account
(so the answer never reveals whether an account exists). verify_code() checks
it and returns the user, creating the account on first sign-in: entering the
code proves the address is theirs.

Limits: a code lasts OTP_TTL_MINUTES and allows OTP_MAX_ATTEMPTS wrong
guesses; a new code cancels the previous one; at most OTP_MAX_PER_WINDOW codes
per address every OTP_WINDOW_MINUTES. Per-IP limits are DRF throttling on the
views.
"""
import hashlib
import hmac
import math
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework import status

from apps.common.exceptions import ApiError
from apps.notifications.email import send_email

from .models import OtpCode, User, normalize_email
from .services import sign_in_user


def _hash(code_id, email: str, code: str) -> str:
    key = settings.SECRET_KEY.encode()
    return hmac.new(key, f"{code_id}:{email}:{code}".encode(), hashlib.sha256).hexdigest()


def _live(email: str):
    return OtpCode.objects.filter(email=email, used_at__isnull=True, superseded_at__isnull=True)


def request_code(email: str, *, now=None) -> None:
    """Email a new sign-in code to `email`, replacing any code it already had."""
    now = now or timezone.now()
    email = normalize_email(email)

    window = timedelta(minutes=settings.OTP_WINDOW_MINUTES)
    recent = OtpCode.objects.filter(email=email, created_at__gte=now - window).order_by("created_at")
    if recent.count() >= settings.OTP_MAX_PER_WINDOW:
        retry = max(1, math.ceil((recent.first().created_at + window - now).total_seconds()))
        minutes = math.ceil(retry / 60)
        raise ApiError(
            "otp_too_many_requests",
            f"Too many codes sent. Try again in {minutes} minute{'s' if minutes != 1 else ''}.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            retry_after=retry,
        )

    code = f"{secrets.randbelow(1_000_000):06d}"
    ttl = timedelta(minutes=settings.OTP_TTL_MINUTES)
    with transaction.atomic():
        _live(email).update(superseded_at=now)
        row = OtpCode(email=email, expires_at=now + ttl)
        row.code_hash = _hash(row.id, email, code)
        row.save()
        send_email("sign_in_code", email, {"code": code, "minutes": settings.OTP_TTL_MINUTES}, valid_for=ttl)


def verify_code(email: str, code: str, *, now=None) -> tuple[User, bool]:
    """Accept the address's current code. Returns (user, created)."""
    now = now or timezone.now()
    email = normalize_email(email)
    code = (code or "").strip()
    if len(code) != 6 or not code.isdigit():
        raise ApiError("otp_invalid", "Enter the 6-digit code from your email.")

    # Decide the outcome inside the transaction but raise only after it
    # commits: raising inside would roll back the attempt count, and the
    # attempt limit would never be reached.
    failure = None
    with transaction.atomic():
        row = _live(email).select_for_update().first()
        limit = settings.OTP_MAX_ATTEMPTS
        if row is None:
            failure = ApiError("otp_not_found", "There's no code waiting for this email. Ask for a new one.")
        elif row.expires_at <= now:
            failure = ApiError("otp_expired", "That code has expired. Ask for a new one.")
        elif row.attempts >= limit:
            failure = ApiError("otp_too_many_attempts", "Too many wrong tries. Ask for a new code.")
        else:
            row.attempts += 1
            if not hmac.compare_digest(row.code_hash, _hash(row.id, email, code)):
                row.save(update_fields=["attempts", "updated_at"])
                left = limit - row.attempts
                if left <= 0:
                    failure = ApiError("otp_too_many_attempts", "Too many wrong tries. Ask for a new code.", attempts_left=0)
                else:
                    failure = ApiError(
                        "otp_wrong_code",
                        f"That code isn't right. {left} {'try' if left == 1 else 'tries'} left.",
                        attempts_left=left,
                    )
            else:
                row.used_at = now
                row.save(update_fields=["attempts", "used_at", "updated_at"])
                user, created = sign_in_user(email)
    if failure:
        raise failure
    return user, created

