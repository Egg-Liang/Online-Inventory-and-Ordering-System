from django.contrib.auth.models import AbstractUser
from django.db import models

class User(AbstractUser):
    ROLES = [
        ("owner", "Owner"),
        ("staff", "Staff"),
        ("customer", "Customer"),
    ]
    role = models.CharField(max_length=10, choices=ROLES, default="customer")
    phone = models.CharField(max_length=20, blank=True, null=True)
    # Staff only: the permission keys the Owner ticked. None = use the default for the role.
    custom_permissions = models.JSONField(null=True, blank=True)

    @property
    def is_owner(self):
        return self.role == "owner"

    @property
    def is_staff_member(self):
        return self.role in ("owner", "staff") or self.is_staff

    @property
    def permission_keys(self):
        """The set of permission keys this user really has."""
        from .permissions import ALL_KEYS, OWNER_ONLY, ROLE_PERMISSIONS
        if self.is_superuser or self.role == "owner":
            return set(ALL_KEYS)
        if self.role == "staff" or self.is_staff:   # is_staff: accounts made in the Django admin
            chosen = self.custom_permissions if self.custom_permissions is not None else ROLE_PERMISSIONS["staff"]
            return {k for k in chosen if k in ALL_KEYS and k not in OWNER_ONLY}
        return set(ROLE_PERMISSIONS["customer"])

    def has_permission(self, key):
        return key in self.permission_keys

    @property
    def can_manage_orders(self):
        return self.has_permission("orders")
