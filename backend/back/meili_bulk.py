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
import time
from contextlib import contextmanager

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

# Sortable attributes: Meilisearch does NOT support "*" in
# sortableAttributes (unlike filterable) — sorting requires an explicit,
# closed list of attribute names. Since plugin schemas are dynamic, the
# list is extended incrementally: before each push, update_sortable_attributes
# reads the current sortableAttributes and adds any NEW field seen in the
# documents being indexed.
# Base fields every index must have sortable regardless of documents
# (timestamps drive the timeline grids; source/plugin drive most filters).
BASE_SORTABLE_ATTRIBUTES = ["ts", "source", "plugin"]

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
    # Explicit list ("*" unsupported for sorting). Grown dynamically by
    # update_sortable_attributes as plugins introduce new fields.
    "sortableAttributes": BASE_SORTABLE_ATTRIBUTES,
}


def _iter_doc_fields(doc, prefix=""):
    """Yield the sortable-candidate field names of a document.

    Top-level scalar keys yield their name; nested dict/list fields yield
    dot-paths (Meilisearch sorts on dotted attributes), one level deep to
    avoid exploding the list on deeply nested plugins.
    """
    for key, value in doc.items():
        if isinstance(value, (dict, list)):
            if isinstance(value, dict) and len(value) <= 10:
                for sub in value:
                    yield f"{prefix}{key}.{sub}"
            else:
                yield f"{prefix}{key}"
        else:
            yield f"{prefix}{key}"


# ---- CONCURRENCY FIX ---------------------------------------------------
# Multiple Celery workers (prefork pool, --concurrency=5) index different
# plugins of the SAME case index concurrently. sortableAttributes is grown
# with a read-modify-write; without coordination two workers interleave and
# one's write reverts the other's fields (last-writer-wins on a stale
# snapshot). Meilisearch has no optimistic concurrency on settings, so we
# serialize ALL settings mutations of an index with a cross-process flock
# (workers share the container filesystem), and every writer merges against
# a freshly-read list instead of a snapshot taken earlier.
import fcntl
import os
import tempfile

_settings_lock_dir = os.environ.get("MEILI_LOCK_DIR", tempfile.gettempdir())


@contextmanager
def _index_settings_lock(uid: str, timeout: float = 30.0):
    """Cross-process exclusive lock for an index's settings mutations.

    flock on a per-index lock file — works across the prefork worker
    processes AND across separate processes (backend container vs worker
    container: both talk to the same engine, so the file lives per-host; the
    dominant race — worker-vs-worker — is covered, backend writes are rare
    and short). Best-effort: on lock failure we proceed unlocked rather than
    failing the indexing task (degraded, not broken).
    """
    safe = uid.replace("/", "_")
    lock_path = os.path.join(_settings_lock_dir, f"meili-settings-{safe}.lock")
    try:
        os.makedirs(_settings_lock_dir, exist_ok=True)
    except OSError:
        pass
    fh = open(lock_path, "a")
    acquired = False
    try:
        try:
            deadline = time.monotonic() + timeout
            while True:
                try:
                    fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                    break
                except BlockingIOError:
                    if time.monotonic() > deadline:
                        logger.warning(
                            "Meilisearch: settings lock for '%s' timed out "
                            "after %.0fs — proceeding unlocked", uid, timeout)
                        break
                    time.sleep(0.05)
        except OSError:
            logger.warning("Meilisearch: cannot open lock file for '%s' — "
                           "proceeding unlocked", uid)
        yield
    finally:
        if acquired:
            try:
                fcntl.flock(fh, fcntl.LOCK_UN)
            except Exception:
                pass
        fh.close()


def _wait_settings_task(task, timeout_in_ms: int = 10_000):
    """Block until the engine has APPLIED a settings task (async queue).

    Mandatory inside settings critical sections: without the wait, the next
    writer under the lock reads pre-application settings and its later-queued
    write erases ours. Defensive about SDK shapes (task.task_uid / .uid / dict).
    """
    import time
    # FIX: MeiliSearchClient was referenced but never imported here — every
    # sortable extension crashed in the worker (NameError) since the
    # wait-for-task batch. Late import avoids the circular import
    # (meilisearch_engine imports this module's helpers).
    from back.meilisearch_engine import MeiliSearchClient
    client = MeiliSearchClient.client
    task_uid = getattr(task, "task_uid", None) or getattr(task, "uid", None)
    if task_uid is None and isinstance(task, dict):
        task_uid = task.get("uid") or task.get("taskUid")
    if task_uid is None:
        time.sleep(1.0)  # unknown SDK shape — grace delay
        return
    client.wait_for_task(task_uid, timeout_in_ms=timeout_in_ms, interval_in_ms=50)


def _grow_sortable_once(index, new_fields: set) -> bool:
    """Single attempt: read current sortables FRESH, merge, write, WAIT.

    Returns True when nothing was missing (fast path), False when a write
    was issued, raises on Meili errors. MUST be called under the index lock.

    The WAIT matters: Meilisearch executes update_settings as an ASYNC task
    in its internal queue. Without waiting, the next writer under the lock
    reads settings BEFORE the previous task is applied, merges onto the old
    list, and its write — queued later — silently erases the previous
    writer's fields (a serialized read-modify-write that re-loses data).
    Waiting (client.wait_for_task) inside the critical section makes the
    classic queue-dispatch RMW race impossible.
    """
    current = index.get_settings().get("sortableAttributes", [])
    # Drop the legacy "*" entry: unsupported for sorting, tolerated historically
    current = [f for f in current if f != "*"]
    missing = new_fields.difference(current)
    if not missing:
        return True
    merged = sorted(set(current) | missing)
    task = index.update_settings({"sortableAttributes": merged})
    # Block until the engine HAS applied this update before releasing the lock
    _wait_settings_task(task)
    logger.info("Meilisearch: extended sortableAttributes of '%s' with %s",
                index.uid, sorted(missing))
    return False


