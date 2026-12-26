from django.db import models
from case.models import Case
from source.models import Source
import uuid

class Artefact(models.Model):
    id_artefact = models.UUIDField( primary_key = True, default = uuid.uuid4, editable = False)
    artefact_type = models.CharField(max_length=250,null=True)
    artefact_case = models.ForeignKey(Case,on_delete=models.PROTECT)
    artefact_src = models.ForeignKey(Source,on_delete=models.PROTECT,null=True)
    artefact_values = models.JSONField(null=True)

    def __str__(self):
        return self.artefact_src.source_name + '_' + self.artefact_type

class Registry(models.Model):
    id = models.UUIDField( primary_key = True, default = uuid.uuid4, editable = False)
    reg_source = models.ForeignKey(Source,on_delete=models.PROTECT, db_index=True)
    reg_path = models.TextField()
    reg_parent = models.TextField()
    reg_key = models.TextField()
    reg_value = models.TextField()
    reg_ts = models.DateTimeField(db_index=True)

    def __str__(self):
        return self.reg_key

class Timeline(models.Model):
    id = models.UUIDField( primary_key = True, default = uuid.uuid4, editable = False)
    timeline_src = models.ForeignKey(Source,on_delete=models.PROTECT, db_index=True)
    timeline_case = models.ForeignKey(Case,on_delete=models.PROTECT, db_index=True)
    timeline_ts = models.DateTimeField(db_index=True)
    timeline_value = models.CharField(max_length=500)
    timeline_type = models.CharField(max_length=500)

    class Meta:
        # PERF: the timeline grid and drill-down aggregates always filter by
        # case and then slice/order on ts; the composite serves
        # WHERE timeline_case = ? ORDER BY timeline_ts directly.
        indexes = [models.Index(fields=["timeline_case", "timeline_ts"])]

    def __str__(self):
        return self.timeline_value