# backend/back/management/commands/reconcile_tasks.py
"""Close out orphaned analysis tasks (stale PENDING/STARTED rows).

A Celery worker crash between delivery and completion leaves the Task row
PENDING/STARTED forever: neither on_success nor on_failure fires. This
command reconciles those rows against Celery's result backend:

    python manage.py reconcile_tasks [--max-age-minutes 60] [--dry-run]

Rows younger than --max-age-minutes are left alone (they may legitimately
still be running). Every task registered in django-celery-results receives:

  - SUCCESS if Celery reports the task succeeded (callback raced/lost);
  - FAILED if Celery reports a failure (callback lost);
  - FAILED with reason "unknown (no Celery result)" if the row is stale
    beyond the age threshold but Celery has no record at all (message lost
    before delivery, or results flushed).

Schedule it (cron/systemd timer or Celery Beat) right after the periodic
integrity dispatcher.
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from task.models import Task


class Command(BaseCommand):
    help = ("Mark orphaned PENDING/STARTED tasks as FAILED/SUCCESS by "
            "reconciling them against the Celery result backend.")

    def add_arguments(self, parser):
        parser.add_argument("--max-age-minutes", type=int, default=60,
                            help="Only rows older than this are swept "
                                 "(default: 60).")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        from django_celery_results.models import TaskResult

        cutoff = timezone.now() - timedelta(minutes=options["max_age_minutes"])
        stale = Task.objects.filter(
            task_status__in=("PENDING", "STARTED"), create__lt=cutoff
        ).select_related("task_case", "task_src")

        results_by_id = {}
        for tr in TaskResult.objects.filter(
            task_id__in=[str(t.id_task) for t in stale]
        ):
            results_by_id[tr.task_id] = tr

        import back.realtime as realtime
        emit = realtime.emit_task_event

        fixed = 0
        for task in stale:
            tr = results_by_id.get(str(task.id_task))
            if tr is not None and tr.status in ("SUCCESS", "FAILURE"):
                new_status = "SUCCESS" if tr.status == "SUCCESS" else "FAILED"
                reason = f"reconciled from celery state {tr.status}"
            else:
                new_status = "FAILED"
                reason = ("unknown (no Celery result)" if tr is None
                          else f"unknown (celery state {tr.status})")

            if options["dry_run"]:
                self.stdout.write(f"[dry-run] {task.id_task} "
                                  f"({task.task_type}) {task.task_status} "
                                  f"-> {new_status} ({reason})")
                continue

            Task.objects.filter(id_task=task.id_task).update(
                task_status=new_status
            )
            fixed += 1
            logger_msg = (f"Task {task.task_type} (id={task.id_task}) "
                          f"{task.task_status} -> {new_status}: {reason}")
            if new_status == "FAILED":
                self.stderr.write(logger_msg)
            else:
                self.stdout.write(logger_msg)
            try:
                realtime.emit_task_event(
                    new_status,
                    task_type=task.task_type,
                    source_id=task.task_src_id,
                    case_id=task.task_case_id,
                    task_id=str(task.id_task),
                )
            except Exception:
                self.stderr.write(f"emit_task_event failed for {task.id_task}")

        verb = "Would fix" if options["dry_run"] else "Fixed"
        self.stdout.write(f"\n{verb} {fixed} task(s).")
