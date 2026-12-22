# backend/source/views_files.py
"""File & directory browsing endpoints (split of views.py, ARCH #12).

Every endpoint here OPENS THE EVIDENCE IMAGE (DissectEngine) and reads
file content: they share the audit-on-access pattern (chain of custody).
"""
import logging

from django.http import FileResponse
from rest_framework.response import Response

from back.apibase import BaseApiView
from back.meilisearch_engine import MeiliSearchClient, get_index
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

logger = logging.getLogger(__name__)


class SourceDirectoryContent(BaseApiView):
    def get(self, request, id_source):
        """Get the content of a directory in a source"""
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src

        directory = request.query_params.get("directory")
        filter_param = request.query_params.get("filter")

        case = Case.objects.get(id_case=src.source_case.id_case)
        index = get_index(case)

        task_params = {
            "directory": directory,
            "task_source": str(src.id_source),
            "task_case": str(src.source_case.id_case),
            "task_type": "directory_" + str(directory),
            "task_status": "PENDING",
            "task_values": [],
        }

        params = {"filter": filter_param}
        try:
            task = Task.objects.get(task_src=src, task_type=task_params["task_type"])
            if task.task_status == "SUCCESS":
                query = index.get_documents(params)
                new_params = {
                    "filter": filter_param,
                    "offset": 0,
                    "limit": min(query.total, MAX_MEILI_PAGE_SIZE),
                }
                query = index.get_documents(new_params)
                return Response({
                    "pending": False,
                    "values": meili_records_to_dicts(query),
                    "total": query.total,
                })
            if task.task_status == "PENDING":
                return Response({"pending": True, "values": []})
            return Response({"pending": False, "values": [], "status": task.task_status})
        except Task.DoesNotExist:
            # FIX: create the Task row with the Celery task id (same pattern
            # as get_task_or_launch) instead of task-before_start race.
            params_task = {
                "task_source": str(src.id_source),
                "task_case": str(src.source_case.id_case),
                "task_type": task_params["task_type"],
                "directory": directory,
            }
            get_task_or_launch(_registered_task("directory"), params_task, src)
        return Response({"pending": True, "values": []})


class SourceFile(BaseApiView):
    def get(self, request, id_source):
        """Get the content of a file"""
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src

        file_path = request.query_params.get("file_path")
        if not file_path:
            return self.bad_request("file_path is required")

        disk = DissectEngine(source=src)
        file = disk.get_file(file_path)
        if file != "404":
            # Chain of custody: every evidence file consultation is traced
            audit_from_request(
                AuditLog.Action.FILE_ACCESS, request,
                target=f"source={id_source};file={file_path}",
            )
            return FileResponse(file, filename=file_path.split("/")[-1])
        return self.not_found()


class SourceFileContent(BaseApiView):
    def get(self, request, id_source):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src

        file_path = request.query_params.get("file_path")
        if not file_path:
            return self.bad_request("file_path is required")

        disk = DissectEngine(src)
        file = disk.get_file(file_path)
        if file != "404":
            audit_from_request(
                AuditLog.Action.FILE_ACCESS, request,
                target=f"source={id_source};file={file_path}",
                detail={"mode": "attachment"},
            )
            return FileResponse(file, filename=file_path.split("/")[-1], as_attachment=True)
        return self.not_found()


class SourceFileHexDump(BaseApiView):
    def get(self, request, id_source):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src

        file_path = request.query_params.get("file_path")
        if not file_path:
            return self.bad_request("file_path is required")

        disk = DissectEngine(src)
        file = disk.get_file_hexdump(file_path)
        if file != "404":
            audit_from_request(
                AuditLog.Action.HEXDUMP_ACCESS, request,
                target=f"source={id_source};file={file_path}",
            )
            return Response(file)
        return self.not_found()


class SourcePluginsList(BaseApiView):
    def get(self, request, id_source):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src
        source_disk = DissectEngine(src)
        return Response(source_disk.get_plugins())
