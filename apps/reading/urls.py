from django.urls import path

from . import views

urlpatterns = [
    path("books/<uuid:pk>/position", views.PositionView.as_view(), name="book-position"),
    path("books/<uuid:pk>/bookmarks", views.BookmarkListView.as_view(), name="book-bookmarks"),
    path("books/<uuid:pk>/bookmarks/<uuid:bookmark_id>", views.BookmarkDetailView.as_view(), name="book-bookmark"),
    path("reading/sessions", views.SessionStartView.as_view(), name="reading-sessions"),
    path("reading/sessions/<uuid:client_session_id>", views.SessionDetailView.as_view(), name="reading-session"),
]
