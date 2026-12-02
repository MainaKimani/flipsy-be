import hashlib

import pytest
from django.core.files.storage import default_storage

from apps.common.testing import image_upload, signed_in
from apps.library.models import LibraryItem

pytestmark = pytest.mark.django_db


def fp(name="atomic-habits.epub"):
    return hashlib.sha256(name.encode()).hexdigest()


def add_book(api, fingerprint=None, fmt="json", **fields):
    body = {
        "title": "Atomic Habits",
        "authors": ["James Clear"],
        "fingerprint": fingerprint or fp(),
        "file_format": "epub",
        "file_size": 2_400_000,
        "est_pages": 320,
        **fields,
    }
    return api.post("/api/v1/books/local", body, format=fmt)


def test_add_local_book():
    api, user, _ = signed_in()
    res = add_book(api, isbn="978-0-7352-1129-2", tags=["Habits", "habits", " self-help "])

    assert res.status_code == 201
    book = res.data
    assert (book["storage_mode"], book["shelf"], book["progress"]) == ("local", "want", "0.00")
    assert book["isbn"] == "9780735211292"
    assert book["tags"] == ["habits", "self-help"]
    assert book["cover_url"] is None
    assert LibraryItem.objects.get().user == user


def test_add_with_cover_in_multipart():
    api, _, _ = signed_in()
    res = add_book(api, fmt="multipart", cover=image_upload((1200, 1800)), authors=["James Clear", "Someone Else"])

    assert res.status_code == 201
    assert res.data["authors"] == ["James Clear", "Someone Else"]
    item = LibraryItem.objects.get()
    assert default_storage.exists(item.cover_key)
    assert api.get(res.data["cover_url"])["Content-Type"] == "image/jpeg"


def test_same_file_twice_returns_existing_book():
    api, _, _ = signed_in()
    first = add_book(api)
    again = add_book(api, title="Different title")

    assert again.status_code == 200
    assert again.data["id"] == first.data["id"]
    assert again.data["title"] == "Atomic Habits"
    assert LibraryItem.objects.count() == 1


def test_same_file_for_two_users_is_two_books():
    amani, _, _ = signed_in()
    wanjiku, _, _ = signed_in("wanjiku@example.com")
    assert add_book(amani).status_code == 201
    assert add_book(wanjiku).status_code == 201


def test_rejects_bad_file_facts():
    api, _, _ = signed_in()
    res = add_book(api, fingerprint="not-a-hash", file_format="docx", isbn="123")
    assert res.status_code == 400
    assert set(res.data["error"]["fields"]) == {"fingerprint", "file_format", "isbn"}


def test_match_finds_book_by_fingerprint_only_for_owner():
    amani, _, _ = signed_in()
    book = add_book(amani).data
    assert amani.get(f"/api/v1/books/match?fingerprint={fp().upper()}").data["id"] == book["id"]

    wanjiku, _, _ = signed_in("wanjiku@example.com")
    assert wanjiku.get(f"/api/v1/books/match?fingerprint={fp()}").status_code == 404
    assert amani.get("/api/v1/books/match?fingerprint=zzz").status_code == 400


def test_other_users_books_are_invisible():
    amani, _, _ = signed_in()
    book_id = add_book(amani).data["id"]
    wanjiku, _, _ = signed_in("wanjiku@example.com")

    assert wanjiku.get(f"/api/v1/books/{book_id}").status_code == 404
    assert wanjiku.patch(f"/api/v1/books/{book_id}", {"title": "x"}, format="json").status_code == 404
    assert wanjiku.delete(f"/api/v1/books/{book_id}").status_code == 404
    assert wanjiku.get(f"/api/v1/books/{book_id}/cover").status_code == 404
    assert wanjiku.get("/api/v1/books").data["results"] == []


