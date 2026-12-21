from rest_framework.permissions import BasePermission


class HasDjangoPermission(BasePermission):
    """
    Require an authenticated user to have a specific Django permission.
    """

    permission_required = None

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        if not self.permission_required:
            return False

        return user.has_perm(self.permission_required)


class HasInventoryPermission(HasDjangoPermission):
    """
    Require permission to manage inventory.
    """

    permission_required = "accounts.manage_inventory"


class HasOrderPermission(HasDjangoPermission):
    """
    Require permission to manage orders.
    """

    permission_required = "accounts.manage_orders"
