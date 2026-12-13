from rest_framework.permissions import SAFE_METHODS, IsAdminUser

from main.core.tools import is_read_only


class IsStaffWriter(IsAdminUser):
    """Staff only; staff in the Viewer group may only read."""

    def has_permission(self, request, view):
        return super().has_permission(request, view) and (
            request.method in SAFE_METHODS or not is_read_only(request.user))
