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

from back.apibase import BaseApiView
from .models import Task


class TasksView(BaseApiView):
    def get(self, request):
        """List recent tasks (bounded, not a full-table dump)."""
        try:
            limit = min(max(int(request.query_params.get("limit", "100")), 1), 500)
        except (TypeError, ValueError):
            return self.bad_request("limit must be an integer")
        tasks = Task.objects.all().order_by("-create")
        status = request.query_params.get("status")
        if status:
            # ?status=PENDING,STARTED style filtering for the monitoring panel
            wanted = [s.strip().upper() for s in status.split(",") if s.strip()]
            tasks = tasks.filter(task_status__in=wanted)
        tasks = tasks[:limit]
        return Response([t.to_dict() for t in tasks])


class TaskView(BaseApiView):
    def get(self, request, id_task):
        try:
            task = Task.objects.get(id_task=id_task)
        except (Task.DoesNotExist, ValueError):
            return self.not_found()
        return Response(task.to_dict())
