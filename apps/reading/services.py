"""Reading progress: positions, sessions and finishing a book.

Rules (TRD "Reader engine and progress tracking"):
- The latest position wins, by when the client reached it. A position more
  than FURTHER_MARGIN behind the furthest point reached is still saved, and
  the answer carries the furthest point so the client can offer to jump.
- Sessions are created and updated by a client-made id, so resending from an
  offline outbox is safe. Active seconds only grow, and never beyond the
  time since the session started.
- A session that ends with under MIN_ACTIVE_SECONDS and no movement is
  discarded. One with no heartbeat for STALE_AFTER is ended by the server.
- Reading a book moves it to Reading; reaching 100% moves it to Finished.
"""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework import status

from apps.common.exceptions import ApiError
from apps.library.models import LibraryItem

from .models import ReadingPosition, ReadingSession

FURTHER_MARGIN = Decimal("2")
MIN_ACTIVE_SECONDS = 30
STALE_AFTER = timedelta(minutes=5)
# How far back a client may date a session or position (offline reading).
MAX_BACKDATE = timedelta(days=7)


def _clamp_time(value, now):
    if value is None:
        return now
    return max(min(value, now), now - MAX_BACKDATE)


def save_position(item: LibraryItem, *, locator: str, percent: Decimal, page=None, reached_at=None, device=None):
    """Record where the reader is. Returns (position, behind_furthest, finished_now)."""
    now = timezone.now()
    reached_at = _clamp_time(reached_at, now)
    with transaction.atomic():
        item = LibraryItem.objects.select_for_update().get(pk=item.pk)
        position = ReadingPosition.objects.filter(library_item=item).first()
        is_new = position is None
        if is_new:
            position = ReadingPosition(library_item=item, furthest_locator=locator, furthest_percent=percent)
        if is_new or reached_at >= position.updated_at:
            position.locator = locator
            position.percent = percent
            position.page = page
            position.device = device
            position.updated_at = reached_at
        if percent > position.furthest_percent:
            position.furthest_locator = locator
            position.furthest_percent = percent
        position.save()
        finished_now = _update_shelf(item, position.percent, reached_at, now)
    behind = position.percent < position.furthest_percent - FURTHER_MARGIN
    return position, behind, finished_now


def _update_shelf(item, percent, reached_at, now) -> bool:
    fields = []
    if item.last_opened_at is None or reached_at > item.last_opened_at:
        item.last_opened_at = reached_at
        fields.append("last_opened_at")
    finished_now = False
    if percent >= 100 and item.shelf != LibraryItem.Shelf.FINISHED:
        item.shelf = LibraryItem.Shelf.FINISHED
        item.finished_at = now
        fields += ["shelf", "finished_at"]
        finished_now = True
    elif percent > 0 and item.shelf in (LibraryItem.Shelf.WANT, LibraryItem.Shelf.ABANDONED):
        item.shelf = LibraryItem.Shelf.READING
        fields.append("shelf")
    if fields:
        item.save(update_fields=[*fields, "updated_at"])
    return finished_now


def start_session(user, item: LibraryItem, *, client_session_id, start_percent, started_at=None, device=None):
    """Open a session, or return the one already opened with this id.
    Returns (session, created)."""
    existing = ReadingSession.objects.filter(client_session_id=client_session_id).select_related("library_item").first()
    if existing:
        if existing.library_item.user_id != user.pk or existing.library_item_id != item.pk:
            raise ApiError(
                "session_conflict", "That session id is already in use.", status_code=status.HTTP_409_CONFLICT
            )
        return existing, False
    now = timezone.now()
    session = ReadingSession.objects.create(
        library_item=item,
        client_session_id=client_session_id,
        device=device,
        started_at=_clamp_time(started_at, now),
        last_heartbeat_at=now,
        start_percent=start_percent,
        end_percent=start_percent,
    )
    return session, True


def update_session(session: ReadingSession, *, active_seconds=None, end_percent=None, ended=False):
    """Apply a heartbeat, and end the session if asked. Returns the session,
    or None when ending discarded it as too short to count."""
    now = timezone.now()
    with transaction.atomic():
        session = ReadingSession.objects.select_for_update().select_related("library_item").get(pk=session.pk)
        if active_seconds is not None:
            wall = max(0, int((now - session.started_at).total_seconds()))
            session.active_seconds = min(max(session.active_seconds, active_seconds), wall)
        if end_percent is not None:
            session.end_percent = end_percent
        session.pages_read = _pages_read(session)
        session.last_heartbeat_at = now
        if ended and session.ended_at is None:
            session.ended_at = now
        if session.ended_at and _too_short(session):
            session.delete()
            return None
        session.save()
    return session


def close_stale_sessions(now=None) -> int:
    """End sessions whose heartbeats stopped (app killed, phone died).
    Each ends at its last heartbeat. Returns how many were closed."""
    now = now or timezone.now()
    closed = 0
    stale = ReadingSession.objects.filter(ended_at__isnull=True, last_heartbeat_at__lt=now - STALE_AFTER)
    for session in stale.select_related("library_item"):
        if _too_short(session):
            session.delete()
        else:
            session.ended_at = session.last_heartbeat_at
            session.save(update_fields=["ended_at", "updated_at"])
        closed += 1
    return closed


def _pages_read(session) -> int:
    pages = session.library_item.pages
    moved = max(Decimal("0"), session.end_percent - session.start_percent)
    return round(moved / 100 * pages) if pages else 0


def _too_short(session) -> bool:
    return session.active_seconds < MIN_ACTIVE_SECONDS and session.end_percent == session.start_percent
