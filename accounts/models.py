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

    @property
    def is_owner(self):
        return self.role == "owner"

    @property
    def is_staff_member(self):
        return self.role in ("owner", "staff") or self.is_staff