from rest_framework import status

from apps.common.exceptions import ApiError
from apps.notifications.email import send_email

from .models import User, normalize_email


def sign_in_user(email: str) -> tuple[User, bool]:
    """The account for an email address the caller has proven is the user's,
    created on first sign-in. Returns (user, created).

    Shared by the emailed-code and Google sign-ins. Call inside a transaction
    so the welcome email goes out only if the sign-in commits.
    """
    email = normalize_email(email)
    user = User.objects.filter(email=email).first()
    if user is None:
        user = User.objects.create_user(email=email)
        send_email("welcome", email, {"email": email})
        return user, True
    if not user.is_active:
        raise ApiError("account_disabled", "This account has been disabled.", status_code=status.HTTP_403_FORBIDDEN)
    return user, False
