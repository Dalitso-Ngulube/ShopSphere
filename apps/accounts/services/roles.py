from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.db import transaction

INITIAL_ROLES = {
    "Administrator": {
        "manage_inventory",
        "manage_orders",
    },
    "Inventory Manager": {
        "manage_inventory",
    },
    "Order Manager": {
        "manage_orders",
    },
}

INITIAL_PERMISSIONS = {
    "manage_inventory": "Can manage inventory",
    "manage_orders": "Can manage orders",
}


def ensure_initial_roles(using=None):
    """
    Ensure the initial ShopSphere roles and their permissions exist.

    This operation is idempotent: calling it repeatedly does not
    create duplicate groups or permissions.

    The operation uses one database transaction so partial provisioning
    cannot leave the database in an inconsistent state.
    """
    User = get_user_model()
    database = using or User.objects.db

    with transaction.atomic(using=database):
        content_type = ContentType.objects.db_manager(database).get_for_model(User)

        permissions = {}

        for codename, permission_name in INITIAL_PERMISSIONS.items():
            permission, _ = Permission.objects.using(database).get_or_create(
                content_type=content_type,
                codename=codename,
                defaults={"name": permission_name},
            )
            permissions[codename] = permission

        for role_name, permission_codenames in INITIAL_ROLES.items():
            group, _ = Group.objects.using(database).get_or_create(
                name=role_name,
            )

            group.permissions.set([permissions[codename] for codename in permission_codenames])
