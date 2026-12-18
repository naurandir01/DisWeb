# backend/stix/models.py
"""STIX export bookkeeping.

The exported bundle itself is stored as JSONB so an export remains a
verifiable snapshot of what left the platform (chain-of-custody friendly:
the payload can be re-hashed and compared months later).
"""
import uuid

from django.conf import settings
from django.db import models

from case.models import Case


class StixExport(models.Model):
    id_export = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    export_case = models.ForeignKey(Case, on_delete=models.PROTECT, related_name="stix_exports")
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.PROTECT, related_name="stix_exports",
    )
    object_count = models.PositiveIntegerField(default=0)
    payload = models.JSONField()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"STIX export {self.id_export} ({self.object_count} objects)"
