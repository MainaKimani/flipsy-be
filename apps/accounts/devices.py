"""Signed-in devices: starting, checking and ending a device's session.

Each sign-in creates a Device and puts its id in the tokens ("sid"). The
mobile app sends X-App-Platform (android or ios) and X-App-Version headers
and may send device_name in the body; a request without an app platform is
the portal, named from its User-Agent ("Chrome on Windows").
"""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework_simplejwt.tokens import RefreshToken

from .models import Device

APP_PLATFORMS = {Device.Platform.ANDROID, Device.Platform.IOS}
# How often a device's last_seen_at is written while it's in use.
TOUCH_EVERY = timedelta(minutes=5)


def idle_cutoff(now=None):
    return (now or timezone.now()) - timedelta(days=settings.DEVICE_IDLE_DAYS)


def is_active(device, now=None) -> bool:
    return device.signed_out_at is None and device.last_seen_at > idle_cutoff(now)


def _browser_name(user_agent: str) -> str:
    ua = user_agent or ""
    browser = next(
        (name for key, name in (
            ("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"),
            ("Chrome/", "Chrome"), ("Safari/", "Safari"),
        ) if key in ua),
        "Browser",
    )
    system = next(
        (name for key, name in (
            ("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"),
            ("Windows", "Windows"), ("Mac OS", "Mac"), ("CrOS", "ChromeOS"), ("Linux", "Linux"),
        ) if key in ua),
        "",
    )
    return f"{browser} on {system}" if system else browser


def _clean(value, length):
    return str(value or "").strip()[:length]


def start_session(user, request) -> Device:
    platform = _clean(request.headers.get("X-App-Platform"), 10).lower()
    data = request.data if hasattr(request.data, "get") else {}
    if platform in APP_PLATFORMS:
        name = _clean(data.get("device_name"), 100) or Device.Platform(platform).label
    else:
        platform = Device.Platform.WEB
        name = _browser_name(request.headers.get("User-Agent", ""))[:100]
    return Device.objects.create(
        user=user,
        platform=platform,
        name=name,
        app_version=_clean(request.headers.get("X-App-Version"), 20),
    )


def tokens_for(user, device) -> dict:
    refresh = RefreshToken.for_user(user)
    # Access tokens made from this refresh token (and its rotations) carry it too.
    refresh["sid"] = str(device.pk)
    return {"refresh": str(refresh), "access": str(refresh.access_token)}


def touch(device, now=None):
    """Note that the device is in use, at most every TOUCH_EVERY."""
    now = now or timezone.now()
    if now - device.last_seen_at >= TOUCH_EVERY:
        Device.objects.filter(pk=device.pk).update(last_seen_at=now)
        device.last_seen_at = now


def sign_out(devices, now=None) -> int:
    """End the given devices' sessions (a queryset); returns how many were signed in."""
    return devices.filter(signed_out_at__isnull=True).update(signed_out_at=now or timezone.now())
