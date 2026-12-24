# backend/task/tasks.py
import logging

from celery import shared_task
from celery import Task as CeleryTask
from case.models import Case
from source.dissect_engine import DissectEngine
from artefact.models import Artefact, Timeline
from yaras.models import YaraRule
from source.models import Source
from .models import Task
from artefact.services import add_artefact, add_timeline, add_registry
from django.core.exceptions import ObjectDoesNotExist
from celery.exceptions import Ignore
from django.utils import timezone
from django.db import transaction
from back.meilisearch_engine import MeiliSearchClient
from back.meili_bulk import add_documents_chunked, normalize_ts
import json
import uuid
import hashlib

logger = logging.getLogger(__name__)


class CustomTask(CeleryTask):
    def before_start(self, task_id, args, kwargs):
        """Check if the task already exists before starting it.
        If it exists, raise an Ignore exception to prevent the task from running again.
        Args:
            task_id (str): The ID of the task.
            args (tuple): The positional arguments passed to the task.
            kwargs (dict): The keyword arguments passed to the task.
        """
        params = args[0]
        task_src = Source.objects.get(id_source=params['task_source'])
        task_case = Case.objects.get(id_case=params['task_case'])
        # Check if a task with the same parameters already exists
        # filter().first() rather than get(): historical duplicates exist
        # (pre-uniqueness launches) and get() would blow up with
        # MultipleObjectsReturned instead of proceeding.
        existing = Task.objects.filter(
            task_src=task_src,
            task_case=task_case,
            task_type=params['task_type'],
        ).exclude(
            # FIX (self-match): exclude OUR OWN row — when a historical
            # duplicate exists, filter(...).first() could return either
            # row non-deterministically; matching ourselves made the
            # duplicate check silently pass (race window reopened).
            id_task=task_id
        ).first()
        own_row_exists = Task.objects.filter(id_task=task_id).exists()
        if existing is not None or own_row_exists:
            # Our own row already registered (view pre-created it) → proceed.
            # A row for ANOTHER task id (same src/case/type) → real duplicate
            # launch → Ignore (below). Both fall through to STARTED.
            if existing is not None:
                # Reliability: an Ignore NEVER triggers on_failure, so the
                # row that triggered the ignore stayed PENDING forever.
                # Mark the loser row (ours, freshly created by the racing
                # view) as SUPERSEDED so the UI does not show a frozen
                # PENDING job.
                Task.objects.filter(id_task=task_id).update(
                    task_status="SUPERSEDED"
                )
                raise Ignore(f"Task with ID {task_id} already exists.")
        else:
            Task(
                id_task=task_id,
                task_src=task_src,
                task_case=task_case,
                task_type=params['task_type'],
                task_status="PENDING",  # Set the initial status to PENDING
            ).save()
        # Reliability: from this point the task IS running — reflect it so a
        # crashed worker (whose on_failure never fires) leaves a STARTED row
        # that the reconcile sweep can spot, instead of a lying PENDING.
        Task.objects.filter(id_task=task_id).update(task_status="STARTED")
        return super().before_start(task_id, args, kwargs)

    @staticmethod
    def _finalize(task_id, status):
        """Atomic status transition + realtime event (shared by callbacks).

        update() is a single UPDATE, immune to the read-modify-write race of
        get()+save() when the reconcile sweep runs concurrently.
        """
        updated = Task.objects.filter(id_task=task_id).update(task_status=status)
        if not updated:
            logger.warning("Task with ID %s does not exist (finalize %s).", task_id, status)
            return
        task_instance = Task.objects.get(id_task=task_id)
        try:
            from back.realtime import emit_task_event
            emit_task_event(
                status,
                task_type=task_instance.task_type,
                source_id=task_instance.task_src_id,
                case_id=task_instance.task_case_id,
                task_id=task_id,
            )
        except Exception:
            logger.exception("emit_task_event failed for task %s", task_id)
        return task_instance

    def on_success(self, retval, task_id, args, kwargs):
        task_instance = self._finalize(task_id, "SUCCESS")
        if task_instance is not None:
            logger.info("Task %s (id=%s) SUCCESS on source %s",
                        task_instance.task_type, task_id, task_instance.task_src_id)
        return super().on_success(retval, task_id, args, kwargs)

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        task_instance = self._finalize(task_id, "FAILED")
        if task_instance is not None:
            # Forensic relevance: task failures must be clearly visible in
            # logs (investigator needs to know which analysis could not run)
            logger.error(
                "Task %s (id=%s) FAILED on source %s: %s",
                task_instance.task_type, task_id, task_instance.task_src_id, exc,
            )
        return super().on_failure(exc, task_id, args, kwargs, einfo)


