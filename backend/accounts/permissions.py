"""Role-based permissions shared by all apps.

Usage in a view:  permission_classes = [IsAuthenticated, ReadAnyWriteRoles.of("ADMIN", "MANAGER")]
"""
from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import User

Role = User.Role


class HasRole(BasePermission):
    """Allow access only to users holding one of `roles` (for every method)."""

    roles: tuple = ()

    @classmethod
    def of(cls, *roles):
        return type(f"HasRole_{'_'.join(roles)}", (cls,), {"roles": roles})

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.has_role(*self.roles))


class ReadAnyWriteRoles(HasRole):
    """Any logged-in user can read; only `roles` can create, update or delete."""

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return bool(request.user and request.user.is_authenticated)
        return super().has_permission(request, view)


# Admin passes every role check (User.has_role), so it is not listed below.
IsAdmin = HasRole.of(Role.ADMIN)
IsManager = HasRole.of(Role.MANAGER)
AdminWrite = ReadAnyWriteRoles.of(Role.ADMIN)
ManagersWrite = ReadAnyWriteRoles.of(Role.MANAGER)
