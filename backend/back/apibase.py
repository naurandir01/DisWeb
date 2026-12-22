# backend/back/apibase.py
import logging

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from rest_framework.views import APIView, exception_handler as drf_exception_handler

logger = logging.getLogger(__name__)


def api_exception_handler(exc, context):
    """Single error envelope for the WHOLE API (ARCH #13).

    DRF's default returns either {"detail": ...} (raised exceptions) or
    {"field": [msg]} (serializer validation); views above hand-rolled other
    shapes. Everything now lands in {"detail": ..., "errors"?...} so the
    frontend has exactly one shape to parse.
    """
    response = drf_exception_handler(exc, context)
    if response is None:
        # Non-DRF exception escaping a view: log it, return the envelope
        # (never leak a traceback to the client).
        logger.exception("Unhandled API error in %s", context.get("view"))
        return Response(
            {"detail": "Internal server error"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    payload = {"detail": response.data.get("detail", "Request failed")} \
        if isinstance(response.data, dict) and "detail" in response.data \
        else {"detail": "Validation failed", "errors": response.data}
    response.data = payload
    return response


class BaseApiView(APIView):
    """Base class for all DisWeb API views.

    - Enforces JWT authentication (configured in settings via
      DEFAULT_AUTHENTICATION_CLASSES).
    - Applies IsAuthenticated to every subclass unless overridden.
    - Provides a consistent 404/400 error shape for the frontend.
    """
    permission_classes = [IsAuthenticated]

    def not_found(self, message: str = "Not Found"):
        return Response({"detail": message}, status=status.HTTP_404_NOT_FOUND)

    def bad_request(self, message: str = "Bad Request"):
        return Response({"detail": message}, status=status.HTTP_400_BAD_REQUEST)
