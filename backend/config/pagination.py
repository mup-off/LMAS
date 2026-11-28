from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """50 rows per page by default; clients may ask for up to 1000 with ?page_size=."""

    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 1000
