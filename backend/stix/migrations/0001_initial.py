# backend/stix/migrations/0001_initial.py
import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("case", "0002_alter_case_case_create_alter_case_case_description_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="StixExport",
            fields=[
                ("id_export", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("object_count", models.PositiveIntegerField(default=0)),
                ("payload", models.JSONField()),
                ("created_by", models.ForeignKey(null=True, blank=True, on_delete=django.db.models.deletion.PROTECT, related_name="stix_exports", to=settings.AUTH_USER_MODEL)),
                ("export_case", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="stix_exports", to="case.case")),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
