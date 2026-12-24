# backend/source/_common.py
"""Shared plumbing for the source API modules (split of views.py, ARCH #12).

Not a views module on purpose: importing it must stay cheap and free of
DRF-view coupling beyond BaseApiView helpers.
"""
import uuid

from django.db import transaction

from source.models import Source
from task.models import Task


def get_source_or_404(view, id_source):
    """Fetch a source or produce the view's standard 404 response.

    Replaces the try/except Source.DoesNotExist boilerplate that was
    copy-pasted at the top of EVERY view method.
    """
    try:
        return Source.objects.get(id_source=id_source)
    except Source.DoesNotExist:
        return view.not_found()


def get_task_or_launch(delay_fn, params, src, *, task_type=None):
    """FIX (bug #5): compare the FK to the Source *object*, not the raw UUID.

    Returns the task if it exists, otherwise launches `delay_fn` and
    returns the newly PENDING task.

    `task_type` override: lets a caller store a MORE SPECIFIC task type in
    the Task row (e.g. "capa:C:/path/to/file.exe") than the one in `params`
    (plain "capa", what the registered task expects in its payload). Both
    lookups and the row creation use the effective row type.

    FIX (task_case FK): `params["task_case"]` holds the case UUID as a
    STRING (required: the dict is JSON-serialized to Celery), but the
    Task.task_case FK expects a Case INSTANCE. Assigning the raw string
    raised ValueError on every first task launch (no existing task row).
    We take the Case straight from the already-loaded source — same object,
    zero extra query, source/case consistency guaranteed.
    """
    row_type = task_type or params["task_type"]
    try:
        existing = Task.objects.get(task_src=src, task_type=row_type)
        return existing
    except Task.DoesNotExist:
        # FIX (id coherence): create the Task row FIRST with a known UUID,
        # then send it to Celery with THAT id as task_id. The worker's
        # before_start sees a row carrying its own task_id and proceeds
        # (instead of mistaking it for a duplicate and Ignoring the job —
        # which froze the task in PENDING forever). on_success/on_failure
        # also find the row through the Celery id.
        # RELIABILITY (TOCTOU): two concurrent POSTs can both pass the
        # DoesNotExist branch and double-launch the analysis. select_for_
        # update serializes the check+create under the row lock.
        with transaction.atomic():
            existing = (
                Task.objects.select_for_update()
                .filter(task_src=src, task_type=row_type).first()
            )
            if existing is not None:
                return existing
            task_id = uuid.uuid4()
            task = Task(
                id_task=task_id,
                task_src=src,
                task_case=src.source_case,
                task_type=row_type,
                task_status="PENDING",
            )
            task.save()
            # Keep a pending result row so the reconcile sweep can find the
            # task even if the broker send fails right after (no message).
            # RELIABILITY (broker down): a failed apply_async must NOT
            # destroy the row — the reconcile sweep re-enqueues PENDING rows
            # with no celery result. The failure is logged, not raised.
            try:
                delay_fn.apply_async([params], task_id=str(task_id))
            except Exception:
                import logging
                logging.getLogger(__name__).warning(
                    "Broker unavailable: task %s (%s) stays PENDING and will "
                    "be re-enqueued by reconcile_tasks",
                    task_id, params.get("task_type"), exc_info=True,
                )
            return task


def meili_records_to_dicts(query):
    """Helper: convert MeiliSearch results to plain dicts (was duplicated 6x)."""
    return [vars(res) for res in query.results]


# Hard cap on the number of Meilisearch documents returned in a single
# response (page size and "all results" style queries alike).
MAX_MEILI_PAGE_SIZE = 1000

# Task types served by DEDICATED Celery tasks (task/registry.py) as opposed
# to generic Dissect plugins routed through source_plugin. Used by the
# relaunch view to distinguish validation paths.
DEDICATED_TASK_TYPES = {"hayabusa", "regf", "timeline", "timeline_fs"}