def _artefact_index(task_case):
    """Resolve the Meilisearch artefacts index of a case.

    Single canonical resolver (get_index): reads AND writes always get the
    same uid, whatever app builds the name. Kept as a thin wrapper because
    tasks already imported it everywhere.
    """
    from back.meilisearch_engine import get_index
    return get_index(task_case)


def _stable_doc_id(*parts) -> str:
    """Deterministic document id for Meilisearch artefacts.

    Meilisearch upserts on the primary key, so a STABLE id turns a re-run
    into a replacement instead of a duplicate (uuid4 made every redelivery
    insert a full second copy of the artefacts). Deterministic on
    (source, case, plugin, content) — identical content = same id.
    """
    digest = hashlib.sha256("\x1f".join(str(p) for p in parts).encode()).hexdigest()
    return digest[:32]


def _looks_random_uuid(value) -> bool:
    """True when the id is a random v4 uuid (i.e. ours/not meaningful)."""
    try:
        return uuid.UUID(str(value)).version == 4
    except (ValueError, AttributeError, TypeError):
        return False


# ---------------------------------------------------------------------------
# ARCH (#10): generic task factory.
#
# Every "run a Dissect plugin and index its output" task repeats the same
# pipeline: load Source/Case, open the engine, produce documents, stamp
# source/case/plugin/id-stable, normalize ts, chunked push. A new plugin
# is now ONE small function producing documents plus one factory call —
# the factory owns all reliability machinery (stable ids, chunking).
# ---------------------------------------------------------------------------

class _TaskContext:
    """Loaded once per task run: source, case, engine and doc helpers."""

    def __init__(self, params):
        self.params = params
        self.task_src = Source.objects.get(id_source=params['task_source'])
        self.task_case = Case.objects.get(id_case=params['task_case'])
        self.disk = DissectEngine(self.task_src)

    @property
    def index(self):
        return _artefact_index(self.task_case)

    def finalize_doc(self, doc, plugin_label):
        """Annotate + id-stamp + normalize one document before push."""
        doc['plugin'] = doc.get('plugin', plugin_label)
        doc.setdefault('source', str(self.task_src.id_source))
        doc.setdefault('case', str(self.task_case.id_case))
        # IDEMPOTENCE: content-derived stable id — but respect an id the
        # plugin itself provided (only uuid4 placeholder ids replaced).
        if 'id' not in doc or _looks_random_uuid(doc.get('id')):
            doc['id'] = _stable_doc_id(
                self.task_src.id_source, self.task_case.id_case,
                plugin_label, doc,
            )
        normalize_ts(doc)
        return doc


def _indexing_task(task_type: str, doc_producer, *, generate: bool = False):
    """Build (and register as shared_task) a CustomTask-backed Celery task.

    doc_producer(ctx) returns either a list of documents or, with
    generate=True, a generator of documents (memory-bounded for plugins
    yielding millions of records).
    """

    @shared_task(bind=True, base=CustomTask, name=f"task.tasks.source_{task_type}")
    def _task(self, params):
        ctx = _TaskContext(params)
        # chunked bulk push (works with generators too, so memory stays
        # bounded for plugins yielding millions of records)
        add_documents_chunked(ctx.index, doc_producer(ctx))
        return self.request.id

    return _task


