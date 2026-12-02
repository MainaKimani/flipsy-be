from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone

from apps.common.models import BaseModel


class UserManager(BaseUserManager):
    """Email is the identifier. Readers never have a password: they sign in
    with an emailed code or Google. Only admin accounts (createsuperuser) get
    one, for the Django admin."""

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("An email address is required")
        user = self.model(email=normalize_email(email), **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if not password:
            raise ValueError("Admin accounts need a password")
        return self.create_user(email, password, **extra_fields)


def normalize_email(email: str) -> str:
    """Emails are matched case-insensitively, so they are stored lower case."""
    return email.strip().lower()


class User(BaseModel, AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True)
    # Chosen after the first sign-in; friends find each other by it. Stored
    # lower case (see ProfileSerializer), so uniqueness ignores case.
    username = models.CharField(max_length=30, unique=True, null=True, blank=True)
    display_name = models.CharField(max_length=60, blank=True)
    # Optional; unique when set (friends can invite by phone).
    phone = models.CharField(max_length=20, unique=True, null=True, blank=True)
    # Storage key of the avatar image, never a URL.
    avatar_key = models.CharField(max_length=255, blank=True)
    # Books to finish this year; null means no goal set.
    yearly_goal = models.PositiveSmallIntegerField(null=True, blank=True)
    # IANA name. Streaks, daily goals and reminders use the user's local day.
    timezone = models.CharField(max_length=64, default="Africa/Nairobi")

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = []

    def __str__(self):
        return self.email


class OtpCode(BaseModel):
    """A 6-digit sign-in code emailed to an address, which may not have an
    account yet (a correct code creates one).

    The code itself is never stored, only an HMAC of it. A code is live while
    it is unused, not superseded by a newer one, unexpired and under the
    attempt limit (see accounts/otp.py). Rows are kept as a record and to
    count requests per address.
    """

    email = models.EmailField()
    code_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)
    superseded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["email", "expires_at"]), models.Index(fields=["email", "-created_at"])]

    def __str__(self):
        return f"{self.email} at {self.created_at:%Y-%m-%d %H:%M}"


class Device(BaseModel):
    """One signed-in device: an app install or a browser on the portal.

    Every sign-in creates one, and its id goes into the tokens as "sid", so a
    token is accepted only while its device is signed in (see
    accounts/authentication.py). Signing out ends it, which also ends every
    token issued to it. A device unused for DEVICE_IDLE_DAYS stops counting.
    """

    class Platform(models.TextChoices):
        ANDROID = "android", "Android"
        IOS = "ios", "iOS"
        WEB = "web", "Web"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="devices")
    platform = models.CharField(max_length=10, choices=Platform.choices)
    name = models.CharField(max_length=100, blank=True)
    app_version = models.CharField(max_length=20, blank=True)
    # FCM token for push notifications; one device row owns a token at a time.
    push_token = models.CharField(max_length=255, unique=True, null=True, blank=True)
    last_seen_at = models.DateTimeField(default=timezone.now)
    signed_out_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-last_seen_at",)
        indexes = [models.Index(fields=("user", "signed_out_at"))]

    def __str__(self):
        return f"{self.name or self.platform} ({self.user})"
