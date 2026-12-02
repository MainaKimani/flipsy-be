import logging
from datetime import datetime

from celery import shared_task
from django.utils import timezone

from .email import deliver

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=30,
    retry_backoff_max=600,
    max_retries=3,
)
def send_email_task(self, name: str, to: str, context: dict, expires_at: str | None = None):
    if expires_at and datetime.fromisoformat(expires_at) <= timezone.now():
        logger.warning("Dropped %r email: it expired before it could be sent", name)
        return
    deliver(name, to, context)
