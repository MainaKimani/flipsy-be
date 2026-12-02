from django.core.files.storage import default_storage
from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenRefreshView

from . import avatars, devices, google, otp
from apps.common.exceptions import ApiError

from .authentication import DeviceTokenRefreshSerializer
from .models import Device, User
from .serializers import (
    AccountDeleteSerializer,
    AvatarUploadSerializer,
    GoogleSignInSerializer,
    OtpRequestSerializer,
    OtpVerifySerializer,
    ProfileSerializer,
    PushTokenSerializer,
    SignInResponseSerializer,
)
from .services import erase_account, export_data, sign_in_user


def _signed_in(request, user, created):
    device = devices.start_session(user, request)
    body = {"user": ProfileSerializer(user).data, "tokens": devices.tokens_for(user, device), "created": created}
    return Response(body, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class _PublicAuthView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


class OtpRequestView(_PublicAuthView):
    """Email a 6-digit sign-in code. The answer is the same whether or not the
    address has an account; a correct code creates one."""

    @extend_schema(
        request=OtpRequestSerializer,
        responses={202: inline_serializer("OtpRequested", {"detail": serializers.CharField()})},
    )
    def post(self, request):
        serializer = OtpRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        otp.request_code(serializer.validated_data["email"])
        return Response({"detail": "We've emailed you a code."}, status=status.HTTP_202_ACCEPTED)


class OtpVerifyView(_PublicAuthView):
    """Sign in (or sign up) with the emailed code."""

    @extend_schema(request=OtpVerifySerializer, responses={200: SignInResponseSerializer, 201: SignInResponseSerializer})
    def post(self, request):
        serializer = OtpVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, created = otp.verify_code(serializer.validated_data["email"], serializer.validated_data["code"])
        return _signed_in(request, user, created)


class GoogleSignInView(_PublicAuthView):
    """Sign in (or sign up) with a Google ID token from Google Sign-In."""

    @extend_schema(request=GoogleSignInSerializer, responses={200: SignInResponseSerializer, 201: SignInResponseSerializer})
    def post(self, request):
        serializer = GoogleSignInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = google.verified_email(serializer.validated_data["id_token"])
        with transaction.atomic():
            user, created = sign_in_user(email)
        return _signed_in(request, user, created)


class RefreshView(TokenRefreshView):
    """Swap a refresh token for a new access and refresh token. The old
    refresh token stops working."""

    serializer_class = DeviceTokenRefreshSerializer


class LogoutView(APIView):
    """Sign this device out: every token issued to it stops working."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        devices.sign_out(Device.objects.filter(pk=request.auth.get("sid"), user=request.user))
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ProfileSerializer)
    def get(self, request):
        return Response(ProfileSerializer(request.user).data)

    @extend_schema(request=ProfileSerializer, responses=ProfileSerializer)
    def patch(self, request):
        serializer = ProfileSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @extend_schema(request=AccountDeleteSerializer, responses={204: None})
    def delete(self, request):
        """Delete the account. The body repeats the account's email to confirm."""
        if request.user.is_superuser:
            raise ApiError("admin_account", "Admin accounts can't be deleted here.", status_code=status.HTTP_403_FORBIDDEN)
        AccountDeleteSerializer(data=request.data, context={"user": request.user}).is_valid(raise_exception=True)
        erase_account(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeExportView(APIView):
    """Everything stored about the signed-in user, as JSON."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: dict})
    def get(self, request):
        return Response(export_data(request.user))


class MeAvatarView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser]

    @extend_schema(request=AvatarUploadSerializer, responses=ProfileSerializer)
    def post(self, request):
        """Upload a profile picture (multipart field "image"). It is cropped to fit 512 px and stored as JPEG."""
        serializer = AvatarUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        avatars.save_avatar(request.user, serializer.validated_data["image"])
        return Response(ProfileSerializer(request.user).data)

    @extend_schema(request=None, responses={204: None})
    def delete(self, request):
        avatars.remove_avatar(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class UserAvatarView(APIView):
    """A user's profile picture, to any signed-in user."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={(200, "image/jpeg"): bytes})
    def get(self, request, pk):
        user = get_object_or_404(User, pk=pk, is_active=True)
        if not user.avatar_key or not default_storage.exists(user.avatar_key):
            raise NotFound("No avatar.")
        response = FileResponse(default_storage.open(user.avatar_key), content_type="image/jpeg")
        response["Cache-Control"] = "private, max-age=3600"
        return response


class MeDeviceView(APIView):
    """Push notifications for this device: register or remove its FCM token."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=PushTokenSerializer, responses={204: None})
    def post(self, request):
        serializer = PushTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token = serializer.validated_data["push_token"]
        with transaction.atomic():
            # A token belongs to one install; another row holding it (a
            # previous sign-in on this phone) gives it up.
            Device.objects.filter(push_token=token).exclude(pk=request.auth["sid"]).update(push_token=None)
            Device.objects.filter(pk=request.auth["sid"], user=request.user).update(push_token=token)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request=None, responses={204: None})
    def delete(self, request):
        Device.objects.filter(pk=request.auth["sid"], user=request.user).update(push_token=None)
        return Response(status=status.HTTP_204_NO_CONTENT)
