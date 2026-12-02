"""Role-based permissions shared by all apps.

Usage in a view:  permission_classes = [IsAuthenticated, ReadAnyWriteRoles.of("ADMIN", "MANAGER")]
"""
from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import User

Role = User.Role


class IsInternal(BasePermission):
    """Signed-in company staff. Default for every API view (settings.py), so external Supplier
    accounts can only reach the endpoints that explicitly allow them (the supplier portal)."""

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_internal)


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
            return IsInternal().has_permission(request, view)
        return super().has_permission(request, view)


class RoleMatrix(BasePermission):
    """Different roles for reading and writing: RoleMatrix.of(read=(...), write=(...))."""

    read: tuple = ()
    write: tuple = ()

    @classmethod
    def of(cls, read, write=()):
        return type("RoleMatrix", (cls,), {"read": tuple(read), "write": tuple(write)})

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        return user.has_role(*(self.read if request.method in SAFE_METHODS else self.write))


# Admin passes every role check (User.has_role), so it is not listed below.
# Logistics Manager = MANAGER, Warehouse Staff = STOREKEEPER, Procurement Officer = PROCUREMENT,
# Dispatch Staff = DISPATCHER.
IsAdmin = HasRole.of(Role.ADMIN)
IsManager = HasRole.of(Role.MANAGER)
IsWarehouse = HasRole.of(Role.STOREKEEPER)
IsProcurement = HasRole.of(Role.PROCUREMENT)
IsDispatch = HasRole.of(Role.DISPATCHER)
IsSupplier = HasRole.of(Role.SUPPLIER)
AdminWrite = ReadAnyWriteRoles.of(Role.ADMIN)
ManagersWrite = ReadAnyWriteRoles.of(Role.MANAGER)
