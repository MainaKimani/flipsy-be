"""pytest: inline Celery, in-memory email and cache, fast hashing, quiet logs."""
from .base import *  # noqa: F401,F403

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
LOG_REQUESTS = False
GOOGLE_OAUTH_CLIENT_IDS = ["test-web-client.apps.googleusercontent.com"]
REST_FRAMEWORK = {**REST_FRAMEWORK, "DEFAULT_THROTTLE_RATES": {"auth": "1000/hour"}}  # noqa: F405
