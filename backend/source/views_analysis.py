# backend/source/views_analysis.py
"""Analysis launch & monitoring endpoints (split of views.py, ARCH #12).

These views create/read Task rows and launch Celery jobs (via
task.registry), then serve the analysis results (Meili or Artefact rows).
"""
import json
import logging

from django.http import HttpResponse
from rest_framework.response import Response

from back.apibase import BaseApiView
from back.meilisearch_engine import MeiliSearchClient, get_index
from back.filters import escape_filter_value
from back.roles import IsAdminOrAnalyst
from artefact.models import Artefact, Registry, Timeline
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


ALLOWED_RELAUNCH = {"hayabusa", "regf", "timeline", "timeline_fs"}


def _validate_generic_plugin(src, plugin: str) -> Response | None:
    """Guard for the GENERIC-plugin relaunch path: the plugin must actually
    exist on the evidence (source.source_plugins as reported by Dissect).
    Prevents arbitrary task_type strings from creating bogus Task rows or
    purging the wrong Meili slice.
    """
    declared = src.source_plugins or []
    names = {p.get("name") for p in declared if isinstance(p, dict)}
    if plugin not in names:
        return Response(
            {"detail": f"Plugin '{plugin}' does not exist on this source."},
            status=400,
        )
    return None


class SourceTaskRelaunch(BaseApiView):
    """POST /sources/<id>/relaunch/<task_type>/ — force a fresh run.

    Covers BOTH the dedicated analyses (hayabusa, regf, timeline,
    timeline_fs) and generic Dissect plugins (validated against the
    source's declared plugin list).

    The plain GET launch path short-circuits on an existing Task row
    (SUCCESS = inert), which is right for first runs but means outdated
    results can never be refreshed (new Hayabusa rules, updated YARA
    ruleset, re-extraction wanted after a plugin upgrade...).

    Relaunch = purge the OLD results for this source + task type, reset
    the task row, re-dispatch the job. The Celery worker re-indexes with
    the SAME stable document ids, so the Meili index converges to the
    fresh state (no duplicates) — the purge is what removes stale docs
    that no longer exist in the new run.
    ADMIN/ANALYST only: it silently DELETES existing analysis results.
    """
    permission_classes = BaseApiView.permission_classes + [IsAdminOrAnalyst]

    def post(self, request, id_source, task_type):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src

        if task_type not in ALLOWED_RELAUNCH:
            # Generic Dissect plugin: allowed only if the source actually
            # declares it (validated against the engine's plugin list).
            err = _validate_generic_plugin(src, task_type)
            if err is not None:
                return err

        # Guard: never destroy data while a run for this type is in flight —
        in_flight = Task.objects.filter(
            task_src=src, task_type=task_type, task_status="PENDING"
        ).exists()
        if in_flight:
            return Response(
                {"detail": "A run of this analysis is already in progress."},
                status=409,
            )

        # Purge + task-row reset + re-dispatch in one transaction.
        from django.db import transaction
        from back.meilisearch_engine import get_index
        from back.filters import escape_filter_value
        case = src.source_case  # noqa: F811 (single definition reused below)
        index = get_index(case)
        source_filter = f'source="{escape_filter_value(str(src.id_source))}"'

        with transaction.atomic():
            # 1) purge the derived rows the task OWNS for this source
            if task_type == "regf":
                Registry.objects.filter(reg_source=src).delete()
            elif task_type == "timeline":
                Timeline.objects.filter(timeline_src=src).delete()
            # hayabusa / timeline_fs are Meili-only (no derived DB rows)

            # 2) reset the task row (or create it) BEFORE dispatch, so the
            # worker's before_start sees its own PENDING row with this id
            task = Task.objects.filter(task_src=src, task_type=task_type).first()
            if task is not None:
                task.task_status = "PENDING"
                task.save(update_fields=["task_status"])
            else:
                task = Task(
                    task_src=src, task_case=case, task_type=task_type,
                    task_status="PENDING",
                )
                task.save()

            # 3) purge the old Meili docs of this analysis for this source —
            # synchronous and BEFORE dispatch: the worker re-pushes with the
            # SAME stable ids (upsert), the purge removes stale docs that
            # disappeared from the new run. External system: outside the
            # txn on purpose; a leftover on failure is harmless (overwritten
            # by the incoming run).
            plugin_label = task_type if task_type != "timeline_fs" else "timeline_fs"
            try:
                index.delete_documents(
                    filter=f'{source_filter} AND plugin = "{escape_filter_value(plugin_label)}"'
                )
            except Exception:
                logger.warning(
                    "Meili purge failed before relaunch of %s on source %s",
                    task_type, id_source, exc_info=True,
                )

            # 4) re-dispatch: dedicated task (registry key == task_type) or
            # the generic plugin runner for Dissect plugins.
            # Broker down → DON'T 500: the row is PENDING, the reconcile
            # sweep will re-enqueue it (that's what reconcile_tasks is for).
            from task.registry import get_task as _registered_task
            if task_type in ALLOWED_RELAUNCH:
                celery_task = _registered_task(task_type)
                params = {
                    "task_source": str(src.id_source),
                    "task_case": str(case.id_case),
                    "task_type": task_type,
                    "task_status": "PENDING",
                }
            else:
                celery_task = _registered_task("plugin")
                params = {
                    "task_source": str(src.id_source),
                    "task_case": str(case.id_case),
                    "task_type": task_type,
                    "task_status": "PENDING",
                    "params": [""],
                }
            if celery_task is None:
                return self.bad_request(f"No task registered for '{task_type}'")
            try:
                celery_task.apply_async([params], task_id=str(task.id_task))
            except Exception:
                logger.warning(
                    "Broker unavailable: relaunch of %s on source %s stays "
                    "PENDING and will be re-enqueued by reconcile_tasks",
                    task_type, id_source, exc_info=True,
                )

        audit_from_request(
            AuditLog.Action.TASK_LAUNCH, request,
            target=f"source={id_source};analysis={task_type};mode=relaunch",
            detail={"case": str(case.id_case),
                    "purged": task_type != "timeline_fs"},
        )
        return Response({
            "detail": f"Relaunch of {task_type} started",
            "id_task": str(task.id_task),
            "task_status": "PENDING",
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


# ---------------------------------------------------------------------------
# CAPA static analysis (Mandiant) — one PE at a time, analyst-triggered.
# ---------------------------------------------------------------------------

# Extensions capa makes sense on (Windows first; .NET/ELF accepted by the
# engine itself — it autodetects format and errors out on garbage).
CAPA_SAMPLE_EXTENSIONS = (".exe", ".dll", ".sys", ".scr", ".ocx", ".cpl",
                          ".efi", ".so", ".elf", ".bin")


class SourceCapaLaunch(BaseApiView):
    """POST /sources/<id>/capa/launch — analyze one PE from the evidence."""

    permission_classes = BaseApiView.permission_classes + [IsAdminOrAnalyst]

    def post(self, request, id_source):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src

        file_path = (request.data.get("file_path") or "").strip()
        if not file_path:
            return self.bad_request("file_path is required")
        # Structural guard, not a sandbox: capa refuses garbage itself. The
        # extension check only stops obvious mistakes from the file browser.
        from pathlib import PurePosixPath
        suffix = PurePosixPath(file_path).suffix.lower()
        if suffix not in CAPA_SAMPLE_EXTENSIONS:
            return self.bad_request(
                f"'{suffix or 'no extension'}' is not a capa-eligible "
                f"executable (allowed: {', '.join(CAPA_SAMPLE_EXTENSIONS)})")

        # The sample must exist in the evidence (also confine lookups to the
        # engine's FS layer — no host paths accepted).
        disk = DissectEngine(src)
        try:
            entry = disk.get_file_no_open(file_path)
            sample_size = entry.stat().st_size
        except Exception:
            return self.not_found("File not found in the evidence image")

        # One capa task PER (source, file): the task ROW carries
        # "capa:<path>" (identification in the Tasks panel), while the
        # params sent to the worker keep task_type='capa' (what the
        # registered task and its finalize logic expect).
        task_type = f"capa:{file_path}"
        params = {
            "task_source": str(src.id_source),
            "task_case": str(src.source_case.id_case),
            "task_type": "capa",
            "task_status": "PENDING",
            "file_path": file_path,
        }
        task = get_task_or_launch(_registered_task("capa"), params, src,
                                  task_type=task_type)

        audit_from_request(
            AuditLog.Action.TASK_LAUNCH, request,
            target=f"source={id_source};analysis=capa;file={file_path}",
            detail={"case": str(src.source_case.id_case),
                    "sample_size": sample_size},
        )
        return Response({
            "detail": "CAPA analysis started",
            "id_task": str(task.id_task),
            "task_status": task.task_status,
            "file_path": file_path,
        })


class SourceCapaResults(BaseApiView):
    """GET /sources/<id>/capa/results — capa findings for this source."""

    def get(self, request, id_source):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src

        try:
            offset = max(0, int(request.query_params.get("offset", "0")))
            limit = min(max(1, int(request.query_params.get("limit", "200"))),
                        MAX_MEILI_PAGE_SIZE)
        except (TypeError, ValueError):
            return self.bad_request("offset and limit must be integers")
        q = request.query_params.get("q", "").strip()
        file_path = request.query_params.get("file_path", "").strip()

        case = Case.objects.get(id_case=src.source_case.id_case)
        index = get_index(case)
        source_f = f'source = "{escape_filter_value(str(src.id_source))}"'
        plugin_f = 'plugin = "capa"'
        if file_path:
            plugin_f += f' AND filename = "{escape_filter_value(file_path)}"'
        try:
            # get_documents() does NOT accept a search query `q`; full-text
            # goes through search() (which supports filter) instead.
            if q:
                res = index.search(q, {
                    "filter": f"{source_f} AND {plugin_f}",
                    "offset": offset,
                    "limit": limit,
                })
            else:
                res = index.get_documents({
                    "filter": f"{source_f} AND {plugin_f}",
                    "offset": offset,
                    "limit": limit,
                })
        except Exception:
            logger.warning("capa results query failed for source %s",
                           id_source, exc_info=True)
            return Response({"total": 0, "hits": []})

        return Response({
            # search() returns .estimatedTotalHits; get_documents() returns .total
            "total": getattr(res, "total", None) or getattr(res, "estimatedTotalHits", 0),
            "hits": meili_records_to_dicts(res),
        })


class SourceCapaReport(BaseApiView):
    """GET /sources/<id>/capa/report?file_path=<path>

    Returns the RAW capa JSON document for one analysed sample as a
    downloadable attachment. capa keeps no state between runs (the task
    indexes only per-rule summaries into Meili), so the report is
    regenerated by re-running capa on the sample. Admin/analyst only.
    """

    permission_classes = BaseApiView.permission_classes + [IsAdminOrAnalyst]

    def get(self, request, id_source):
        src = get_source_or_404(self, id_source)
        if isinstance(src, Response):
            return src

        file_path = (request.query_params.get("file_path") or "").strip()
        if not file_path:
            return self.bad_request("file_path is required")
        from pathlib import PurePosixPath
        suffix = PurePosixPath(file_path).suffix.lower()
        if suffix not in CAPA_SAMPLE_EXTENSIONS:
            return self.bad_request(
                f"'{suffix or 'no extension'}' is not a capa-eligible "
                f"executable")

        disk = DissectEngine(src)
        try:
            entry = disk.get_file_no_open(file_path)
            stream = entry.open()
        except Exception:
            return self.not_found("File not found in the evidence image")

        from capa.engine import run_analysis
        try:
            report = run_analysis(stream)
        except Exception as exc:
            logger.warning("capa report regeneration failed for %s / %s",
                           id_source, file_path, exc_info=True)
            return self.bad_request(f"capa report unavailable: {exc}")

        name = PurePosixPath(file_path).name
        payload = json.dumps(report, indent=2, default=str).encode()
        response = HttpResponse(payload, content_type="application/json")
        response["Content-Disposition"] = f'attachment; filename="capa_{name}.json"'
        return response
