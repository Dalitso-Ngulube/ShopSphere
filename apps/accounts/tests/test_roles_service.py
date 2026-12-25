import pytest
from django.contrib.auth.models import Group, Permission

from apps.accounts.services.roles import ensure_initial_roles


@pytest.mark.django_db
def test_ensure_initial_roles_creates_initial_groups():
    ensure_initial_roles()

    assert (
        Group.objects.filter(
            name__in=[
                "Administrator",
                "Inventory Manager",
                "Order Manager",
            ]
        ).count()
        == 3
    )


@pytest.mark.django_db
def test_ensure_initial_roles_assigns_correct_permissions():
    ensure_initial_roles()

    expected_permissions = {
        "Administrator": {"manage_inventory", "manage_orders"},
        "Inventory Manager": {"manage_inventory"},
        "Order Manager": {"manage_orders"},
    }

    for role_name, expected_codenames in expected_permissions.items():
        group = Group.objects.get(name=role_name)

        actual_codenames = set(group.permissions.values_list("codename", flat=True))

        assert actual_codenames == expected_codenames


@pytest.mark.django_db
def test_ensure_initial_roles_is_idempotent():
    ensure_initial_roles()
    ensure_initial_roles()

    assert (
        Group.objects.filter(
            name__in=[
                "Administrator",
                "Inventory Manager",
                "Order Manager",
            ]
        ).count()
        == 3
    )

    assert (
        Permission.objects.filter(
            content_type__app_label="accounts",
            codename__in=["manage_inventory", "manage_orders"],
        ).count()
        == 2
    )
