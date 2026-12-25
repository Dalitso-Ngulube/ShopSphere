from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser, Group, Permission
from django.test import RequestFactory, TestCase

from apps.accounts.permissions import (
    HasDjangoPermission,
    HasInventoryPermission,
    HasOrderPermission,
)
from apps.accounts.services.roles import ensure_initial_roles


class DjangoPermissionTests(TestCase):
    def setUp(self):
        ensure_initial_roles()

        self.User = get_user_model()
        self.factory = RequestFactory()

        self.inventory_permission = Permission.objects.get(
            content_type__app_label="accounts",
            codename="manage_inventory",
        )
        self.order_permission = Permission.objects.get(
            content_type__app_label="accounts",
            codename="manage_orders",
        )

    def create_user(self, email):
        return self.User.objects.create_user(
            email=email,
            password="SecureTestPassword123!",
        )

    def check_permission(self, permission_class, user):
        request = self.factory.get("/protected/")
        request.user = user

        return permission_class().has_permission(request, None)

    def test_inventory_manager_can_manage_inventory(self):
        user = self.create_user("inventory@example.com")
        group = Group.objects.get(name="Inventory Manager")
        user.groups.add(group)

        self.assertTrue(self.check_permission(HasInventoryPermission, user))

    def test_inventory_manager_cannot_manage_orders(self):
        user = self.create_user("inventory@example.com")
        group = Group.objects.get(name="Inventory Manager")
        user.groups.add(group)

        self.assertFalse(self.check_permission(HasOrderPermission, user))

    def test_order_manager_can_manage_orders(self):
        user = self.create_user("orders@example.com")
        group = Group.objects.get(name="Order Manager")
        user.groups.add(group)

        self.assertTrue(self.check_permission(HasOrderPermission, user))

    def test_order_manager_cannot_manage_inventory(self):
        user = self.create_user("orders@example.com")
        group = Group.objects.get(name="Order Manager")
        user.groups.add(group)

        self.assertFalse(self.check_permission(HasInventoryPermission, user))

    def test_administrator_role_has_both_permissions(self):
        user = self.create_user("administrator@example.com")
        group = Group.objects.get(name="Administrator")
        user.groups.add(group)

        self.assertTrue(self.check_permission(HasInventoryPermission, user))
        self.assertTrue(self.check_permission(HasOrderPermission, user))

    def test_user_can_receive_permission_directly(self):
        user = self.create_user("direct@example.com")
        user.user_permissions.add(self.inventory_permission)

        self.assertTrue(self.check_permission(HasInventoryPermission, user))

    def test_user_can_combine_permissions_from_multiple_groups(self):
        user = self.create_user("multiple@example.com")

        inventory_group = Group.objects.get(name="Inventory Manager")
        order_group = Group.objects.get(name="Order Manager")

        user.groups.add(inventory_group, order_group)

        self.assertTrue(self.check_permission(HasInventoryPermission, user))
        self.assertTrue(self.check_permission(HasOrderPermission, user))

    def test_group_name_without_permission_does_not_grant_access(self):
        user = self.create_user("custom@example.com")
        group = Group.objects.create(name="Inventory Manager Substitute")
        user.groups.add(group)

        self.assertFalse(self.check_permission(HasInventoryPermission, user))

    def test_anonymous_user_is_denied(self):
        self.assertFalse(self.check_permission(HasInventoryPermission, AnonymousUser()))

    def test_superuser_has_both_permissions(self):
        user = self.User.objects.create_superuser(
            email="superuser@example.com",
            password="SecureAdminPassword123!",
        )

        self.assertTrue(self.check_permission(HasInventoryPermission, user))
        self.assertTrue(self.check_permission(HasOrderPermission, user))

    def test_generic_permission_class_requires_permission_configuration(self):
        user = self.create_user("generic@example.com")

        self.assertFalse(self.check_permission(HasDjangoPermission, user))