@shared_task(bind=True, base=CustomTask)
def source_hayabusa(self, params):
    """Run the hayabusa tool on the event logs of the image.

    Args:
        params (json): the parameters of the task.

    Returns:
        UUID: id of the task
    """
    task_src = Source.objects.get(id_source=params['task_source'])
    task_case = Case.objects.get(id_case=params['task_case'])

    # FIX (sprint 2): run_hayabusa now returns parsed dicts
    # (each JSONL line is json.loads-ed inside the engine).
    disk = DissectEngine(task_src)
    hayabusa_res = disk.run_hayabusa()

    for art in hayabusa_res:
        art['plugin'] = 'hayabusa'
        art['source'] = str(task_src.id_source)
        art['case'] = str(task_case.id_case)
        # IDEMPOTENCE: stable id (content-derived) instead of uuid4 — a
        # redelivered task REPLACES documents instead of duplicating them.
        art['id'] = _stable_doc_id(task_src.id_source, task_case.id_case,
                                   'hayabusa', art)
        # Feature (unified timeline): normalized ts from hayabusa's Timestamp
        normalize_ts(art)

    # FIX (sprint 2): bulk indexing instead of one HTTP call per document
    add_documents_chunked(_artefact_index(task_case), hayabusa_res)
    return self.request.id


# ARCH: source_photorec stub REMOVED — it was an empty task (returned its
# id, did nothing), never routed, never dispatched. Implement the real
# photorec task here when the feature lands (pattern: source_plugin).


def create_timeline_values(type, values):
    events = []
    match type:
        case 'usb':
            for usb in values:
                events.append({'timeline_ts': usb['firstinsert'], 'timeline_value': f"Serie: {usb['serial']}; Produit: {usb['product']}", 'timeline_type': 'usb_firstinsert', 'id': str(uuid.uuid4())})
                events.append({'timeline_ts': usb['lastinsert'], 'timeline_value': f"Serie: {usb['serial']}; Produit: {usb['product']}", 'timeline_type': 'usb_lastinsert', 'id': str(uuid.uuid4())})
        case 'walkfs':
            for fs in values:
                events.append({'timeline_ts': fs['atime'], 'timeline_value': fs['path'], 'timeline_type': 'atime', 'id': str(uuid.uuid4())})
                events.append({'timeline_ts': fs['btime'], 'timeline_value': fs['path'], 'timeline_type': 'btime', 'id': str(uuid.uuid4())})
                events.append({'timeline_ts': fs['ctime'], 'timeline_value': fs['path'], 'timeline_type': 'ctime', 'id': str(uuid.uuid4())})
                events.append({'timeline_ts': fs['mtime'], 'timeline_value': fs['path'], 'timeline_type': 'mtime', 'id': str(uuid.uuid4())})
        case 'tasks':
            for task in values:
                events.append({'timeline_ts': task['date'], 'timeline_value': task['taskpath'], 'timeline_type': type, 'id': str(uuid.uuid4())})
        case 'browser.history':
            for event in values:
                events.append({'timeline_ts': event['ts'], 'timeline_value': f"url: {event['url']} ; user:{event['username']}", 'timeline_type': type, 'id': str(uuid.uuid4())})
        case 'shellbags':
            for event in values:
                events.append({'timeline_ts': event['regfmtime'], 'timeline_value': f"url: {event['path']} ; user:{event['username']}", 'timeline_type': type, 'id': str(uuid.uuid4())})
        case 'sam':
            for event in values:
                events.append({'timeline_ts': event['lastlogin'], 'timeline_value': event['username'], 'timeline_type': 'lastlogin', 'id': str(uuid.uuid4())})
                events.append({'timeline_ts': event['lastpasswordset'], 'timeline_value': event['username'], 'timeline_type': 'lastpasswordset', 'id': str(uuid.uuid4())})
                events.append({'timeline_ts': event['lastincorrectlogin'], 'timeline_value': event['username'], 'timeline_type': 'lastincorrectlogin', 'id': str(uuid.uuid4())})
    return events


