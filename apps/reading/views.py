from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Device
from apps.library.services import get_owned

from . import services
from .models import Bookmark, ReadingPosition, ReadingSession
from .serializers import (
    BookmarkSerializer,
    PositionResponseSerializer,
    PositionSerializer,
    PositionWriteSerializer,
    SessionSerializer,
    SessionStartSerializer,
    SessionUpdateResponseSerializer,
    SessionUpdateSerializer,
)


def _device(request):
    return Device.objects.filter(pk=request.auth.get("sid"), user=request.user).first()


class PositionView(APIView):
    @extend_schema(responses=PositionSerializer)
    def get(self, request, pk):
        """Where I am in the book. 404 until it has been opened."""
        position = ReadingPosition.objects.filter(library_item=get_owned(request.user, pk)).first()
        if position is None:
            raise NotFound("This book hasn't been opened yet.")
        return Response(PositionSerializer(position).data)

    @extend_schema(request=PositionWriteSerializer, responses=PositionResponseSerializer)
    def put(self, request, pk):
        """Save where I am. Send at most every 10 seconds while reading, and
        when the reader closes."""
        item = get_owned(request.user, pk)
        serializer = PositionWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        position, behind, finished_now = services.save_position(
            item,
            locator=data["locator"],
            percent=data["percent"],
            page=data.get("page"),
            reached_at=data.get("updated_at"),
            device=_device(request),
        )
        context = {"behind": behind, "finished_now": finished_now}
        return Response(PositionResponseSerializer(position, context=context).data)


class SessionStartView(APIView):
    @extend_schema(request=SessionStartSerializer, responses={200: SessionSerializer, 201: SessionSerializer})
    def post(self, request):
        """Start a reading session when the reader opens. Resending the same
        client_session_id returns the existing session."""
        serializer = SessionStartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        session, created = services.start_session(
            request.user,
            get_owned(request.user, data["book_id"]),
            client_session_id=data["client_session_id"],
            start_percent=data["start_percent"],
            started_at=data.get("started_at"),
            device=_device(request),
        )
        return Response(SessionSerializer(session).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class SessionDetailView(APIView):
    @extend_schema(request=SessionUpdateSerializer, responses=SessionUpdateResponseSerializer)
    def patch(self, request, client_session_id):
        """Heartbeat every 30 seconds with active seconds and the current
        percent; send ended=true when the reader closes."""
        session = ReadingSession.objects.filter(
            client_session_id=client_session_id, library_item__user=request.user
        ).first()
        if session is None:
            raise NotFound("No such reading session.")
        serializer = SessionUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        session = services.update_session(
            session, active_seconds=data.get("active_seconds"), end_percent=data.get("end_percent"), ended=data["ended"]
        )
        return Response({"session": SessionSerializer(session).data if session else None, "discarded": session is None})


class BookmarkListView(APIView):
    @extend_schema(responses=BookmarkSerializer(many=True))
    def get(self, request, pk):
        """All bookmarks in the book, in reading order."""
        return Response(BookmarkSerializer(get_owned(request.user, pk).bookmarks.all(), many=True).data)

    @extend_schema(request=BookmarkSerializer, responses={201: BookmarkSerializer})
    def post(self, request, pk):
        item = get_owned(request.user, pk)
        serializer = BookmarkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(library_item=item)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class BookmarkDetailView(APIView):
    @extend_schema(responses={204: None})
    def delete(self, request, pk, bookmark_id):
        deleted, _ = Bookmark.objects.filter(pk=bookmark_id, library_item=get_owned(request.user, pk)).delete()
        if not deleted:
            raise NotFound("No such bookmark.")
        return Response(status=status.HTTP_204_NO_CONTENT)
