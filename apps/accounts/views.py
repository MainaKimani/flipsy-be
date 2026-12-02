from django.db import transaction
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenRefreshView

from . import devices, google, otp
from .authentication import DeviceTokenRefreshSerializer
from .models import Device
from .serializers import (
    GoogleSignInSerializer,
    OtpRequestSerializer,
    OtpVerifySerializer,
    ProfileSerializer,
    SignInResponseSerializer,
)
from .services import sign_in_user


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