@shared_task(bind=True, base=CustomTask)
def source_timeline(self, params):
    """Run a plugin to create the timeline.

    Args:
        params (json): the parameters of the task:
            task_source: id of the source,
            task_case: id of the case,
            task_type: the plugin name to execute,

    Returns:
        UUID: id of the task
    """
    task_src = Source.objects.get(id_source=params['task_source'])
    task_case = Case.objects.get(id_case=params['task_case'])

    disk = DissectEngine(task_src)
    artefact = disk.run_plugin({'name': params['plugin'], 'params': ''})
    values = create_timeline_values(params['plugin'], artefact)

    # Bulk insert: walkfs emits 4 rows per file (hundreds of thousands of
    # events); one INSERT per row through add_timeline made this task crawl.
    # batch_size keeps parameter counts below PG's 65535 bound.
    # IDEMPOTENCE: a redelivered/retried task previously inserted a FULL
    # duplicate set of rows. The task owns ALL timeline rows of its source
    # for this plugin type, so replacing them makes a re-run converge to the
    # same state (delete inside the insert transaction = atomic refresh).
    timelines = [
        Timeline(
            timeline_type=value['timeline_type'],
            timeline_ts=value['timeline_ts'],
            timeline_src=task_src,
            timeline_case=task_case,
            timeline_value=value['timeline_value'],
        )
        for value in values
        if value['timeline_ts'] is not None
    ]
    timeline_types = {t.timeline_type for t in timelines}
    with transaction.atomic():
        if timeline_types:
            Timeline.objects.filter(
                timeline_src=task_src, timeline_type__in=timeline_types
            ).delete()
        for i in range(0, len(timelines), 5_000):
            Timeline.objects.bulk_create(
                timelines[i : i + 5_000], batch_size=5_000
            )
    return self.request.id


@shared_task(bind=True, base=CustomTask)
def source_regf(self, params):
    """
    Run the regf plugin on a disk and store the result in the table Registry.

    Args:
        params (json): the parameters of the task:
            task_source: id of the source,

    Returns:
        UUID: id of the task
    """
    task_src = Source.objects.get(id_source=params['task_source'])
    task_case = Case.objects.get(id_case=params['task_case'])

    disk = DissectEngine(task_src)
    registry_content = disk.run_plugin_generator(
        {'name': 'regf', 'params': [''], 'case': task_case.id_case, 'source': task_src.id_source}
    )

    index = _artefact_index(task_case)

    def regf_documents():
        for reg in registry_content:
            base = {
                'source': str(task_src.id_source),
                'case': str(task_case.id_case),
                'key': reg['key'],
                'path': reg['path'],
                'plugin': 'regf',
            }
            try:
                doc = {
                    **base,
                    'parent': '\\'.join(reg['path'].split('\\')[:-1]),
                    'value': reg['value'],
                    'name': reg['name'],
                    'datatype': reg['datatype'],
                    'ts': reg['ts'],
                }
            except KeyError:
                doc = {
                    **base,
                    'parent': '\\'.join(reg['path'].split('\\')[:-1]),
                    'value': '-',
                    'name': '-',
                    'datatype': '-',
                    'ts': reg['ts'],
                }
            # IDEMPOTENCE: content-derived stable id (see _stable_doc_id)
            doc['id'] = _stable_doc_id(task_src.id_source, task_case.id_case,
                                       'regf', doc)
            yield doc

    # FIX (sprint 2): chunked bulk push — registry dumps easily reach
    # hundreds of thousands of values
    add_documents_chunked(index, regf_documents())
    return self.request.id


# ARCH (#10): the three uniform "run engine -> produce docs -> stable id ->
# chunked push" tasks are built by the _indexing_task factory; only their
# DOC PRODUCTION differs. source_hayabusa / source_regf / source_timeline /
# source_timeline_fs keep dedicated bodies (extra pipelines: hayabusa
# binary, SQL writer, recursive walk) — forcing them into the factory
# would hide their specifics behind flags.


