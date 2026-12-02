"""Transactional email: one entry point for every message the backend sends.

Each email is a folder under templates/emails/<name>/ holding subject.txt,
body.txt and body.html (the HTML extends emails/base.html). send_email()
queues a Celery task that renders all three and sends a multipart message,
so mail clients that block HTML still get readable text.

The task is queued only after the surrounding database transaction commits,
so a rolled-back sign-in never sends anything. A failed send is retried by
Celery with backoff (see tasks.py); an email with `valid_for` (a sign-in
code) is dropped once it would arrive too late to be useful.
"""
from datetime import timedelta
from email.utils import parseaddr

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.mail.message import make_msgid
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone


def render_email(name: str, context: dict) -> tuple[str, str, str]:
    """Return (subject, text, html) for templates/emails/<name>/."""
    ctx = {"brand": settings.EMAIL_BRAND_NAME, "support_email": settings.SUPPORT_EMAIL, **context}
    # Subjects must be one line; templates end with a newline.
    subject = " ".join(render_to_string(f"emails/{name}/subject.txt", ctx).split())
    text = render_to_string(f"emails/{name}/body.txt", ctx).strip() + "\n"
    html = render_to_string(f"emails/{name}/body.html", ctx)
    return subject, text, html


def _message_id() -> str:
    """A Message-ID on the sender's own domain, not the server's host name.

    Django defaults to the machine's name, which spam filters read as a
    mismatch with the From domain.
    """
    domain = parseaddr(settings.DEFAULT_FROM_EMAIL)[1].rpartition("@")[2] or None
    return make_msgid(domain=domain)


def deliver(name: str, to: str, context: dict) -> None:
    """Render and send one email now. Raises if the provider refuses it."""
    subject, text, html = render_email(name, context)
    message = EmailMultiAlternatives(
        subject=subject,
        body=text,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[to],
        reply_to=[settings.SUPPORT_EMAIL],
        headers={"Message-ID": _message_id()},
    )
    message.attach_alternative(html, "text/html")
    message.send()


def send_email(name: str, to: str, context: dict | None = None, *, valid_for: timedelta | None = None) -> None:
    """Send templates/emails/<name>/ to `to` once the transaction commits.

    context must be JSON-serialisable (it travels through the task queue).
    valid_for: how long the email is useful (a code's lifetime); retries
    stop after that.
    """
    from .tasks import send_email_task

    expires_at = (timezone.now() + valid_for).isoformat() if valid_for else None
    context = dict(context or {})
    transaction.on_commit(lambda: send_email_task.delay(name, to, context, expires_at))
