# backend/artefact/views.py
import logging

from rest_framework.response import Response

from back.apibase import BaseApiView
from .models import Artefact
from .services import add_artefact, add_registry, add_timeline  # ARCH: re-export (workers import from here)

logger = logging.getLogger(__name__)


class ArtefactsView(BaseApiView):
    def get(self, request):  # FIX (bug #9): was missing `self` -> systematic 500
        # PERF: bounded listing — Artefact rows carry JSON blobs and the
        # table grows to tens of thousands of rows; an unbounded dump was
        # megabytes of JSON per request. Offset pagination on the id.
        try:
            offset = max(0, int(request.query_params.get("offset", "0")))
            limit = min(max(1, int(request.query_params.get("limit", "200"))), 1000)
        except ValueError:
            return self.bad_request("offset/limit must be integers")
        rows = (
            Artefact.objects.all()
            .order_by("id")
            [offset : offset + limit]
            .values()
        )
        return Response({
            "total": Artefact.objects.count(),
            "offset": offset,
            "limit": limit,
            "rows": list(rows),
        })

# ARCH: add_artefact/add_registry/add_timeline moved to services.py;
# re-imported above so the workers' existing imports keep working. New code
# must import from artefact.services directly.
