# backend/back/meilisearch_engine.py
"""Meilisearch client access + query-time self-healing.

The raw `Client` from the SDK is still exposed as MeiliSearchClient.client
(legacy callers), but ALL query paths should go through get_index(), which
repairs stale index settings on the fly.

WHY: Meilisearch ships every new index with an EMPTY filterableAttributes
list ("Filters do not work without first explicitly adding attributes").
Indexes created before the canonical-settings convention, or configured
then reset, reject every filtered query with invalid_document_filter
(HTTP 400). Instead of failing the analyst's request, we detect that
error, push the canonical settings, wait for the engine to apply them,
and retry the query ONCE.
"""
import logging

from meilisearch import Client
from meilisearch.errors import MeilisearchApiError

from back.keyconfig import MeiliSearch
from back.meili_bulk import CANONICAL_INDEX_SETTINGS

logger = logging.getLogger(__name__)


class MeiliSearchClient:
    client = Client(MeiliSearch.MEILI_HOST, MeiliSearch.MEILI_MASTER_KEY)


# Marker raised by Meilisearch when a filter uses an undeclared attribute
_INVALID_FILTER_CODE = "invalid_document_filter"


def _is_invalid_filter_error(exc: Exception) -> bool:
    """Robust across SDK versions: recent releases expose `.code`, but the
    installed one embeds the code in the message string only (see the
    invalid_document_filter traceback: `MeilisearchApiError(str(err), request)`)."""
    if getattr(exc, "code", "") == _INVALID_FILTER_CODE:
        return True
    return (
        isinstance(exc, MeilisearchApiError)
        and _INVALID_FILTER_CODE in str(exc)
    )


def _wait_for_task(client, task, timeout_s: float = 15.0):
    """Wait for a settings task so the retry happens AFTER the engine
    applied the new filterable attributes (update is asynchronous).

    Defensive about attribute names across SDK versions (task_uid / uid /
    get_task returning Task or dict)."""
    import time
    task_uid = getattr(task, "task_uid", None) or getattr(task, "uid", None)
    if task_uid is None:
        # Unknown SDK shape: cannot poll, give the engine a short grace delay
        time.sleep(1.0)
        return True
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        current = client.get_task(task_uid)
        status = getattr(current, "status", None) \
            or (current.get("status") if isinstance(current, dict) else None)
        if status in ("succeeded", "failed"):
            return status == "succeeded"
        time.sleep(0.25)
    return False


def index_uid(case) -> str:
    """Canonical uid of a case's artefacts index: '<case_name>_artefacts'.

    The SINGLE source of truth for building the name — every reader/writer
    (views, tasks, management command) must go through index_uid/get_index.
    """
    return (case if isinstance(case, str) else case.case_name) + "_artefacts"


def get_index(case: "Case"):
    """Resolve the canonical artefacts index of a case.

    Ensures the index carries the canonical settings BEFORE returning it
    (fire-and-forget for new indexes; the self-healing query path below
    covers the rare race where a query races a settings push).

    Accepts a Case instance (preferred) or an index uid string (legacy).
    """
    return MeiliSearchClient.client.index(index_uid(case))


def query_documents(case, params: dict):
    """Run index.get_documents(params) with invalid_document_filter
    self-healing: on that precise error, push canonical settings, wait for
    the engine, retry ONCE. Any other error propagates unchanged."""
    index = get_index(case)
    try:
        return index.get_documents(params)
    except Exception as exc:
        if not _is_invalid_filter_error(exc):
            raise
        logger.warning(
            "Meilisearch: index '%s' rejected a filter (attribute not "
            "filterable) — pushing canonical settings and retrying once",
            index.uid,
        )
        # CONCURRENCY FIX: the bare canonical write used to RESET
        # sortableAttributes to the base list, wiping fields grown by
        # concurrent indexing runs. Merge with the current list instead
        # (under the same cross-process lock as the growth path) so this
        # repair can only ever ADD attributes, never remove them.
        from back.meili_bulk import _index_settings_lock, BASE_SORTABLE_ATTRIBUTES
        with _index_settings_lock(index.uid):
            try:
                current_sortable = index.get_settings().get("sortableAttributes", [])
            except Exception:
                current_sortable = []
            merged = sorted(
                {f for f in (set(current_sortable) | set(BASE_SORTABLE_ATTRIBUTES)) if f != "*"}
            )
            settings = dict(CANONICAL_INDEX_SETTINGS)
            settings["sortableAttributes"] = merged
            task = index.update_settings(settings)
        # Wait INSIDE the lock: settings updates are async engine tasks —
        # releasing early lets the next writer read a stale list and erase
        # ours (queue-dispatch race).
        from back.meili_bulk import _wait_settings_task
        _wait_settings_task(task)
        if not _wait_for_task(MeiliSearchClient.client, task):
            raise
        return index.get_documents(params)
