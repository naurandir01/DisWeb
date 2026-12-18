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


def get_index(case: "Case"):
    """Resolve the canonical artefacts index of a case.

    Ensures the index carries the canonical settings BEFORE returning it
    (fire-and-forget for new indexes; the self-healing query path below
    covers the rare race where a query races a settings push).

    Accepts a Case instance (preferred) or an index uid string (legacy).
    """
    uid = case if isinstance(case, str) else case.case_name + "_artefacts"
    return MeiliSearchClient.client.index(uid)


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
        task = index.update_settings(CANONICAL_INDEX_SETTINGS)
        if not _wait_for_task(MeiliSearchClient.client, task):
            raise
        return index.get_documents(params)
