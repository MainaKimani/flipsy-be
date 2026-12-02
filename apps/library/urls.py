from django.urls import path

from . import views

urlpatterns = [
    path("books", views.BookListView.as_view(), name="books"),
    path("books/local", views.LocalBookCreateView.as_view(), name="book-local-create"),
    path("books/match", views.BookMatchView.as_view(), name="book-match"),
    path("books/<uuid:pk>", views.BookDetailView.as_view(), name="book"),
    path("books/<uuid:pk>/cover", views.BookCoverView.as_view(), name="book-cover"),
    path("books/<uuid:pk>/file", views.BookFileView.as_view(), name="book-file"),
]
