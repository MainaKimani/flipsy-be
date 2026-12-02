"""JWT authentication tied to a signed-in device.

A token is accepted only while the Device named by its "sid" claim is signed
in and hasn't sat unused past DEVICE_IDLE_DAYS. Otherwise the answer is 401
with code "session_revoked": the clients drop their tokens and show sign-in.
"""
from drf_spectacular.contrib.rest_framework_simplejwt import SimpleJWTScheme
from rest_framework import exceptions
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.serializers import TokenRefreshSerializer

from . import devices
from .models import Device

REVOKED = {"detail": "This device was signed out. Sign in again.", "code": "session_revoked"}


def device_for(token, user=None) -> Device:
    """The signed-in device named by the token, or raise "session_revoked"."""
    sid = token.get("sid")
    device = None
    if sid:
        qs = Device.objects.filter(pk=sid)
        if user is not None:
            qs = qs.filter(user=user)
        device = qs.first()
    if device is None or not devices.is_active(device):
        raise exceptions.AuthenticationFailed(REVOKED)
    return device


class DeviceJWTAuthentication(JWTAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return None
        user, token = result
        devices.touch(device_for(token, user))
        return user, token


class DeviceTokenRefreshSerializer(TokenRefreshSerializer):
    """A refresh token works only while its device is still signed in."""

    def validate(self, attrs):
        device = device_for(self.token_class(attrs["refresh"]))
        data = super().validate(attrs)
        devices.touch(device)
        return data


class DeviceJWTScheme(SimpleJWTScheme):
    """Describes DeviceJWTAuthentication in the OpenAPI schema as bearer JWT."""

    target_class = DeviceJWTAuthentication
    name = "jwtAuth"
