# backend/source/views_registry.py
"""Windows-registry endpoints (split of views.py, ARCH #12).

Two families: grid browsing over the Registry rows persisted in Postgres
(filtered/sliced server-side), and live key/value reads through the
Dissect engine (opens the evidence image).
"""
import logging

from rest_framework.response import Response

from back.apibase import BaseApiView
from back.filters import apply_grid_filters
from artefact.models import Registry
from source.dissect_engine import DissectEngine
from source.models import Source
from source._common import get_source_or_404

logger = logging.getLogger(__name__)


class SourceRegistry(BaseApiView):
    # Whitelist : seuls ces champs peuvent être filtrés/triés (anti-injection ORM)
    ALLOWED_FIELDS = {
        "key": "reg_key",
        "value": "reg_value",
        "parent": "reg_parent",
        "path": "reg_path",
        "ts": "reg_ts",
    }

    def get(self, request, id_source, start, end):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src
        queryset = apply_grid_filters(
            Registry.objects.filter(reg_source=src), request, self.ALLOWED_FIELDS
        )
        return Response(list(queryset[int(start):int(end)].values()))


class SourceRegistrySize(BaseApiView):
    ALLOWED_FIELDS = SourceRegistry.ALLOWED_FIELDS

    def get(self, request, id_source):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src
        queryset = apply_grid_filters(
            Registry.objects.filter(reg_source=src), request, self.ALLOWED_FIELDS
        )
        return Response({"size": queryset.count()})


class SourceRegistryKeys(BaseApiView):
    def get(self, request, id_source):
        """Get the subkeys of a registry key"""
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src
        path = request.query_params.get("path")
        if not path:
            return self.bad_request("path is required")
        source = DissectEngine(src)
        return Response(source.get_registry_subkeys(path))


class SourceRegistryValues(BaseApiView):
    def get(self, request, id_source):
        """Get the values of a registry key"""
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src
        path = request.query_params.get("path")
        if not path:
            return self.bad_request("path is required")
        source = DissectEngine(src)
        return Response(source.get_registry_values(path))


class SourceRegistryPathDataGrid(BaseApiView):
    def get(self, request, id_source):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src
        path = request.query_params.get("path")
        if not path:
            return self.bad_request("path is required")
        queryset = Registry.objects.filter(reg_source=src, reg_parent=path)
        return Response(list(queryset.values()))
