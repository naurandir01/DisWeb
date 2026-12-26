from django.db import models
from case.models import Case
from source.models import Source
# Create your models here.
import uuid

class Task(models.Model):
    """
    Task model to represent a task associated with a case and a source.

    Each task has a unique identifier, creation date, associated case, source, type, and status.
    """
    id_task = models.UUIDField( primary_key = True, default = uuid.uuid4, editable = False)
    create = models.DateTimeField("date published",null=True,blank=True,auto_now_add=True)
    task_case = models.ForeignKey(Case,editable=True,on_delete=models.PROTECT)
    task_src = models.ForeignKey(Source,editable=True,on_delete=models.PROTECT)
    task_type = models.TextField(null=True)
    # PERF: composite (status, create) serves the /tasks monitor queries
    # (ORDER BY create DESC filtered by task_status IN (...)) and
    # (status, type) serves the per-source task-status lookups. The plain
    # index on (create) covers the default unfiltered listing — the
    # composites lead on task_status, so a standalone task_status db_index
    # would be redundant and was dropped.
    task_status = models.CharField(max_length=250, null=True)

    class Meta:
        indexes = [
            models.Index(fields=["create"]),
            models.Index(fields=["task_status", "create"]),
            models.Index(fields=["task_status", "task_type"]),
        ]
    
    def __str__(self):
        return self.task_case.case_name +'/'+self.task_src.source_name+':'+self.task_type

    def to_dict(self):
        # Include human-readable case/source names so the global Tasks
        # panel does not need N lookups per row.
        return {
            "id_task": str(self.id_task),
            "task_type": self.task_type,
            "task_status": self.task_status,
            "create": self.create.isoformat() if self.create else None,
            "task_case": str(self.task_case_id),
            "task_src": str(self.task_src_id),
            "case_name": self.task_case.case_name if self.task_case_id else None,
            "source_name": self.task_src.source_name if self.task_src_id else None,
        }