from celery import shared_task

from . import services


@shared_task
def close_stale_sessions():
    """Every 5 minutes (Celery Beat): end sessions whose heartbeats stopped."""
    return services.close_stale_sessions()
