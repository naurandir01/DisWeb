# backend/source/views_analysis.py
"""Analysis launch & monitoring endpoints (split of views.py, ARCH #12).

These views create/read Task rows and launch Celery jobs (via
task.registry), then serve the analysis results (Meili or Artefact rows).
"""
import logging

from rest_framework.response import Response

from back.apibase import BaseApiView
from back.meilisearch_engine import MeiliSearchClient, get_index
from back.filters import escape_filter_value
from artefact.models import Artefact
from case.models import Case
from source.dissect_engine import DissectEngine
from source.models import Source
from source._common import (
    get_source_or_404, get_task_or_launch, meili_records_to_dicts,
    MAX_MEILI_PAGE_SIZE,
)
from task.models import Task
# ARCH: task resolution through the registry — source no longer imports
# task.tasks directly (breaks the source<->task import cycle).
from task.registry import get_task as _registered_task
from user.models import AuditLog, audit_from_request
from yaras.models import YaraRule

logger = logging.getLogger(__name__)


class SourceHayabusa(BaseApiView):
    def get(self, request, id_source):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src

        if src.source_os != "windows":
            return self.bad_request("Hayabusa is only available for Windows sources")

        try:
            artefact = Artefact.objects.get(artefact_src=src, artefact_type="hayabusa")
            return Response(artefact.artefact_values)
        except Artefact.DoesNotExist:
            params = {
                "task_source": str(src.id_source),
                "task_case": str(src.source_case.id_case),
                "task_type": "hayabusa",
                "task_status": "PENDING",
            }
            task = get_task_or_launch(_registered_task("hayabusa"), params, src)  # FIX bug #5
            return Response({"pending": task.task_status == "PENDING"})


class SourceTimeline(BaseApiView):
    def get(self, request, id_source):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src

        params = {
            "task_source": str(src.id_source),
            "task_case": str(src.source_case.id_case),
            "task_type": "timeline/",
            "task_status": "PENDING",
            "task_path": "/",
        }
        get_task_or_launch(_registered_task("timeline_fs"), params, src)  # FIX bug #5
        return Response({"detail": "Task launched"})


class SourceYara(BaseApiView):
    def get(self, request, id_source, rules, size):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src

        case = Case.objects.get(id_case=src.source_case.id_case)
        try:
            task_yara = YaraRule.objects.get(id_yararule=rules)
        except (YaraRule.DoesNotExist, ValueError):
            return self.not_found("YARA rule not found")
        index = get_index(case)

        params = {
            "task_source": str(src.id_source),
            "task_case": str(src.source_case.id_case),
            "task_type": "yara_" + task_yara.yararule_name,
            "task_status": "PENDING",
            "yara_size": size,
            "yara_rule": str(rules),
        }
        try:
            task = Task.objects.get(task_src=src, task_type=params["task_type"])  # FIX bug #5
            if task.task_status == "SUCCESS":
                filter_expr = (
                    f"source =\"{escape_filter_value(str(src.id_source))}\" "
                    f"AND plugin = 'yara' "
                    f"AND rule = '{escape_filter_value(task_yara.yararule_name)}'"
                )
                # PERF: offset pagination instead of "everything, capped at
                # 1000" — also drops the duplicated first get_documents call
                # that existed only to discover the total.
                try:
                    offset = max(0, int(request.query_params.get("offset", "0")))
                    limit = min(
                        max(1, int(request.query_params.get("limit", "100"))),
                        MAX_MEILI_PAGE_SIZE,
                    )
                except ValueError:
                    return self.bad_request("offset/limit must be integers")
                query = index.get_documents({
                    "filter": filter_expr,
                    "offset": offset,
                    "limit": limit,
                })
                return Response({
                    "pending": False,
                    "values": meili_records_to_dicts(query),
                    "total": query.total,
                    "offset": offset,
                    "limit": limit,
                })
            if task.task_status == "PENDING":
                return Response({"pending": True, "values": []})
            # FAILED or unknown -> explicit response (was returning None)
            return Response({"pending": False, "values": [], "status": task.task_status})
        except Task.DoesNotExist:
            # FIX: same race-free launch path as every other task
            get_task_or_launch(_registered_task("yara"), params, src)
            return Response({"pending": True, "values": []})


class SourceYaras(BaseApiView):
    def get(self, request, id_source):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src
        # PERF: previously concatenated EVERY artefact blob of the source
        # in memory (tens of MB per request on big acquisitions). Now
        # ordered/bounded like every other listing; the frontend consumes
        # pages anyway.
        try:
            offset = max(0, int(request.query_params.get("offset", "0")))
            limit = min(max(1, int(request.query_params.get("limit", "200"))), 1000)
        except ValueError:
            return self.bad_request("offset/limit must be integers")
        artefacts = list(
            Artefact.objects.filter(artefact_src=src, artefact_type="yara")
            .order_by("id_artefact")[offset : offset + limit]
            .values_list("artefact_values", flat=True)
        )
        merged = []
        for blob in artefacts:
            merged.extend(blob or [])
        return Response({
            "total": Artefact.objects.filter(
                artefact_src=src, artefact_type="yara"
            ).count(),
            "offset": offset,
            "limit": limit,
            "values": merged,
        })


class SourceRegistryRun(BaseApiView):
    def get(self, request, id_source):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src
        params = {
            "task_source": str(src.id_source),
            "task_case": str(src.source_case.id_case),
            "task_type": "regf",
            "task_status": "PENDING",
        }
        task = get_task_or_launch(_registered_task("regf"), params, src)  # FIX bug #5
        return Response([{"id": 1, "value": task.task_status}])


class SourceArtefact(BaseApiView):
    def get(self, request, id_source, plugin):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src

        try:
            artefacts = Artefact.objects.get(artefact_src=src, artefact_type=plugin)
            return Response({
                "pending": False,
                "values": artefacts.artefact_values,
                "status": "SUCCESS",
            })
        except Artefact.DoesNotExist:
            if plugin != "yara":
                params = {
                    "task_source": str(src.id_source),
                    "task_case": str(src.source_case.id_case),
                    "task_type": plugin,
                    "task_status": "PENDING",
                    "params": [""],
                }
                task = get_task_or_launch(_registered_task("plugin"), params, src)  # FIX bug #5
                # Analysis launch traced (sprint 3): plugin, source, case
                audit_from_request(
                    AuditLog.Action.TASK_LAUNCH, request,
                    target=f"source={id_source};plugin={plugin}",
                    detail={"case": str(src.source_case.id_case)},
                )
                return Response({
                    "pending": task.task_status == "PENDING",
                    "values": [],
                    "status": task.task_status,
                })


class SourceTasks(BaseApiView):
    def get(self, request, id_source):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src
        tasks = Task.objects.filter(task_src=src)
        return Response(list(tasks.values()))


class SourceTasksStatus(BaseApiView):
    def get(self, request, id_source, task_status):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src
        tasks = Task.objects.filter(task_src=src, task_status=task_status)
        return Response(list(tasks.values()))


class SourceTask(BaseApiView):
    def get(self, request, id_source, task_type):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src
        try:
            task = Task.objects.get(task_src=src, task_type=task_type)
            return Response({"task_status": task.task_status})
        except Task.DoesNotExist:
            return Response({"task_status": "NOT FOUND"})
