import uuid
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.common.testing import signed_in
from apps.library.models import LibraryItem
from apps.reading.models import ReadingSession
from apps.reading.services import close_stale_sessions

pytestmark = pytest.mark.django_db


@pytest.fixture
def reader():
    api, user, device = signed_in()
    book = LibraryItem.objects.create(
        user=user, title="Atomic Habits", file_format="epub", fingerprint="a" * 64, est_pages=300
    )
    return api, book


def put_position(api, book, percent, locator=None, **extra):
    body = {"locator": locator or f"epubcfi(/6/{int(float(percent))})", "percent": str(percent), **extra}
    return api.put(f"/api/v1/books/{book.pk}/position", body, format="json")


# --- Positions ---


def test_position_round_trip_and_shelf_moves_to_reading(reader):
    api, book = reader
    assert api.get(f"/api/v1/books/{book.pk}/position").status_code == 404

    res = put_position(api, book, 12.5, page=None)
    assert res.status_code == 200
    assert (res.data["percent"], res.data["furthest_locator"], res.data["finished"]) == ("12.50", None, False)

    assert api.get(f"/api/v1/books/{book.pk}/position").data["locator"] == "epubcfi(/6/12)"
    book.refresh_from_db()
    assert book.shelf == "reading"
    assert book.last_opened_at is not None


def test_going_back_more_than_two_percent_offers_the_furthest_point(reader):
    api, book = reader
    put_position(api, book, 60)

    res = put_position(api, book, 59)
    assert res.data["furthest_locator"] is None

    res = put_position(api, book, 20)
    assert res.data["percent"] == "20.00"
    assert (res.data["furthest_locator"], res.data["furthest_percent"]) == ("epubcfi(/6/60)", "60.00")


def test_older_save_does_not_overwrite_newer_position(reader):
    api, book = reader
    now = timezone.now()
    put_position(api, book, 50, updated_at=now.isoformat())

    res = put_position(api, book, 30, updated_at=(now - timedelta(minutes=10)).isoformat())
    assert res.data["percent"] == "50.00"


def test_future_timestamps_are_clamped(reader):
    api, book = reader
    put_position(api, book, 50, updated_at=(timezone.now() + timedelta(days=1)).isoformat())

    res = put_position(api, book, 51)
    assert res.data["percent"] == "51.00"


def test_reaching_the_end_finishes_the_book_once(reader):
    api, book = reader
    assert put_position(api, book, 100).data["finished"] is True
    book.refresh_from_db()
    assert (book.shelf, book.finished_at is not None) == ("finished", True)

    assert put_position(api, book, 100).data["finished"] is False


def test_position_is_private(reader):
    api, book = reader
    other, _, _ = signed_in("wanjiku@example.com")
    assert put_position(other, book, 10).status_code == 404
    assert other.get(f"/api/v1/books/{book.pk}/position").status_code == 404


def test_percent_must_be_0_to_100(reader):
    api, book = reader
    assert put_position(api, book, 101).status_code == 400


# --- Sessions ---


def start(api, book, sid=None, percent="10", **extra):
    body = {"client_session_id": str(sid or uuid.uuid4()), "book_id": str(book.pk), "start_percent": percent, **extra}
    return api.post("/api/v1/reading/sessions", body, format="json")


def patch(api, sid, **body):
    return api.patch(f"/api/v1/reading/sessions/{sid}", body, format="json")


def test_session_lifecycle_counts_pages_from_percent(reader):
    api, book = reader
    started = timezone.now() - timedelta(minutes=20)
    sid = start(api, book, started_at=started.isoformat()).data["client_session_id"]

    res = patch(api, sid, active_seconds=600, end_percent="15")
    assert res.data["session"]["active_seconds"] == 600
    assert res.data["session"]["pages_read"] == 15  # 5% of 300 estimated pages

    res = patch(api, sid, active_seconds=900, end_percent="20", ended=True)
    assert res.data["discarded"] is False
    assert res.data["session"]["ended_at"] is not None
    assert res.data["session"]["pages_read"] == 30


