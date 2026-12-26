# backend/back/tasks.py
"""Shared Celery task registered by autodiscover for the `back` app.

RELIABILITY: hourly sweep closing out orphaned analysis tasks (their
worker crashed between delivery and completion, so on_success/on_failure
never ran). Delegates to the reconcile_tasks management command logic.
"""
import logging

from celery import shared_task
from django.core import management

logger = logging.getLogger(__name__)


@shared_task
def reconcile_tasks():
    try:
        management.call_command("reconcile_tasks")
    except Exception:
        logger.exception("reconcile_tasks sweep failed")
        raise


@shared_task
def reconcile_meili():
    """Daily janitor: destroy Meili indexes/docs of deleted cases/sources
    whose purge failed while the engine was unreachable (deleted evidence
    staying searchable). Failures are logged, not raised — the next run
    retries."""
    try:
        management.call_command("reconcile_meili")
    except Exception:
        logger.exception("reconcile_meili sweep failed")
