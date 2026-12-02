from datetime import timedelta

from django.core import mail
from django.utils import timezone

from apps.notifications.tasks import send_email_task


def test_sends_multipart_email_from_templates():
    send_email_task("sign_in_code", "a@example.com", {"code": "123456", "minutes": 5})

    [message] = mail.outbox
    assert message.subject == "123456 is your Flipsy sign-in code"
    assert "123456" in message.body
    assert message.alternatives[0].mimetype == "text/html"
    assert message.extra_headers["Message-ID"].endswith("@flipsy.app>")


def test_drops_email_that_expired_before_sending():
    expired = (timezone.now() - timedelta(seconds=1)).isoformat()
    send_email_task("sign_in_code", "a@example.com", {"code": "123456", "minutes": 5}, expired)

    assert mail.outbox == []
