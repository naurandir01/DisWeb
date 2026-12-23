# backend/task/registry.py
"""Plugin-name -> Celery task registry (ARCH #14).

Breaks the source <-> task import cycle: source/views.py used to import 7
task symbols from task.tasks (which imports views/helpers back). Now the
views look tasks up BY NAME here, and only this module imports task.tasks.

Adding a plugin = one registration line, no new imports in views.
"""
from . import tasks


TASK_REGISTRY = {
    "regf": tasks.source_regf,
    "yara": tasks.source_yara,
    "hayabusa": tasks.source_hayabusa,
    "timeline": tasks.source_timeline,
    "timeline_fs": tasks.source_timeline_fs,
    "directory": tasks.source_directory,
    # dedicated analysis: CAPA static analysis of a PE chosen by the analyst
    "capa": tasks.source_capa,
    # generic plugin runner (all plugins without a dedicated task)
    "plugin": tasks.source_plugin,
}


def get_task(task_type: str):
    """Resolve a registered task callable by type name (None if unknown)."""
    return TASK_REGISTRY.get(task_type)
