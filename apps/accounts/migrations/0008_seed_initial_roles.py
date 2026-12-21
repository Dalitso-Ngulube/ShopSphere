from django.db import migrations

ROLE_PERMISSIONS = {
    "Administrator": [
        ("manage_inventory", "Can manage inventory"),
        ("manage_orders", "Can manage orders"),
    ],
    "Inventory Manager": [
        ("manage_inventory", "Can manage inventory"),
    ],
    "Order Manager": [
        ("manage_orders", "Can manage orders"),
    ],
}


def create_initial_roles(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")

    database = schema_editor.connection.alias

    user_content_type, _ = ContentType.objects.using(database).get_or_create(
        app_label="accounts",
        model="user",
    )

    for role_name, permission_definitions in ROLE_PERMISSIONS.items():
        group, _ = Group.objects.using(database).get_or_create(
            name=role_name,
        )

        for codename, permission_name in permission_definitions:
            permission, _ = Permission.objects.using(database).get_or_create(
                content_type=user_content_type,
                codename=codename,
                defaults={"name": permission_name},
            )

            group.permissions.add(permission)


def remove_initial_roles(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")

    database = schema_editor.connection.alias

    for role_name, permission_definitions in ROLE_PERMISSIONS.items():
        group = Group.objects.using(database).filter(name=role_name).first()

        if group is None:
            continue

        for codename, _ in permission_definitions:
            permission = (
                Permission.objects.using(database)
                .filter(
                    content_type__app_label="accounts",
                    content_type__model="user",
                    codename=codename,
                )
                .first()
            )

            if permission is not None:
                group.permissions.remove(permission)

        if not group.permissions.exists() and not group.user_set.exists():
            group.delete()


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0007_alter_user_options"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [
        migrations.RunPython(
            create_initial_roles,
            reverse_code=remove_initial_roles,
        ),
    ]
