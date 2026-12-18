# backend/stix/apps.py
from django.apps import AppConfig


class StixConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "stix"
    verbose_name = "STIX export"
