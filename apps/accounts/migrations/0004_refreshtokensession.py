import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0003_loginthrottle"),
    ]

    operations = [
        migrations.CreateModel(
            name="RefreshTokenSession",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("family_id", models.UUIDField(db_index=True)),
                ("jti", models.CharField(max_length=255, unique=True)),
                ("expires_at", models.DateTimeField()),
                ("revoked_at", models.DateTimeField(blank=True, null=True)),
                ("replaced_by_jti", models.CharField(blank=True, max_length=255, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="refresh_token_sessions",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "db_table": "accounts_refresh_token_session",
                "ordering": ["-created_at"],
                "indexes": [
                    models.Index(
                        fields=["family_id", "revoked_at"],
                        name="acct_refresh_family_rev_idx",
                    ),
                    models.Index(
                        fields=["user", "created_at"],
                        name="acct_refresh_user_created_idx",
                    ),
                ],
            },
        ),
    ]
