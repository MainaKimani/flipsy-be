from decimal import Decimal

from django.db.models import CharField, F, Func, Q, Value
from django.db.models.functions import Coalesce, Lower
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common import files
from apps.common.exceptions import ApiError
from apps.common.pagination import Cursor

from . import services
from .models import LibraryItem
from .serializers import FINGERPRINT_RE, BookSerializer, CoverUploadSerializer, LocalBookCreateSerializer

# ?sort= → (annotation, ordering). Every ordering is on one annotated value
# so cursor pagination has a single position to page from.
SORTS = {
    "recent": ("sort_key", Coalesce("last_opened_at", "created_at"), "-sort_key"),
    "added": ("sort_key", F("created_at"), "-sort_key"),
    "title": ("sort_key", Lower("title"), "sort_key"),
    "author": ("sort_key", Lower(Coalesce(F("authors__0"), Value(""))), "sort_key"),
    "progress": ("sort_key", Coalesce("position__percent", Value(Decimal("0"))), "-sort_key"),
}


class BookListView(APIView):
    @extend_schema(
        parameters=[
            OpenApiParameter("shelf", enum=LibraryItem.Shelf.values),
            OpenApiParameter("q", description="Search title, subtitle, authors and ISBN."),
            OpenApiParameter("sort", enum=list(SORTS), default="recent"),
            OpenApiParameter("cursor", OpenApiTypes.STR),
            OpenApiParameter("page_size", OpenApiTypes.INT),
        ],
        responses=BookSerializer(many=True),
    )
    def get(self, request):
        """My library, most recently read first by default."""
        qs = LibraryItem.objects.filter(user=request.user).select_related("position")
        shelf = request.query_params.get("shelf")
        if shelf:
            qs = qs.filter(shelf=shelf)
        q = (request.query_params.get("q") or "").strip()
        if q:
            qs = qs.annotate(
                authors_text=Func(F("authors"), Value(" "), function="array_to_string", output_field=CharField())
            ).filter(
                Q(title__icontains=q) | Q(subtitle__icontains=q) | Q(authors_text__icontains=q)
                | Q(isbn=q.replace("-", "").upper())
            )
        name, expression, ordering = SORTS.get(request.query_params.get("sort"), SORTS["recent"])
        qs = qs.annotate(**{name: expression})

        paginator = Cursor()
        paginator.ordering = ordering
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(BookSerializer(page, many=True).data)


class LocalBookCreateView(APIView):
    parser_classes = [JSONParser, MultiPartParser]

    @extend_schema(
        request={"application/json": LocalBookCreateSerializer, "multipart/form-data": LocalBookCreateSerializer},
        responses={200: BookSerializer, 201: BookSerializer},
    )
    def post(self, request):
        """Add a book whose file stays on this device (shown as Offline).

        If this file (same fingerprint) is already in the library, that book
        is returned with 200 instead of adding it twice.
        """
        serializer = LocalBookCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        details = dict(serializer.validated_data)
        cover = details.pop("cover", None)
        item, created = services.create_local_book(request.user, details, cover)
        return Response(BookSerializer(item).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class BookMatchView(APIView):
    @extend_schema(parameters=[OpenApiParameter("fingerprint", required=True)], responses=BookSerializer)
    def get(self, request):
        """Find my book for a file just opened on another device, so its
        progress carries over. 404 when the file isn't in my library."""
        fingerprint = (request.query_params.get("fingerprint") or "").strip().lower()
        if not FINGERPRINT_RE.match(fingerprint):
            raise ApiError("invalid", "Expected a SHA-256 hash as 64 hex characters.")
        item = LibraryItem.objects.filter(user=request.user, fingerprint=fingerprint).select_related("position").first()
        if item is None:
            raise NotFound("This file isn't in your library.")
        return Response(BookSerializer(item).data)


class BookDetailView(APIView):
    @extend_schema(responses=BookSerializer)
    def get(self, request, pk):
        return Response(BookSerializer(services.get_owned(request.user, pk)).data)

    @extend_schema(request=BookSerializer, responses=BookSerializer)
    def patch(self, request, pk):
        """Edit details, shelf, rating or notes."""
        item = services.get_owned(request.user, pk)
        serializer = BookSerializer(item, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        services.update_details(item, serializer.validated_data)
        return Response(BookSerializer(item).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        """Remove the book with its cover and reading history. The file on
        the device is untouched."""
        services.delete_item(services.get_owned(request.user, pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


class BookCoverView(APIView):
    parser_classes = [MultiPartParser]

    @extend_schema(responses={(200, "image/jpeg"): OpenApiTypes.BINARY})
    def get(self, request, pk):
        return files.serve_image(services.get_owned(request.user, pk).cover_key)

    @extend_schema(request=CoverUploadSerializer, responses=BookSerializer)
    def post(self, request, pk):
        """Replace the cover (multipart field "image")."""
        item = services.get_owned(request.user, pk)
        serializer = CoverUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.set_cover(item, serializer.validated_data["image"])
        return Response(BookSerializer(item).data)

    @extend_schema(request=None, responses={204: None})
    def delete(self, request, pk):
        services.remove_cover(services.get_owned(request.user, pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


class BookFileView(APIView):
    @extend_schema(responses={409: None})
    def get(self, request, pk):
        """Download the book file. Local books live only on their device, so
        this answers 409 storage_mode_local until the cloud library exists."""
        services.get_owned(request.user, pk)
        raise ApiError(
            "storage_mode_local",
            "This book is stored on your device, not on Flipsy. Open it from the device that has the file.",
            status_code=status.HTTP_409_CONFLICT,
        )
