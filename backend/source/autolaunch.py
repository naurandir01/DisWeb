# backend/source/autolaunch.py
"""Auto-launch of analyses after a source is ingested.

When a new source is added, some plugins should run automatically so the
case is immediately useful without the analyst launching each one. The
policy lives here (single place to evolve later: settings-driven,
per-case overrides, OS-aware defaults…).

Design:
- The plugin MUST be declared by the evidence (src.source_plugins) — an
  autolaunch on a source that lacks the plugin would create a task that
  can never succeed.
- Uses get_task_or_launch, the same idempotent path as manual launches:
  an existing row (any status) short-circuits, so re-ingesting the same
  evidence never double-runs, and a broker outage still leaves a PENDING
  row for the reconcile sweep.
- Failures are logged, NEVER raised: ingestion succeeded, auto-analysis
  is a bonus — the request must not 500 over it.
"""
import logging

from task.registry import get_task

logger = logging.getLogger(__name__)

# Plugins launched automatically when a new source is ingested. Add by
# plugin name (validated against source.source_plugins at dispatch).
AUTO_LAUNCH_PLUGINS = ("users",)


def autolaunch_plugins(src) -> list[str]:
    """Dispatch AUTO_LAUNCH_PLUGINS for this source; returns launched types.

    Generic plugins go through the registered 'plugin' runner (same path
    as SourceArtefact). Idempotent via get_task_or_launch.
    """
    from source._common import get_task_or_launch

    launched = []
    declared = {p.get("name") for p in (src.source_plugins or []) if isinstance(p, dict)}
    for plugin in AUTO_LAUNCH_PLUGINS:
        if plugin not in declared:
            continue
        celery_task = get_task("plugin")
        if celery_task is None:   # registry misconfigured — skip, log
            logger.error("task registry has no 'plugin' entry; autolaunch skipped")
            break
        try:
            task = get_task_or_launch(
                celery_task,
                {
                    "task_source": str(src.id_source),
                    "task_case": str(src.source_case.id_case),
                    "task_type": plugin,
                    "task_status": "PENDING",
                    "params": [""],
                },
                src,
            )
            logger.info("autolaunch %s on %s -> task %s (%s)",
                        plugin, src.id_source, task.id_task, task.task_status)
            launched.append(plugin)
        except Exception:
            # Never fail ingestion over background analysis; reconcile will
            # catch genuinely stuck rows.
            logger.exception("autolaunch of '%s' failed on source %s",
                             plugin, src.id_source)
    return launched