def _plugin_docs(ctx):
    """Generic plugin runner: stream the plugin's record generator."""
    plugin_name = ctx.params['task_type']
    # PREFETCH (compact mode): without --compact the plugin yields one record
    # PER (run date x linked file) — the user-facing count explodes. Compact
    # yields ONE record per prefetch entry with the aggregated fields the
    # master/detail view needs (ts, filename, linkedfiles, runcount).
    plugin_args = ctx.params.get('params')
    if plugin_name == 'prefetch' and not any('--compact' in str(a) for a in (plugin_args or []) if a):
        plugin_args = ['--compact']
    plugin_resultat = ctx.disk.run_plugin_generator(
        {
            'name': plugin_name,
            'params': plugin_args,
            'case': ctx.task_case.id_case,
            'source': ctx.task_src.id_source,
        }
    )
    for doc in plugin_resultat:
        yield ctx.finalize_doc(doc, plugin_name)


def _yara_docs(ctx):
    task_yara = YaraRule.objects.get(id_yararule=ctx.params['yara_rule'])
    res = ctx.disk.run_plugin(
        {
            'name': 'yara',
            'params': ['-r', task_yara.yararule_path, '-m', str(ctx.params['yara_size'])],
            'case': ctx.task_case.id_case,
            'source': ctx.task_src.id_source,
        }
    )
    for doc in res:
        # include the rule identity in the stable id (same file matched by
        # two rules must stay two distinct documents)
        if 'id' not in doc or _looks_random_uuid(doc.get('id')):
            doc['id'] = _stable_doc_id(ctx.task_src.id_source, ctx.task_case.id_case,
                                       'yara', task_yara.id_yararule, doc)
        yield ctx.finalize_doc(doc, 'yara')


def _directory_docs(ctx):
    directory_content = ctx.disk.get_directory_content(
        path=ctx.params['directory'], case=ctx.task_case.id_case,
        source=ctx.task_src.id_source,
    )
    for doc in directory_content:
        yield ctx.finalize_doc(doc, 'directory')


source_plugin = _indexing_task("plugin", _plugin_docs, generate=True)
source_yara = _indexing_task("yara", _yara_docs, generate=True)
source_directory = _indexing_task("directory", _directory_docs)


@shared_task(bind=True, base=CustomTask)
def source_capa(self, params):
    """Run CAPA static analysis on ONE PE selected by the analyst.

    Args:
        params: {task_source, task_case, task_type='capa', task_status,
                 file_path} — file_path is the evidence path of the PE.

    Produces one Meili doc per matched capa rule:
        {id, source, case, plugin='capa', filename, sha256, rule_name,
         namespace, attck[], mbc[], scope, severity?, ts}
    Idempotent: stable ids make a re-run replace the previous results.
    """
    import hashlib
    import os

    from capa import engine as capa_engine

    task_src = Source.objects.get(id_source=params['task_source'])
    task_case = Case.objects.get(id_case=params['task_case'])
    file_path = params.get('file_path')

    disk = DissectEngine(task_src)
    # Pull the PE out of the image (streamed to a tmpfile by the engine).
    try:
        pe = disk.get_file(file_path)
        report = capa_engine.run_analysis(pe)
    finally:
        try:
            pe.close()
        except Exception:
            pass

    # Hash the evidence ONCE (cheap vs capa itself): sample identity is
    # what links capa findings across analyses.
    hasher = hashlib.sha256()
    entry = disk.get_file_no_open(file_path)
    f = entry.open()
    try:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            hasher.update(chunk)
    finally:
        f.close()
    sha256 = hasher.hexdigest()

    try:
        mtime = entry.stat().st_mtime
    except Exception:
        mtime = None

    base = {
        'source': str(task_src.id_source),
        'case': str(task_case.id_case),
        'plugin': 'capa',
        'filename': file_path,
        'sha256': sha256,
    }
    docs = []
    for rule_name, match in (report.get('rules') or {}).items():
        meta = match.get('meta') or {}
        # capa JSON v6+: matches is a list of [scope, {loc: [...]}]
        match_locs = []
        for entry in (match.get('matches') or []):
            try:
                _scope, locs = entry
                match_locs.append(str(locs)[:200])
            except Exception:
                continue
        doc = {
            **base,
            'rule_name': rule_name,
            'namespace': meta.get('capa/namespace') or '',
            # capa v10 standalone JSON emits plain 'attack'/'mbc' keys; older
            # capa-py reports used 'capa/att&ck'. Accept both.
            'attck': meta.get('attack') or meta.get('capa/att&ck') or [],
            'mbc': meta.get('mbc') or meta.get('capa/mbc') or [],
            'maec': meta.get('maec') or meta.get('capa/maec') or [],
            'scope': meta.get('capa/scope') or '',
            'authors': meta.get('capa/author') or '',
            'examples': meta.get('capa/example') or [],
            'lib': bool(meta.get('capa/lib', False)),
            'match_count': len(match.get('matches') or []),
            'matches_sample': match_locs[:20],
            # ts: PE last-write time when the FS layer exposes it, else epoch
            'ts': mtime or 0,
        }
        doc['id'] = _stable_doc_id(task_src.id_source, task_case.id_case,
                                   'capa', file_path, rule_name)
        normalize_ts(doc)
        docs.append(doc)

    # Sorting/searching on the frontend: make these sortable-able keys.
    add_documents_chunked(_artefact_index(task_case), docs)
    return self.request.id


