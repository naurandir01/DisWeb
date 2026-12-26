from celery import Celery
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "back.settings")

app = Celery("back")

app.config_from_object("django.conf:settings", namespace="CELERY")

app.conf.task_track_started = True

# Periodic tasks (sprint 3): evidence integrity dispatcher.
# Runs every 15 minutes; the dispatcher itself decides which sources
# are stale according to the admin-configured interval.
app.conf.beat_schedule = {
    "integrity-dispatcher": {
        "task": "task.integrity_tasks.integrity_dispatcher",
        "schedule": 15 * 60,  # seconds
    },
    # RELIABILITY: close out orphaned tasks (worker crashed between
    # delivery and completion — their callbacks never ran). Runs hourly;
    # reconcile_tasks sweeps rows older than its own default (60 min).
    "reconcile-orphaned-tasks": {
        "task": "back.tasks.reconcile_tasks",
        "schedule": 60 * 60,
    },
    # RETENTION: janitor destroying Meili indexes/docs of deleted cases or
    # sources whose purge failed while the engine was unreachable (deleted
    # evidence staying searchable). Cheap no-op when everything is clean.
    "reconcile-meili-orphans": {
        "task": "back.tasks.reconcile_meili",
        "schedule": 24 * 60 * 60,
    },
}
app.autodiscover_tasks()

# autodiscover only registers `<app>/tasks.py` modules. integrity_tasks.py
# is a non-standard module name (chosen to keep periodic integrity separate
# from the heavy analysis tasks): register it explicitly or the worker
# rejects its messages with "Received unregistered task".
app.conf.imports = ("task.integrity_tasks", "source.ingest_tasks")
