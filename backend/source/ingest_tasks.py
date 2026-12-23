# backend/source/ingest_tasks.py
"""Asynchronous evidence ingestion (timeout fix).

The POST /sources/ endpoint used to do EVERYTHING synchronously: open the
Dissect image, enumerate the plugins, stream-hash the whole evidence
(GB-scale) — minutes of CPU/IO inside one HTTP request. Any proxy/browser
watchdog killed it with a timeout even though the backend was still
working.

Now: the request validates the path, creates the Source row in state
REGISTERING and answers 201 immediately. A Celery task performs the rest
and flips the state to READY (or FAILED with a readable reason). The
autolaunch analyses (users) are dispatched at the END of a successful
ingestion.
"""
import logging

from celery import shared_task
from django.db import transaction

from source.models import Source

logger = logging.getLogger(__name__)


@shared_task(bind=True, acks_late=True)
def ingest_source(self, source_id: str, src_path: str, crypt_key: dict | None = None):
    """Complete the registration of a source created by the API view."""
    try:
        src = Source.objects.get(id_source=source_id)
    except Source.DoesNotExist:
        logger.error("ingest_source: source %s vanished before ingestion", source_id)
        return

    try:
        from source.dissect_engine import DissectEngine
        from source.services import compute_source_sha256

        key_type = (crypt_key or {}).get("key_type")
        key_value = (crypt_key or {}).get("value")
        try:
            disk = DissectEngine(path=src_path, key_type=key_type, key_value=key_value)
        except Exception:
            # Same visibility rule as before: a wrong key must never degrade
            # silently into an unencrypted open.
            logger.warning(
                "Ingestion: opening %s with the supplied decryption key "
                "failed; retrying without key (unencrypted read)", src_path,
                exc_info=True,
            )
            disk = DissectEngine(path=src_path)

        try:
            sha = compute_source_sha256(src_path)
        except Exception:
            # Hash failure must not block ingestion (previous behaviour)
            sha = None

        with transaction.atomic():
            src.source_name = disk.target.name
            src.source_type = src_path.split(".")[-1]
            src.source_version = disk.target.version
            src.source_os = disk.target.os
            src.source_plugins = disk.get_plugins()
            src.source_hash_sha256 = sha
            src.source_state = Source.SourceState.READY
            src.source_error = None
            src.save()

        # Kick off the auto-launch analyses only once the source is usable.
        from source.autolaunch import autolaunch_plugins
        autolaunch_plugins(src)
        logger.info("Ingestion complete for source %s (state READY)", source_id)

    except Exception as exc:
        with transaction.atomic():
            Source.objects.filter(id_source=source_id).update(
                source_state=Source.SourceState.FAILED,
                source_error=str(exc)[:2000],
            )
        logger.exception("Ingestion FAILED for source %s (%s)", source_id, src_path)
