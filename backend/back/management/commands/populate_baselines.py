# backend/back/management/commands/populate_baselines.py
"""Populate integrity baselines for sources ingested BEFORE sprint 3.

Those sources have no source_hash_sha256: the periodic integrity dispatcher
skips them and manual checks return NO_BASELINE. This command computes and
stores their SHA-256 so they join the normal verification cycle.

IMPORTANT (forensic honesty): the baseline recorded here reflects the
image AS IT IS NOW, not at acquisition time. If in doubt about a source,
re-ingest it instead. Record this caveat in your case notes.
"""
from django.core.management.base import BaseCommand

from source.models import Source
from source.views import compute_source_sha256


class Command(BaseCommand):
    help = ("Compute and store SHA-256 baselines for sources lacking one. "
            "Run after deploying sprint 3 to enroll legacy sources in "
            "periodic integrity verification.")

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true",
                            help="List sources without actually storing hashes.")
        parser.add_argument("--force", action="store_true",
                            help="Overwrite an existing baseline (DANGEROUS: "
                                 "destroys the reference hash). Requires explicit intent.")

    def handle(self, *args, **options):
        qs = Source.objects.all()
        if not options["force"]:
            qs = qs.filter(source_hash_sha256__isnull=True) | qs.filter(source_hash_sha256="")

        targets = [s for s in qs if s.source_hash_sha256 or options["force"]]
        pending = [s for s in qs if not s.source_hash_sha256]

        if options["dry_run"]:
            for s in qs:
                self.stdout.write(f"[dry-run] {s.source_name} ({s.id_source}) "
                                  f"path={s.source_path}")
            self.stdout.write(f"\n{len(list(qs))} source(s) would get a baseline.")
            return

        if not qs:
            self.stdout.write("Nothing to do: every source already has a baseline.")
            return

        ok, skipped, failed = 0, 0, 0
        for s in qs:
            try:
                self.stdout.write(f"Hashing {s.source_name} ... "
                                  f"(this can take minutes on large images)")
                digest = compute_source_sha256(s.source_path)
                if not digest:
                    failed += 1
                    self.stderr.write(f"  no digest returned for {s.id_source}")
                    continue
                s.source_hash_sha256 = digest
                s.source_hash_verified_at = None  # next dispatcher run verifies
                s.save(update_fields=["source_hash_sha256", "source_hash_verified_at"])
                ok += 1
                self.stdout.write(f"  baseline stored: {digest}")
            except FileNotFoundError:
                skipped += 1
                self.stderr.write(f"  evidence file not found, skipped: {s.source_path}")
            except OSError as e:
                failed += 1
                self.stderr.write(f"  unreadable ({e}), source {s.id_source}")
            except Exception:
                failed += 1
                import traceback
                self.stderr.write(traceback.format_exc())

        self.stdout.write(f"\nDone: {ok} baseline(s) stored, "
                          f"{skipped} skipped (missing file), {failed} failed.")
        if pending and not options["force"]:
            self.stdout.write("(sources without any baseline that were successfully "
                              "hashed are now enrolled in periodic verification)")
