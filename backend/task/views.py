# backend/task/views.py
"""Task status API.

The task-status endpoints used to live here as `TemplateView` subclasses
(wrong base class — plain Django views escape every DRF permission class,
so they would have served all task rows to ANYONE had they been routed;
they were in fact unrouted dead code). The live status API is
`source.views.SourceTasks/SourceTask`; this module keeps a safe, properly
routed equivalent under /api/tasks/ for first-class task monitoring.
"""
from rest_framework.response import Response

import logging
from back.apibase import BaseApiView
from django.core.cache import cache
from .models import Task

logger = logging.getLogger(__name__)


TASKS_CACHE_KEY = "tasks-view"
TASKS_CACHE_TTL = 3   # seconds — monitor polls every 5s; keeps answers
                      # instant while staying fresh enough


def _cache_get(key):
    """Redis outage must never 500 the monitor: degrade to direct DB."""
    try:
        return cache.get(key)
    except Exception:
        logger.warning("tasks cache unavailable, serving from DB", exc_info=True)
        return None


def _cache_set(key, payload):
    try:
        cache.set(key, payload, TASKS_CACHE_TTL)
    except Exception:
        pass   # cache is best-effort


class TasksView(BaseApiView):
    def get(self, request):
        """List recent tasks (bounded, not a full-table dump).

        PERF: served from Redis (CACHES was configured but never used) with
        a 3s TTL — the frontend monitor polls every 5s and per-source status
        polls hammer this alongside. Status transitions appear within one
        TTL, which is imperceptible at this cadence. Bypass with ?fresh=1.
        """
        try:
            limit = min(max(int(request.query_params.get("limit", "100")), 1), 500)
        except (TypeError, ValueError):
            return self.bad_request("limit must be an integer")
        status = request.query_params.get("status")
        fresh = request.query_params.get("fresh") == "1"

        key = f"{TASKS_CACHE_KEY}:{status or ''}:{limit}"
        if not fresh:
            cached = _cache_get(key)
            if cached is not None:
                return Response(cached)

        tasks = Task.objects.select_related("task_case", "task_src").order_by("-create")
        if status:
            # ?status=PENDING,STARTED style filtering for the monitoring panel
            wanted = [s.strip().upper() for s in status.split(",") if s.strip()]
            tasks = tasks.filter(task_status__in=wanted)
        tasks = tasks[:limit]
        payload = [t.to_dict() for t in tasks]
        _cache_set(key, payload)
        return Response(payload)


class TaskView(BaseApiView):
    def get(self, request, id_task):
        try:
            task = Task.objects.get(id_task=id_task)
        except (Task.DoesNotExist, ValueError):
            return self.not_found()
        return Response(task.to_dict())
