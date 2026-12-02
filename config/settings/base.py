"""Settings shared by every environment. Values come from environment variables
(or a .env file next to manage.py); see .env.example for the full list."""
from datetime import timedelta
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "corsheaders",
    "anymail",
    "apps.common",
    "apps.accounts",
    "apps.notifications",
    "apps.library",
    "apps.reading",
]

MIDDLEWARE = [
    # First, so its timing covers every other middleware too.
    "apps.common.request_log.RequestLogMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["ATOMIC_REQUESTS"] = False
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Redis when REDIS_URL is set (Compose and production). Without it, a
# per-process memory cache, which is enough for a single runserver.
REDIS_URL = env("REDIS_URL", default="")
if REDIS_URL:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

AUTH_USER_MODEL = "accounts.User"
# Largest image uploads accepted, in megabytes. Both are re-encoded and
# shrunk on the server (avatars to 512 px, covers to 600 px).
AVATAR_MAX_MB = 5
COVER_MAX_MB = 5

# Admin sign-in is the only place passwords are used; everyone else signs in
# with an emailed code or Google.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ("apps.accounts.authentication.DeviceJWTAuthentication",),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.common.exceptions.exception_handler",
    "DEFAULT_THROTTLE_RATES": {
        # Per client IP, on top of the per-email limits in accounts/otp.py.
        "auth": env("THROTTLE_AUTH", default="20/hour"),
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=env.int("ACCESS_TOKEN_MINUTES", default=15)),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env.int("REFRESH_TOKEN_DAYS", default=30)),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": False,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Flipsy API",
    "DESCRIPTION": "Flipsy: Let's Read Together. REST API used by the web portal and the mobile app.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
}

# Browser origins allowed to call the API (the portal). Bearer tokens only,
# never cookies cross-origin, so credentials stay off.
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
CORS_ALLOW_CREDENTIALS = False
from corsheaders.defaults import default_headers  # noqa: E402

CORS_ALLOW_HEADERS = (*default_headers, "x-app-platform", "x-app-version")

# --- Sign-in ---
# Emailed codes (accounts/otp.py): 6 digits, valid OTP_TTL_MINUTES, at most
# OTP_MAX_ATTEMPTS wrong tries, OTP_MAX_PER_WINDOW codes per email address
# every OTP_WINDOW_MINUTES.
OTP_TTL_MINUTES = env.int("OTP_TTL_MINUTES", default=5)
OTP_MAX_ATTEMPTS = env.int("OTP_MAX_ATTEMPTS", default=5)
OTP_MAX_PER_WINDOW = env.int("OTP_MAX_PER_WINDOW", default=3)
OTP_WINDOW_MINUTES = env.int("OTP_WINDOW_MINUTES", default=10)
# OAuth client ids whose Google ID tokens we accept (web, Android, iOS).
GOOGLE_OAUTH_CLIENT_IDS = env.list("GOOGLE_OAUTH_CLIENT_IDS", default=[])
# A signed-in device unused this many days must sign in again.
DEVICE_IDLE_DAYS = env.int("DEVICE_IDLE_DAYS", default=30)

# --- Email ---
# EMAIL_PROVIDER picks an Anymail backend (e.g. "brevo", "resend") and
# EMAIL_API_KEY is that provider's key. With no provider, EMAIL_BACKEND is
# used as given; it defaults to printing emails to the console.
EMAIL_PROVIDER = env("EMAIL_PROVIDER", default="").strip().lower()
if EMAIL_PROVIDER:
    EMAIL_BACKEND = f"anymail.backends.{EMAIL_PROVIDER}.EmailBackend"
    ANYMAIL = {f"{EMAIL_PROVIDER.upper()}_API_KEY": env("EMAIL_API_KEY")}
else:
    EMAIL_BACKEND = env("EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")
# Placeholders until the domain is registered; production must set both
# (config/settings/prod.py has no defaults).
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="Flipsy <hello@flipsy.app>")
SERVER_EMAIL = DEFAULT_FROM_EMAIL
SUPPORT_EMAIL = env("SUPPORT_EMAIL", default="hello@flipsy.app")
EMAIL_BRAND_NAME = "Flipsy"
EMAIL_TIMEOUT = env.int("EMAIL_TIMEOUT", default=30)

# --- Celery ---
# Without a broker (no REDIS_URL) tasks run inline, so a bare runserver
# still sends email.
CELERY_BROKER_URL = REDIS_URL or None
CELERY_TASK_ALWAYS_EAGER = not REDIS_URL
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TIMEZONE = "UTC"
CELERY_BEAT_SCHEDULE = {
    "close-stale-reading-sessions": {"task": "apps.reading.tasks.close_stale_sessions", "schedule": 300.0},
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Private files (avatars now; covers and books later), outside any web root
# and addressed by storage key, never by URL. Moving to R2/S3 swaps the
# "default" backend; the keys stay the same.
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": env("STORAGE_ROOT", default="") or str(BASE_DIR / "storage" / "private")},
    },
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

ADMIN_URL = env("ADMIN_URL", default="admin/")

# Two lines per API request (start and done) with timings; see
# apps/common/request_log.py. A request at least SLOW_REQUEST_MS long is
# logged as a warning.
LOG_REQUESTS = env.bool("LOG_REQUESTS", default=True)
SLOW_REQUEST_MS = env.int("SLOW_REQUEST_MS", default=2000)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "timed": {
            "format": "%(asctime)s pid=%(process)d %(levelname)s %(name)s: %(message)s",
            "datefmt": "%Y-%m-%d %H:%M:%S",
        },
    },
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "timed"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {"flipsy.requests": {"level": "INFO"}},
}