def update_sortable_attributes(index, documents):
    """Extend the index's sortableAttributes with fields from `documents`.

    Called with EACH CHUNK before its push. Concurrency-safe: read-merge-write
    runs under the cross-process index lock and retries on transient Meili
    failures (settings updates create async engine tasks; a settings-read can
    momentarily lag a just-submitted update).
    """
    new_fields = set()
    for doc in documents:
        new_fields.update(_iter_doc_fields(doc))
    if not new_fields:
        return
    for attempt in range(3):
        try:
            with _index_settings_lock(index.uid):
                done = _grow_sortable_once(index, new_fields)
            if done:
                return
            return  # write issued — fields are (eventually) in the settings
        except Exception:
            if attempt == 2:
                logger.exception("Meilisearch: failed to extend sortableAttributes "
                                 "of '%s'", index.uid)
                return
            time.sleep(0.5 * (attempt + 1))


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

    CONCURRENCY FIX: the canonical write used to reset sortableAttributes to
    the base list — a worker starting (or self-healing) WHILE another worker
    had grown the list wiped those fields. Now the current sortables are read
    and MERGED (never shrunk), under the same cross-process lock as the
    growth path.
    """
    uid = index.uid
    with _config_lock:
        if uid in _configured_indexes and not force:
            return
        try:
            with _index_settings_lock(uid):
                # Merge: preserve every sortable field already grown by a
                # concurrent/previous indexing run.
                try:
                    current_sortable = index.get_settings().get("sortableAttributes", [])
                except Exception:
                    current_sortable = []
                sortable = sorted(set(current_sortable) | set(BASE_SORTABLE_ATTRIBUTES))
                if "*" in sortable:
                    sortable.remove("*")
                settings = dict(CANONICAL_INDEX_SETTINGS)
                settings["sortableAttributes"] = sortable
                task = index.update_settings(settings)
                # Wait INSIDE the lock: settings updates are async engine
                # tasks — releasing early lets the next writer read a stale
                # list and erase ours (queue-dispatch race).
                _wait_settings_task(task)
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
    Ensures index settings (filterable/sortable) before pushing, and grows
    sortableAttributes with each chunk's new fields (Meilisearch does not
    support "*" for sorting).
    Returns the number of documents pushed.
    """
    ensure_index_settings(index)
    pushed = 0
    chunk = []
    for doc in documents_iterable:
        chunk.append(doc)
        if len(chunk) >= chunk_size:
            update_sortable_attributes(index, chunk)
            _push(index, chunk)
            pushed += len(chunk)
            chunk = []
    if chunk:
        update_sortable_attributes(index, chunk)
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


# Feature (unified timeline): every artefact indexed in <case>_artefacts
# carries a normalized `ts` ISO string so the timeline drill-down chart and
# grid can cover ALL plugins (filesystem stamps already do via
# source_timeline_fs; regf yields `ts` epoch; hayabusa `Timestamp`;
# dissect plugins emit various epoch/date fields).
_TS_CANDIDATES = (
    'ts', 'Timestamp', 'timestamp', 'date', 'Date',
    'firstinsert', 'lastinsert', 'lastlogin', 'lastpasswordset',
    'lastincorrectlogin', 'regfmtime',
)


def normalize_ts(doc: dict) -> None:
    """Ensure a Meilisearch document has a normalized `ts` ISO-8601 string.

    In-place on the given doc. Preference order: an existing `ts` (kept,
    converted to ISO if numeric epoch), then the first recognized date-like
    field. Documents with none are left untouched (they simply won't appear
    in the timeline, like today).
    """
    from datetime import datetime, timezone

    def to_iso(v):
        if v in (None, '', '-'): return None
        if isinstance(v, (int, float)):
            try:
                # Epoch 0 / negative = unset timestamp (NTFS root dirs,
                # registry keys without stamps) — not a real event.
                if float(v) <= 0: return None
                # Sub-second precisions: dissect/timeline plugins emit
                # millis (1e12..), micros (1e15..) or nanos (1e18.., e.g.
                # 1575650940000000000). Reduce to seconds first.
                sec = float(v)
                if sec >= 1e18:
                    sec /= 1e9
                elif sec >= 1e15:
                    sec /= 1e6
                elif sec >= 1e12:
                    sec /= 1e3
                # Epochs come from dissect as UTC seconds
                return datetime.fromtimestamp(sec, tz=timezone.utc)\
                    .strftime('%Y-%m-%dT%H:%M:%SZ')
            except (OverflowError, OSError, ValueError):
                return None
        if isinstance(v, str):
            s = v.strip().replace(' ', 'T', 1)
            if s and s[-1] != 'Z' and '+' not in s[10:] and len(s) > 10:
                # Plain 'YYYY-MM-DDTHH:MM:SS' — treat as UTC
                try:
                    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)\
                        .strftime('%Y-%m-%dT%H:%M:%SZ')
                except ValueError:
                    pass
            try:
                datetime.fromisoformat(s.replace('Z', '+00:00'))
                return s if s.endswith('Z') else s.replace('+00:00', 'Z')
            except ValueError:
                return None
        return None

    if doc.get('ts') is not None:
        iso = to_iso(doc['ts'])
        if iso:
            doc['ts'] = iso
            return
        # Existing ts is garbage (epoch 0/negative, unparsable): drop the key
        # so the doc is excluded from the timeline instead of poisoning it.
        del doc['ts']

    for key in _TS_CANDIDATES[1:]:
        iso = to_iso(doc.get(key))
        if iso:
            doc['ts'] = iso
            return
