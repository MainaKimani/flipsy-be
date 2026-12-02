import re
from zoneinfo import available_timezones

from rest_framework import serializers

from .models import User

USERNAME_RE = re.compile(r"^[a-z0-9_.]{3,30}$")
PHONE_RE = re.compile(r"^\+?[0-9]{7,15}$")


class ProfileSerializer(serializers.ModelSerializer):
    """The signed-in user's own account. Email is read-only: changing it
    safely needs a code sent to the new address, which isn't built yet."""

    class Meta:
        model = User
        fields = ("id", "email", "username", "display_name", "phone", "yearly_goal", "timezone", "created_at")
        read_only_fields = ("id", "email", "created_at")
        extra_kwargs = {"yearly_goal": {"min_value": 1, "max_value": 1000}}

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
