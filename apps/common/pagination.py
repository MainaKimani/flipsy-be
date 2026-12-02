from rest_framework.pagination import CursorPagination


class Cursor(CursorPagination):
    """Cursor pagination for every list: `?cursor=` from the previous page's
    `next`. Views pick the ordering; ties are handled by DRF's offset."""

    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 100
    ordering = "-created_at"