def test_start_is_idempotent(reader):
    api, book = reader
    sid = uuid.uuid4()
    assert start(api, book, sid).status_code == 201
    assert start(api, book, sid).status_code == 200
    assert ReadingSession.objects.count() == 1


def test_session_id_of_another_user_conflicts(reader):
    api, book = reader
    sid = uuid.uuid4()
    start(api, book, sid)

    other, other_user, _ = signed_in("wanjiku@example.com")
    other_book = LibraryItem.objects.create(user=other_user, title="X", file_format="pdf")
    res = start(other, other_book, sid)
    assert res.status_code == 409
    assert patch(other, sid, active_seconds=10).status_code == 404


def test_active_seconds_only_grow_and_never_exceed_wall_time(reader):
    api, book = reader
    sid = start(api, book, started_at=(timezone.now() - timedelta(minutes=2)).isoformat()).data["client_session_id"]

    assert patch(api, sid, active_seconds=100).data["session"]["active_seconds"] == 100
    assert patch(api, sid, active_seconds=50).data["session"]["active_seconds"] == 100
    assert patch(api, sid, active_seconds=10_000).data["session"]["active_seconds"] <= 121


def test_short_session_with_no_movement_is_discarded(reader):
    api, book = reader
    sid = start(api, book).data["client_session_id"]

    res = patch(api, sid, active_seconds=5, ended=True)
    assert res.data == {"session": None, "discarded": True}
    assert not ReadingSession.objects.exists()


def test_stale_sessions_are_closed_at_their_last_heartbeat(reader):
    api, book = reader
    long_ago = timezone.now() - timedelta(hours=1)
    kept = start(api, book, started_at=long_ago.isoformat()).data["client_session_id"]
    patch(api, kept, active_seconds=600, end_percent="20")
    dropped = start(api, book).data["client_session_id"]
    fresh = start(api, book).data["client_session_id"]
    ReadingSession.objects.exclude(client_session_id=fresh).update(last_heartbeat_at=long_ago + timedelta(minutes=10))

    assert close_stale_sessions() == 2

    kept_row = ReadingSession.objects.get(client_session_id=kept)
    assert kept_row.ended_at == long_ago + timedelta(minutes=10)
    assert not ReadingSession.objects.filter(client_session_id=dropped).exists()
    assert ReadingSession.objects.get(client_session_id=fresh).ended_at is None


# --- Bookmarks ---


def test_bookmarks(reader):
    api, book = reader
    url = f"/api/v1/books/{book.pk}/bookmarks"
    late = api.post(url, {"locator": "epubcfi(/6/80)", "percent": "80", "label": "Plateau"}, format="json")
    api.post(url, {"locator": "epubcfi(/6/10)", "percent": "10"}, format="json")

    assert late.status_code == 201
    assert [b["percent"] for b in api.get(url).data] == ["10.00", "80.00"]

    other, _, _ = signed_in("wanjiku@example.com")
    assert other.delete(f"{url}/{late.data['id']}").status_code == 404
    assert api.delete(f"{url}/{late.data['id']}").status_code == 204
    assert len(api.get(url).data) == 1


# --- Account ---


def test_export_and_erase_include_the_library(reader):
    api, book = reader
    put_position(api, book, 30)
    api.post(f"/api/v1/books/{book.pk}/bookmarks", {"locator": "x", "percent": "30"}, format="json")

    export = api.get("/api/v1/me/export").data
    assert export["books"][0]["title"] == "Atomic Habits"
    assert export["books"][0]["position"]["percent"] == "30.00"
    assert len(export["books"][0]["bookmarks"]) == 1

    assert api.delete("/api/v1/me", {"email": "amani@example.com"}, format="json").status_code == 204
    assert not LibraryItem.objects.exists()
