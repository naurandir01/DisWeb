# backend/source/views.py
"""Case-evidence (source) API — entry module.

Split into focused modules (ARCH #12); this file keeps SourcesView /
SourceView (CRUD + lifecycle) and the Meili artefact search, and
RE-EXPORTS everything so source.urls and existing imports keep working:

- views_files.py     file/dir browsing (opens the evidence image)
- views_analysis.py  analysis launches & task monitoring
- views_registry.py  Windows-registry browsing
"""
import json
import logging
import os

from django.db import transaction
from rest_framework.response import Response

from back.apibase import BaseApiView
from back.filters import escape_filter_value
from back.roles import IsAdminRole
from back.meilisearch_engine import MeiliSearchClient, query_documents, get_index
from case.models import Case
from source.dissect_engine import DissectEngine, invalidate_target_cache
from source.models import Source
from source._common import (
    get_source_or_404, get_task_or_launch, meili_records_to_dicts,
    MAX_MEILI_PAGE_SIZE,
)
from source.services import compute_source_sha256  # ARCH: re-export (workers import from here)
from artefact.models import Artefact, Registry, Timeline
from task.models import Task
from user.models import AuditLog, audit_from_request
from back.keyconfig import CaseDirectory

logger = logging.getLogger(__name__)

# Split modules (imported here so `from source.views import X` keeps
# working everywhere, including source/urls.py)
from source.views_files import (  # noqa: F401
    SourceDirectoryContent, SourceFile, SourceFileContent,
    SourceFileHexDump, SourcePluginsList,
)
from source.views_analysis import (  # noqa: F401
    SourceHayabusa, SourceTimeline, SourceYara, SourceYaras,
    SourceRegistryRun, SourceArtefact, SourceTasks, SourceTasksStatus,
    SourceTask, SourceTaskRelaunch,
)
from source.views_registry import (  # noqa: F401
    SourceRegistry, SourceRegistrySize, SourceRegistryKeys,
    SourceRegistryValues, SourceRegistryPathDataGrid,
)


class SourcesView(BaseApiView):
    def get(self, request):
        deps = request.query_params.get("deps")
        if deps is not None:
            return Response([
                {"source": src.source_name,
                 "id": str(src.id_source),
                 "type": src.source_type,
                 "plugins": src.source_plugins,
                 "tasks": src.source_tasks,
                 "delete": src.source_delete,
                 "hash": src.source_hash_sha256}
                for src in Source.objects.filter(source_case_id=deps)
            ])
        # SECURITY: source_key (disk encryption passphrase) is secret material
        # and must not be exposed by the list endpoint any more than by
        # GET /sources/<id> — excluded explicitly (values() on the exact
        # column list rather than filtering dicts afterwards).
        rows = list(Source.objects.all().values(
            "id_source", "source_name", "source_type", "source_path",
            "source_version", "source_os", "source_case",
            "source_hash_sha256", "source_hash_verified_at",
        ))
        return Response(rows)

    def post(self, request):
        try:
            case_payload = json.loads(request.POST["src_case"])
            src_case = Case.objects.get(id_case=case_payload["id_case"])
            src_path = request.POST["src_path"]
        except (KeyError, json.JSONDecodeError, Case.DoesNotExist, ValueError):
            return self.bad_request("Invalid case or path")

        # SECURITY: src_path is a server-local path — without confinement an
        # ANALYST could point DisWeb at ANY readable file (/etc/passwd, DB
        # dumps…) and read it back through the file-browsing endpoints.
        # Only paths inside the sanctioned evidence volume are accepted.
        allowed_root = os.path.realpath(CaseDirectory.PATH)
        candidate = os.path.realpath(src_path)
        if not (candidate == allowed_root or candidate.startswith(allowed_root + os.sep)):
            return self.bad_request(
                "Evidence path must be inside the evidence storage volume"
            )

        crypt_params = {"key_type": None, "value": None}
        try:
            crypt_params["key_type"] = request.POST["crypt_key_type"]
            crypt_params["value"] = request.POST["crypt_key_value"]
            disk = DissectEngine(
                path=src_path,
                key_type=crypt_params["key_type"],
                key_value=crypt_params["value"],
            )
        except Exception:
            # NOTE: a wrong passphrase previously became an INVISIBLE
            # fallback to an unencrypted open — a wrong key was
            # indistinguishable from an unencrypted disk. Logged now so the
            # analyst sees why their key was not applied.
            logger.warning(
                "Opening %s with the supplied decryption key failed; "
                "retrying without key (unencrypted read)", src_path,
                exc_info=True,
            )
            disk = DissectEngine(path=src_path)

        source = Source(
            source_name=disk.target.name,
            source_path=src_path,
            source_type=src_path.split(".")[-1],
            source_version=disk.target.version,
            source_os=disk.target.os,
            source_case=src_case,
            source_plugins=disk.get_plugins(),
            source_key=crypt_params,
        )
        # Integrity (sprint 3): hash the evidence at ingestion. A failure
        # must not block the ingestion but must leave a visible trace.
        try:
            source.source_hash_sha256 = compute_source_sha256(src_path)
        except Exception:
            source.source_hash_sha256 = None
        source.save()

        audit_from_request(
            AuditLog.Action.SOURCE_CREATE, request,
            target=str(source.id_source),
            detail={
                "case": str(src_case.id_case),
                "path": src_path,
                "sha256": source.source_hash_sha256,
            },
        )
        # FEATURE: kick off the auto-launch analyses (currently: `users`)
        # right after ingestion. Best-effort — failures logged, not raised.
        try:
            from source.autolaunch import autolaunch_plugins
            autolaunched = autolaunch_plugins(source)
        except Exception:
            logger.exception("autolaunch dispatch failed (source %s)", source.id_source)
            autolaunched = []
        return Response({"id_source": str(source.id_source)}, status=201)