@shared_task(bind=True, base=CustomTask)
def source_timeline_fs(self, params):
    task_src = Source.objects.get(id_source=params['task_source'])
    task_case = Case.objects.get(id_case=params['task_case'])
    disk = DissectEngine(task_src)

    # PERF FIX (recursive walk): the previous implementation re-queued a
    # Celery task per subdirectory — meaning one Redis round-trip, ONE FULL
    # RE-OPEN OF THE DISK IMAGE (Target.open is expensive: volumes, mount,
    # keychain) AND one Task DB row per directory. On a 10k-directory image
    # that dominated the runtime. Now: a single worker walks the whole tree
    # iteratively (explicit stack), reusing the one opened target, pushing
    # documents per directory (chunked pushes keep memory bounded).
    index = _artefact_index(task_case)

    visited = set()
    remaining = [params['task_path']]
    while remaining:
        path = remaining.pop()
        # Metadata-only walk — no hashing, no libmagic sniffing.
        fs = disk.get_directory_content(
            path=path, case=task_case.id_case, source=task_src.id_source,
            with_hashes=False,
        )

        documents = []
        for entry in fs:
            for prefix, ts_key in (('A', 'atime'), ('B', 'btime'), ('C', 'ctime'), ('M', 'mtime')):
                doc = {
                    'plugin': prefix,
                    'ts': entry[ts_key],
                    'source': str(task_src.id_source),
                    'case': str(task_case.id_case),
                    'path': entry['path'],
                }
                # FIX (nanosecond timestamps): the timeline plugin emits epochs
                # in NANOSECONDS (1575650940000000000) — normalize_ts reduces
                # them to an ISO string the grid/chart can parse.
                normalize_ts(doc)
                # IDEMPOTENCE: content-derived stable id (source, case,
                # stamp-type, path, ts) — a redelivered walk REPLACES its
                # documents instead of duplicating the whole tree.
                doc['id'] = _stable_doc_id(task_src.id_source, task_case.id_case,
                                           prefix, entry['path'], doc['ts'])
                documents.append(doc)
            # LOOP GUARD: Windows junctions/symlinks ("Application Data",
            # "All Users", "SendTo"…) report is_dir()==True but RE-PARENT to
            # ancestors -> descending into them loops forever, re-indexing
            # the same entries forever with fresh UUIDs (that is what
            # saturated Meilisearch). Links are indexed themselves (their
            # 4 timestamps are forensically relevant) but NEVER descended.
            if entry['type'] == 'drc' and not entry.get('islink'):
                if entry['path'] in visited:
                    logger.warning(
                        "FS timeline: cycle detected at %s (already visited), skipped",
                        entry['path'])
                    continue
                visited.add(entry['path'])
                remaining.append(entry['path'])

        add_documents_chunked(index, documents)
        logger.info("FS timeline: processed %s (%d entries)", path, len(fs))

    return self.request.id
