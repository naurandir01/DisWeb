from django.db import models
import uuid
from case.models import Case
from source.models import Source

class IOCType(models.Model):
    id_ioctype = models.UUIDField( primary_key = True, default = uuid.uuid4, editable = False)
    ioctype_value = models.CharField(max_length=250,null=True)
    ioctype_description = models.CharField(max_length=250,null=True)
    
    def __str__(self):
        return self.ioctype_value


class IOC(models.Model):
    id_ioc = models.UUIDField( primary_key = True, default = uuid.uuid4, editable = False)
    ioc_type = models.ForeignKey(IOCType,editable=True,on_delete=models.PROTECT)
    ioc_src = models.ForeignKey(Source,editable=True,on_delete=models.PROTECT)
    ioc_case = models.ForeignKey(Case,editable=True,on_delete=models.PROTECT)
    ioc_value = models.CharField(max_length=500,null=True, db_index=True)

    class Meta:
        # Deduplication contract of the STIX importer (importer.py): a
        # re-imported bundle must create nothing. Enforced in the DB so bulk
        # imports can rely on ignore_conflicts instead of N get_or_create.
        constraints = [
            models.UniqueConstraint(
                fields=["ioc_case", "ioc_src", "ioc_type", "ioc_value"],
                name="uniq_ioc_case_src_type_value",
            )
        ]
    def __str__(self):
        return self.ioc_value