class SourceView(BaseApiView):
    # Deleting a source destroys indexed evidence: administrative
    permission_classes = BaseApiView.permission_classes + [IsAdminRole]

    def get(self, request, id_source):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src
        data = dict(src.__dict__)
        # FIX: __dict__ carries Django's internal _state (ModelState), which
        # is not JSON serializable — every GET /sources/<id>/ crashed with
        # TypeError: Object of type ModelState is not JSON serializable.
        data.pop("_state", None)
        # SECURITY: the disk encryption key is not part of the source's
        # public metadata — exposing it would hand out the passphrase to
        # any authenticated reader.
        data.pop("source_key", None)
        return Response(data)

    def delete(self, request, id_source):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src
        case = Case.objects.get(id_case=src.source_case.id_case)
        meili_client = MeiliSearchClient.client
        # ARCH (single source of truth): index name built ONLY by index_uid
        artefacts_index = get_index(case)
        artefacts_index.delete_documents(
            filter=f'source="{escape_filter_value(str(src.id_source))}"'
        )

        # RELIABILITY: the DB cascade (tasks + derived rows + source) is now
        # ONE transaction — previously a failure between two deletes left
        # evidence half-deleted with no rollback. Meili purge stays outside
        # (external system, no distributed transaction available); if it
        # fails the leftover documents are harmless (the source is gone and
        # nothing links to it), whereas a half-deleted DB state was not.
        with transaction.atomic():
            # Tasks are operational job records (Celery), NOT evidence: they
            # must not block source deletion. Delete them explicitly BEFORE
            # the source (their FK is PROTECT to prevent accidental orphan
            # deletions), and keep a trace of what was removed in the audit.
            task_types = list(Task.objects.filter(task_src=src).values_list(
                "task_type", flat=True
            ))
            deleted_tasks = Task.objects.filter(task_src=src).delete()

            # Artefacts / Registry / Timeline rows are derived analysis data,
            # not the evidence image itself: they follow the source deletion.
            Registry.objects.filter(reg_source=src).delete()
            Timeline.objects.filter(timeline_src=src).delete()
            Artefact.objects.filter(artefact_src=src).delete()

            # Audit BEFORE deletion (sprint 3): who destroyed evidence and
            # what it was. Inside the txn so it rolls back with the rest.
            audit_from_request(
                AuditLog.Action.SOURCE_DELETE, request,
                target=str(id_source),
                detail={"case": str(case.id_case), "path": src.source_path,
                        "name": src.source_name,
                        "purged_tasks": task_types,
                        "task_rows_deleted": deleted_tasks[0] if deleted_tasks else 0},
            )
            src.delete()

        # PERF: release the cached open Target for this evidence path
        invalidate_target_cache(src.source_path)
        return Response({"detail": "Source deleted successfully"})


class SourceArtefactMeiliSearch(BaseApiView):
    """Get the content of an artefact from an index in MeiliSearch.

    :param params filter: The filter to apply on the artefacts
    :param params offset: The offset to apply on the results
    :param params limit: The limit of results to return
    :param id_source: The id of the Source
    :param plugin: The name of the plugin to filter the artefacts
    :return: A Response with the artefacts
    """
    def get(self, request, id_source, plugin):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src

        filter_param = request.query_params.get("filter")
        offset = request.query_params.get("offset", "0")
        limit = request.query_params.get("limit", "100")
        sort = request.query_params.get("sort", "")

        case = Case.objects.get(id_case=src.source_case.id_case)
        index = get_index(case)

        params = {
            "filter": filter_param,
            "offset": max(0, int(offset)),
            # SECURITY/PERF: `limit` comes from the query string and was
            # trusted verbatim — a client could ask for the whole index in
            # one response. Hard cap it.
            "limit": min(max(1, int(limit)), MAX_MEILI_PAGE_SIZE),
        }
        if sort:
            params["sort"] = [sort]

        query = index.get_documents(params)
        return Response({"total": query.total, "hits": meili_records_to_dicts(query)})
