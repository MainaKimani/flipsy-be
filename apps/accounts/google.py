"""Sign-in with Google: the client gets an ID token from Google Sign-In and
sends it here. We check its signature, audience (one of our OAuth client
ids) and expiry with google-auth, and accept only verified email addresses."""
from django.conf import settings
from google.auth.exceptions import GoogleAuthError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from rest_framework import status

from apps.common.exceptions import ApiError

_transport = google_requests.Request()


def verified_email(token: str) -> str:
    if not settings.GOOGLE_OAUTH_CLIENT_IDS:
        raise ApiError(
            "google_not_configured", "Google sign-in isn't available.", status_code=status.HTTP_503_SERVICE_UNAVAILABLE
        )
    try:
        claims = id_token.verify_oauth2_token(token, _transport, audience=settings.GOOGLE_OAUTH_CLIENT_IDS)
    except (ValueError, GoogleAuthError):
        raise ApiError("google_token_invalid", "Google sign-in didn't work. Try again.", status_code=status.HTTP_401_UNAUTHORIZED)
    if not claims.get("email") or not claims.get("email_verified"):
        raise ApiError(
            "google_email_unverified", "Your Google account's email isn't verified.", status_code=status.HTTP_401_UNAUTHORIZED
        )
    return claims["email"]