def test_edit_details_and_shelf():
    api, _, _ = signed_in()
    book_id = add_book(api).data["id"]

    res = api.patch(
        f"/api/v1/books/{book_id}",
        {"title": "Atomic Habits", "subtitle": "Tiny changes", "shelf": "finished", "rating": 5,
         "publish_year": 2018, "fingerprint": fp("other")},
        format="json",
    )
    assert res.status_code == 200
    assert (res.data["subtitle"], res.data["shelf"], res.data["rating"]) == ("Tiny changes", "finished", 5)
    assert res.data["finished_at"] is not None
    assert res.data["fingerprint"] == fp()

    res = api.patch(f"/api/v1/books/{book_id}", {"shelf": "reading"}, format="json")
    assert res.data["finished_at"] is None
    assert api.patch(f"/api/v1/books/{book_id}", {"rating": 6, "title": " "}, format="json").status_code == 400


def test_replace_and_remove_cover():
    api, _, _ = signed_in()
    book_id = add_book(api, fmt="multipart", cover=image_upload()).data["id"]
    old_key = LibraryItem.objects.get().cover_key

    res = api.post(f"/api/v1/books/{book_id}/cover", {"image": image_upload()}, format="multipart")
    assert res.status_code == 200
    new_key = LibraryItem.objects.get().cover_key
    assert new_key != old_key and not default_storage.exists(old_key)

    assert api.delete(f"/api/v1/books/{book_id}/cover").status_code == 204
    assert not default_storage.exists(new_key)
    assert api.get(f"/api/v1/books/{book_id}/cover").status_code == 404


def test_delete_book_removes_cover():
    api, _, _ = signed_in()
    book_id = add_book(api, fmt="multipart", cover=image_upload()).data["id"]
    key = LibraryItem.objects.get().cover_key

    assert api.delete(f"/api/v1/books/{book_id}").status_code == 204
    assert not LibraryItem.objects.exists()
    assert not default_storage.exists(key)


def test_file_download_is_refused_for_local_books():
    api, _, _ = signed_in()
    book_id = add_book(api).data["id"]
    res = api.get(f"/api/v1/books/{book_id}/file")
    assert res.status_code == 409
    assert res.data["error"]["code"] == "storage_mode_local"


def test_list_filters_searches_and_sorts():
    api, _, _ = signed_in()
    a = add_book(api, fingerprint=fp("a"), title="Zen of Python", authors=["Tim Peters"]).data
    b = add_book(api, fingerprint=fp("b"), title="atomic habits", authors=["James Clear"]).data
    c = add_book(api, fingerprint=fp("c"), title="Deep Work", authors=["Cal Newport"], shelf="finished").data

    def titles(query):
        return [r["title"] for r in api.get(f"/api/v1/books?{query}").data["results"]]

    assert titles("sort=title") == ["atomic habits", "Deep Work", "Zen of Python"]
    assert titles("sort=author") == ["Deep Work", "atomic habits", "Zen of Python"]
    assert titles("sort=added") == ["Deep Work", "atomic habits", "Zen of Python"]
    assert titles("shelf=finished") == ["Deep Work"]
    assert titles("q=newport") == ["Deep Work"]
    assert titles("q=ZEN") == ["Zen of Python"]

    api.put(f"/api/v1/books/{a['id']}/position", {"locator": "epubcfi(/6/4)", "percent": "40"}, format="json")
    api.put(f"/api/v1/books/{b['id']}/position", {"locator": "epubcfi(/6/2)", "percent": "10"}, format="json")
    assert titles("sort=progress")[:2] == ["Zen of Python", "atomic habits"]
    assert titles("")[:2] == ["atomic habits", "Zen of Python"]  # most recently read first
    assert c["id"]


def test_list_pages_with_a_cursor():
    api, _, _ = signed_in()
    for i in range(5):
        add_book(api, fingerprint=fp(str(i)), title=f"Book {i}")

    first = api.get("/api/v1/books?sort=title&page_size=2").data
    assert [r["title"] for r in first["results"]] == ["Book 0", "Book 1"]
    second = api.get(first["next"]).data
    assert [r["title"] for r in second["results"]] == ["Book 2", "Book 3"]
