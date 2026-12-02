"""Log every API request as it starts and as it finishes.

Two lines per request, to the "flipsy.requests" logger:

    2026-12-02 10:40:02 pid=4120 INFO flipsy.requests: start 4120-7 GET /api/v1/me app=android/1.0.0
    2026-12-02 10:40:02 pid=4120 INFO flipsy.requests: done 4120-7 200 GET /api/v1/me in 41ms (db 6ms, 2 queries) user=<uuid>

The start line is there for requests that never finish. A request slower
than SLOW_REQUEST_MS is logged as a warning.

Only the path is logged, never the query string, headers or body, so tokens,
codes and emails stay out of the log. Users appear by id.
"""
import itertools
import logging
import os
import time

from django.conf import settings
from django.db import connection

logger = logging.getLogger("flipsy.requests")
_counter = itertools.count(1)


class _QueryTimer:
    def __init__(self):
        self.count = 0
        self.seconds = 0.0

    def __call__(self, execute, sql, params, many, context):
        started = time.monotonic()
        try:
            return execute(sql, params, many, context)
        finally:
            self.count += 1
            self.seconds += time.monotonic() - started


def _app(request):
    version = request.headers.get("X-App-Version", "").strip()
    platform = request.headers.get("X-App-Platform", "").strip().lower()
    if not (version or platform):
        return ""
    return f" app={platform or '?'}/{version or '?'}"[:60]


def _user(request):
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        return f" user={user.pk}"
    return ""


class RequestLogMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not settings.LOG_REQUESTS:
            return self.get_response(request)

        request_id = f"{os.getpid()}-{next(_counter)}"
        what = f"{request.method} {request.path}"[:200]
        logger.info("start %s %s%s", request_id, what, _app(request))

        timer = _QueryTimer()
        started = time.monotonic()
        try:
            with connection.execute_wrapper(timer):
                response = self.get_response(request)
        except Exception:
            elapsed = (time.monotonic() - started) * 1000
            logger.error("failed %s %s after %dms%s", request_id, what, elapsed, _user(request))
            raise

        elapsed = (time.monotonic() - started) * 1000
        slow = elapsed >= settings.SLOW_REQUEST_MS
        logger.log(
            logging.WARNING if slow else logging.INFO,
            "done %s %s %s in %dms (db %dms, %d queries)%s%s",
            request_id, response.status_code, what, elapsed,
            timer.seconds * 1000, timer.count, _user(request),
            " SLOW" if slow else "",
        )
        return response
