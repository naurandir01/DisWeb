# backend/back/meili_bulk.py
"""Bulk indexing helpers for Meilisearch.

The original tasks pushed documents ONE BY ONE
(index.add_documents([record])) — on a 500k-file disk image that means
hundreds of thousands of HTTP round-trips against Meilisearch.

This helper accumulates records in memory and flushes them in chunks
(default 1000 docs per call), reducing indexing time by orders of
magnitude while keeping memory bounded.

It also ensures the index settings (filterable/sortable attributes) are
configured before the first push: Meilisearch rejects `filter` queries
with `invalid_document_filter` unless the attribute is declared
filterable upfront.
"""
import logging
import threading

logger = logging.getLogger(__name__)

DEFAULT_CHUNK_SIZE = 1000

# Attributes used in `filter` expressions. "*" declares EVERY field
# filterable (plus facetSearch on all attribute patterns) — required by the
# dynamic plugin schemas (timeline's `ts`, arbitrary plugin fields…) and
# identical to what case creation sets in case/views.py.
#
# FIX (settings conflict): this list used to be CLOSED (source, plugin,
# case, parent, rule, id) while case creation set ["*"]. Every indexing
# task overwrote the case-creation settings, and fields like `ts` became
# unfilterable -> timeline grid queries failed with invalid_document_filter.
# Single source of truth now: "*" here too, matching case/views.py.
FILTERABLE_ATTRIBUTES = ["*"]

# Facet search on every attribute pattern, mirroring the settings the
# case-creation view applies (CaseIndexSettingsView displays them).
FILTERABLE_ATTRIBUTE_PATTERNS = {
    "attributePatterns": ["*"],
    "features": {
        "facetSearch": True,
        "filter": {"equality": True, "comparison": True},
    },
}

# Sortable attributes: "*" makes every document field sortable, which is
# what the dynamic DataGrids need (plugin result schemas vary widely and
# users expect to sort any column). Sorting on irrelevant fields costs a
# bit of index size but keeps the UX uniform.
SORTABLE_ATTRIBUTES = ["*"]

# Per-process cache: indexes already configured during this worker lifetime.
# Avoids re-sending update_settings on every task (each call costs a Meili
# task and triggers a reindex round-trip on the engine).
_configured_indexes = set()
_config_lock = threading.Lock()


# Canonical index settings — SINGLE SOURCE OF TRUTH, used by:
#   - case creation (case/views.py CasesViews.post)
#   - the indexing worker (ensure_index_settings)
#   - the reconfigure_meili management command (deployment repair)
#   - the query-time self-healing wrapper (back.meilisearch_engine)
#
# Meilisearch doc: "By default, filterableAttributes is empty. Filters do
# not work without first explicitly adding attributes." We declare "*"
# (every field filterable, dynamic plugin schemas included) plus the
# attributePatterns object enabling facetSearch/comparison filters —
# the same shape on every path so no writer can clobber another.
CANONICAL_INDEX_SETTINGS = {
    "filterableAttributes": [
        "*",
        {
            "attributePatterns": ["*"],
            "features": {
                "facetSearch": True,
                "filter": {"equality": True, "comparison": True},
            },
        },
    ],
    # "*" makes every field sortable: dynamic DataGrids need it (plugin
    # result schemas vary and users sort any column)
    "sortableAttributes": ["*"],
}


def ensure_index_settings(index, force: bool = False):
    """Declare filterable/sortable attributes on an index (idempotent).

    Meilisearch requires attributes to be listed as filterable/sortable
    BEFORE they can be used in `filter`/`sort` query parameters. Without
    this, get_documents(filter='source = ... AND ts CONTAINS ...') fails
    with `invalid_document_filter` (HTTP 400).

    Safe to call repeatedly: settings are only sent once per index per
    process (guarded by an in-memory set), UNLESS force=True — used by the
    reconfigure_meili command and the query-time self-healing wrapper to
    repair indexes created/configured before this convention existed.
    """
    uid = index.uid
    with _config_lock:
        if uid in _configured_indexes and not force:
            return
        try:
            # Single atomic update_settings call (one Meili task) applying
            # the canonical settings shared with case creation.
            index.update_settings(CANONICAL_INDEX_SETTINGS)
            _configured_indexes.add(uid)
            logger.info("Meilisearch: configured index '%s' (canonical "
                        "settings, force=%s)", uid, force)
        except Exception:
            # Configuration failure is logged but non-fatal: existing indexes
            # with settings already applied will keep working; a brand-new
            # index failing here will surface the error on the next query,
            # which is loud and traceable.
            logger.exception("Meilisearch: failed to configure index '%s'", uid)


def add_documents_chunked(index, documents_iterable, chunk_size=DEFAULT_CHUNK_SIZE):
    """Consume an iterable of documents and push them to Meilisearch in chunks.

    Accepts lists or generators (Dissect plugin generators can be huge).
    Ensures index settings (filterable/sortable) before pushing.
    Returns the number of documents pushed.
    """
    ensure_index_settings(index)
    pushed = 0
    chunk = []
    for doc in documents_iterable:
        chunk.append(doc)
        if len(chunk) >= chunk_size:
            _push(index, chunk)
            pushed += len(chunk)
            chunk = []
    if chunk:
        _push(index, chunk)
        pushed += len(chunk)
    return pushed


def _push(index, chunk):
    try:
        index.add_documents(chunk, primary_key="id")
    except Exception:
        # Do not kill the whole task for one failed batch: log it and let
        # Celery decide (the task itself continues with remaining chunks).
        # For forensic traceability the error is logged with its content size,
        # not the full payload (could contain sensitive evidence).
        logger.exception("Meilisearch: failed to push batch of %d documents", len(chunk))
        raise
