from rest_framework import permissions

from .models import ROLE_PERMISSIONS, UserRole
from .pos_sessions import get_active_pos_session


class RequirePermission(permissions.BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        user_perms = ROLE_PERMISSIONS.get(request.user.role, [])
        if "*" in user_perms:
            return True
        required_perm = getattr(view, "required_permission", None)
        if not required_perm:
            return False
        return required_perm in user_perms


class RequirePosTerminalSession(permissions.BasePermission):
    """Require a live cashier terminal unlock in addition to normal login."""

    message = "POS is locked. Sign in with your cashier PIN to continue."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if request.user.role != UserRole.CASHIER:
            self.message = "Only cashier accounts can operate a POS terminal."
            return False

        session, error = get_active_pos_session(request)
        if session is None:
            self.message = error or self.message
            return False

        request.pos_session = session
        return True


class RequireCashierPosTerminalSession(permissions.BasePermission):
    """Require a terminal unlock for cashiers while preserving manager receipt access."""

    message = "POS is locked. Sign in with your cashier PIN to continue."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if request.user.role != UserRole.CASHIER:
            return True

        session, error = get_active_pos_session(request)
        if session is None:
            self.message = error or self.message
            return False

        request.pos_session = session
        return True

class RequireAnyPermission(permissions.BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        user_perms = ROLE_PERMISSIONS.get(request.user.role, [])
        if "*" in user_perms:
            return True
        required_perms = set(getattr(view, "required_permissions", []) or [])
        return bool(required_perms.intersection(user_perms))


class RequireMethodPermission(permissions.BasePermission):
    """
    Maps HTTP methods to different permission strings.

    Usage on a view:
        permission_classes = [RequireMethodPermission]
        read_permission = "view_inventory"
        write_permission = "manage_inventory"

    GET/HEAD/OPTIONS use read_permission; POST/PUT/PATCH/DELETE use write_permission.
    """
    SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        user_perms = ROLE_PERMISSIONS.get(request.user.role, [])
        if "*" in user_perms:
            return True

        if request.method in self.SAFE_METHODS:
            required_perm = getattr(view, "read_permission", None)
        else:
            required_perm = getattr(view, "write_permission", None)

        if not required_perm:
            return False
        return required_perm in user_perms
