"""One error shape for every API response:

    {"error": {"code": "otp_expired", "message": "...", "fields": {}}}

`code` is stable and machine-readable (clients branch on it), `message` is
safe to show the user, and `fields` holds per-field validation messages.
Some errors add keys inside "error", e.g. `retry_after` (seconds) on 429s.
"""
from rest_framework import status
from rest_framework.exceptions import APIException, Throttled, ValidationError
from rest_framework.views import exception_handler as drf_exception_handler


class ApiError(APIException):
    """An error a service or view raises on purpose, with its own code.

    `extra` is merged into the "error" object (e.g. retry_after, attempts_left).
    """

    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, code: str, message: str, *, status_code: int | None = None, **extra):
        super().__init__(detail=message, code=code)
        if status_code is not None:
            self.status_code = status_code
        self.code = code
        self.message = message
        self.extra = extra


def _message_and_code(data, default_code):
    """Pull (message, code) out of DRF's response data for a non-validation error."""
    if isinstance(data, dict):
        detail = data.get("detail", "")
        code = data.get("code") or getattr(detail, "code", None) or default_code
        return str(detail), str(code)
    return str(data), default_code


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None:
        return None  # unexpected error: Django's 500 handling (and Sentry) take it

    if isinstance(exc, ApiError):
        error = {"code": exc.code, "message": exc.message, "fields": {}, **exc.extra}
    elif isinstance(exc, ValidationError):
        data = response.data
        fields = data if isinstance(data, dict) else {"non_field_errors": data}
        error = {"code": "invalid", "message": "Some of the details aren't valid.", "fields": fields}
    else:
        message, code = _message_and_code(response.data, getattr(exc, "default_code", "error"))
        error = {"code": code, "message": message, "fields": {}}
        if isinstance(exc, Throttled) and exc.wait is not None:
            error["retry_after"] = int(exc.wait)

    response.data = {"error": error}
    return response
