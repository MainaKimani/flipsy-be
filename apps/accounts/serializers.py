import re
from zoneinfo import available_timezones

from django.urls import reverse
from rest_framework import serializers

from .models import User

USERNAME_RE = re.compile(r"^[a-z0-9_.]{3,30}$")
PHONE_RE = re.compile(r"^\+?[0-9]{7,15}$")


class ProfileSerializer(serializers.ModelSerializer):
    """The signed-in user's own account. Email is read-only: changing it
    safely needs a code sent to the new address, which isn't built yet."""

    class Meta:
        model = User
        fields = (
            "id", "email", "username", "display_name", "phone", "yearly_goal", "timezone", "avatar_url", "created_at",
        )
        read_only_fields = ("id", "email", "created_at")
        extra_kwargs = {"yearly_goal": {"min_value": 1, "max_value": 1000}}

    avatar_url = serializers.SerializerMethodField(help_text="Path of the avatar image, or null when there is none.")

    def get_avatar_url(self, user) -> str | None:
        return reverse("user-avatar", args=[user.pk]) if user.avatar_key else None

    def validate_username(self, value):
        if value in (None, ""):
            return None
        value = value.strip().lower()
        if not USERNAME_RE.match(value):
            raise serializers.ValidationError("Use 3 to 30 letters, numbers, dots or underscores.")
        if User.objects.filter(username=value).exclude(pk=self.instance.pk if self.instance else None).exists():
            raise serializers.ValidationError("That username is taken.")
        return value

    def validate_phone(self, value):
        if value in (None, ""):
            return None
        value = value.strip().replace(" ", "")
        if not PHONE_RE.match(value):
            raise serializers.ValidationError("Enter a phone number like +254712345678.")
        if User.objects.filter(phone=value).exclude(pk=self.instance.pk if self.instance else None).exists():
            raise serializers.ValidationError("That phone number is on another account.")
        return value

    def validate_timezone(self, value):
        if value not in available_timezones():
            raise serializers.ValidationError("Unknown time zone.")
        return value


class DeviceNameField(serializers.CharField):
    def __init__(self, **kwargs):
        super().__init__(required=False, allow_blank=True, max_length=100, help_text="App only: shown in the devices list.", **kwargs)


class OtpRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()


class OtpVerifySerializer(serializers.Serializer):
    email = serializers.EmailField()
    code = serializers.CharField(max_length=6)
    device_name = DeviceNameField()


class GoogleSignInSerializer(serializers.Serializer):
    id_token = serializers.CharField()
    device_name = DeviceNameField()


class TokensSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()


class SignInResponseSerializer(serializers.Serializer):
    user = ProfileSerializer()
    tokens = TokensSerializer()
    created = serializers.BooleanField(help_text="True when this sign-in created the account.")


class AccountDeleteSerializer(serializers.Serializer):
    email = serializers.EmailField(help_text="The account's own email, typed to confirm.")

    def validate_email(self, value):
        if value.strip().lower() != self.context["user"].email:
            raise serializers.ValidationError("Type your account's email to confirm.")
        return value


class AvatarUploadSerializer(serializers.Serializer):
    image = serializers.FileField()


class PushTokenSerializer(serializers.Serializer):
    push_token = serializers.CharField(max_length=255)
