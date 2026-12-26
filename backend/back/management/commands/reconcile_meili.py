# backend/back/management/commands/reconcile_meili.py
"""Delete orphaned Meilisearch artefact indexes (evidence retention).

Deleting a case purges its Meili index (case/views.py) and deleting a
source purges its docs (source/views.py) — but if the Meilisearch call
fails at that moment (engine down, timeout), the DB rows are gone while
the index (or its documents) survive: DELETED EVIDENCE stays searchable.
This janitor closes that gap:

    python manage.py reconcile_meili [--dry-run]

It compares every "<case>_artefacts" index in Meilisearch against the
live Case table and destroys indexes whose case no longer exists. For
surviving cases it drops documents pointing at deleted sources
(plugin/source fields referencing a Source that is gone).

Run it periodically via Celery Beat (see back/tasks.py).
"""
from django.core.management.base import BaseCommand

class Command(BaseCommand):
    help = ("Destroy Meilisearch indexes/documents belonging to deleted "
            "cases or sources (failed purge during delete).")

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        from case.models import Case
        from source.models import Source
        from back.meilisearch_engine import MeiliSearchClient, index_uid, _wait_for_task

        dry = options["dry_run"]
        client = MeiliSearchClient.client

        # 1) Orphaned INDEXES: case deleted, purge failed. Re-check per index
        # at delete time so a case created after the live-set snapshot cannot
        # lose its index.
        live_names = {c.case_name for c in Case.objects.all()}
        for idx in client.get_indexes()["results"]:
            uid = idx.uid
            if not uid.endswith("_artefacts"):
                continue
            case_name = uid[: -len("_artefacts")]
            if case_name in live_names:
                continue
            if dry:
                self.stdout.write(f"[dry-run] would delete index {uid}")
                continue
            client.delete_index(uid)
            self.stdout.write(self.style.WARNING(f"deleted index {uid}"))

        # 2) Orphaned DOCUMENTS: source deleted, doc purge failed/incomplete.
        # Per case index, compare doc (source) values against live sources.
        # NOTE: paginate with offset/limit ONLY — Meilisearch rejects a query
        # combining `page` with `limit`. And collect-orphan-sources FIRST,
        # delete AFTER: deleting docs mid-pagination shifts forward pages
        # and skips orphans.
        # ROBUSTNESS: the index for a live case can legitimately not exist
        # yet (created lazily on first artefact) — skip cleanly instead of
        # crashing the sweep.
        live_sources = {str(s.id_source) for s in Source.objects.all()}
        for case in Case.objects.all():
            uid = index_uid(case)
            index = MeiliSearchClient.client.index(uid)
            try:
                index.fetch_info()
            except Exception:
                continue   # index does not exist yet for this case
            offset, stale, limit = 0, set(), 1000
            while True:
                docs = index.get_documents({"offset": offset, "limit": limit})
                results = docs.results
                if not results:
                    break
                for doc in results:
                    # Documents come back as dicts (SDK versions vary — some
                    # wrap them in Document objects that behave like dicts).
                    sid = doc.get("source") if hasattr(doc, "get") else getattr(doc, "source", None)
                    if sid is not None and str(sid) not in live_sources:
                        stale.add(str(sid))
                if len(results) < limit:
                    break
                offset += limit
            for sid in sorted(stale):
                if dry:
                    self.stdout.write(
                        f"[dry-run] would delete docs of source {sid} in {uid}")
                    continue
                task = index.delete_documents({"filter": f'source = "{sid}"'})
                eng._wait_for_task(client, task, timeout_s=120)   # avoid racing successive filters
            if stale:
                self.stdout.write(
                    f"{uid}: {'would clean' if dry else 'cleaned'} "
                    f"{len(stale)} orphaned source(s)")

        if dry:
            self.stdout.write("dry-run: nothing was deleted.")
