import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("accounts", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="AuditLog",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "actor_email_snapshot",
                    models.EmailField(blank=True, max_length=254),
                ),
                (
                    "action",
                    models.CharField(db_index=True, max_length=100),
                ),
                (
                    "object_type",
                    models.CharField(max_length=100),
                ),
                (
                    "object_id",
                    models.CharField(max_length=100),
                ),
                (
                    "before",
                    models.JSONField(blank=True, null=True),
                ),
                (
                    "after",
                    models.JSONField(blank=True, null=True),
                ),
                (
                    "ip_address",
                    models.GenericIPAddressField(blank=True, null=True),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, db_index=True),
                ),
                (
                    "actor",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="audit_logs",
                        to="accounts.user",
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at", "-id"],
            },
        ),
    ]
