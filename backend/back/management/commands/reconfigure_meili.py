# backend/back/management/commands/reconfigure_meili.py
"""Force-apply the canonical Meilisearch settings on every case index.

Run after each deployment (or after any Meilisearch data restore) so no
index keeps stale filterable/sortable attributes:

    python manage.py reconfigure_meili [--dry-run]

Why: Meilisearch creates every index with an EMPTY filterableAttributes
list; filtered queries then fail with invalid_document_filter. The
canonical settings are normally pushed by case creation and by the
indexing worker, but indexes created before that convention (or after a
settings reset / engine restore) stay broken until repaired. This command
is the deployment-time repair path; the query-time self-healing wrapper
(back.meilisearch_engine.query_documents) covers any residual gap.
"""
from django.core.management.base import BaseCommand

from case.models import Case
from back.meilisearch_engine import MeiliSearchClient
from back.meili_bulk import ensure_index_settings


class Command(BaseCommand):
    help = ("Force-apply canonical filterable/sortable settings to every "
            "case's Meilisearch index (deployment repair).")

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true",
                            help="List the indexes without updating anything.")

    def handle(self, *args, **options):
        client = MeiliSearchClient.client
        # Existing indexes that belong to no live case are NOT touched
        # here (list them for awareness, e.g. leftovers of deleted cases).
        try:
            existing_uids = {i.uid for i in client.get_indexes()}
        except Exception:
            existing_uids = set()
            self.stderr.write("Could not list existing indexes — continuing with cases only.")

        case_names = set()
        ok, skipped, failed = 0, 0, 0
        for case in Case.objects.all():
            uid = case.case_name + "_artefacts"
            case_names.add(uid)
            if uid not in existing_uids:
                skipped += 1
                self.stdout.write(f"[skip] {uid}: index does not exist "
                                  f"(no data indexed for this case yet)")
                continue
            if options["dry_run"]:
                self.stdout.write(f"[dry-run] would reconfigure {uid}")
                continue
            try:
                index = client.index(uid)
                ensure_index_settings(index, force=True)
                ok += 1
                self.stdout.write(f"[ok] {uid}: canonical settings pushed")
            except Exception as exc:
                failed += 1
                self.stderr.write(f"[fail] {uid}: {exc}")

        orphans = existing_uids - case_names
        for uid in sorted(orphans):
            self.stdout.write(f"[orphan] {uid}: index exists but no case "
                              f"matches (leftover of a deleted case?) — not touched")

        self.stdout.write(f"\nDone: {ok} reconfigured, {skipped} skipped, "
                          f"{failed} failed, {len(orphans)} orphan(s) listed.")
