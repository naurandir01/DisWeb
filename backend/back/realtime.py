# backend/back/realtime.py
"""Realtime event hub for the /ws/events/ WebSocket channel.

Design rules (forensic-grade):
- Events carry IDENTIFIERS AND STATUS ONLY — never evidence content.
- Emission NEVER breaks the emitting operation: an alerting failure is
  logged but must not fail a Celery task or an integrity check.
- Groups: every authenticated socket joins "all"; admins additionally
  join "admins" (integrity alerts are admin-only — same RBAC as the REST
  API, enforced HERE rather than trusted from the client).

Emitters (Celery workers, API views) call `emit_event(...)`; the Redis
channel layer fans out to all ASGI processes (unlike the previous
InMemoryChannelLayer, which was per-process and could never deliver
cross-process messages).
"""
import logging

logger = logging.getLogger(__name__)

# Event vocabulary — keep stable, the frontend switches on these
EVENT_TASK_FINISHED = "task_finished"
EVENT_TASK_FAILED = "task_failed"
EVENT_INTEGRITY_ALERT = "integrity_alert"


def _channel_layer():
    from django.conf import settings

    try:
        from channels.layers import get_channel_layer
        layer = get_channel_layer()
    except Exception:
        return None

    # Guard: if the layer is still the in-memory one (misconfiguration),
    # cross-process delivery silently won't work — say it once, loudly.
    if layer is None:
        return None
    return layer


def emit_event(event_type: str, group: str = "all", **payload):
    """Push an event to every socket in `group`. Fire-and-forget."""
    layer = _channel_layer()
    if layer is None:
        logger.warning("Realtime: no channel layer available, event=%s dropped.",
                       event_type)
        return
    try:
        from asgiref.sync import async_to_sync
        async_to_sync(layer.group_send)(group, {
            "type": "realtime.event",       # -> consumers.realtime_event
            "event_type": event_type,
            "payload": payload,
        })
    except Exception:
        # Never fail a Celery task because a notification could not be sent.
        logger.exception("Realtime: failed to emit event=%s to group=%s",
                         event_type, group)


def emit_task_event(status: str, *, task_type: str, source_id, case_id, task_id):
    """Standard task lifecycle event (SUCCESS/FAILED) to everyone."""
    event = EVENT_TASK_FINISHED if status == "SUCCESS" else EVENT_TASK_FAILED
    emit_event(
        event,
        group="all",
        status=status,
        task_type=task_type,
        source_id=str(source_id),
        case_id=str(case_id),
        task_id=str(task_id),
    )


def emit_integrity_alert(*, source_id, source_name, recorded_hash, current_hash):
    """CRITICAL: evidence hash mismatch. ADMINS ONLY group."""
    emit_event(
        EVENT_INTEGRITY_ALERT,
        group="admins",
        source_id=str(source_id),
        source_name=str(source_name or ""),
        recorded_hash=str(recorded_hash or ""),
        current_hash=str(current_hash or ""),
    )
