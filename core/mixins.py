"""Access control shared by the Inventory and Supplier modules.

Owners and staff (from accounts.User.role) may use these pages. Django's own
is_staff flag is still accepted so createsuperuser accounts keep working.
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def is_staff_user(user):
    if not user.is_active:
        return False
    return getattr(user, "role", None) in ("owner", "staff") or user.is_staff


def staff_required(view):
    """Not logged in -> login page. Logged in but a customer -> 403."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not is_staff_user(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return login_required(wrapper)


def permission_required(key):
    """Like staff_required, but the user must also have the given permission
    (the checkboxes the Owner ticks on the Assign Roles page)."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            user = request.user
            if not (is_staff_user(user) and user.has_permission(key)):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return login_required(wrapper)

    return decorator
