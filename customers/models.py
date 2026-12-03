import uuid
from decimal import Decimal
from django.conf import settings
from django.db import models


class Customer(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="customer_profile")
    address = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.user.get_full_name() or self.user.username


class Invoice(models.Model):
    STATUS = [("issued", "Issued"), ("cancelled", "Cancelled")]

    order = models.OneToOneField("orders.Order", on_delete=models.PROTECT, related_name="invoice")
    invoice_no = models.CharField(max_length=20, unique=True, editable=False)
    issued_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=10, choices=STATUS, default="issued")
    notes = models.TextField(blank=True)

    def save(self, *args, **kwargs):
        if not self.invoice_no:                       # first save: make a number like INV-2026-00007
            self.invoice_no = f"TMP-{uuid.uuid4().hex[:12]}"
            super().save(*args, **kwargs)
            self.invoice_no = f"INV-{self.issued_at.year}-{self.pk:05d}"
            return super().save(update_fields=["invoice_no"])
        return super().save(*args, **kwargs)

    @property
    def lines(self):
        """Invoice rows, taken from the order items (name, qty, unit price, line total)."""
        return [
            {"name": i.product_name, "qty": i.quantity, "price": i.price, "total": i.get_cost()}
            for i in self.order.items.all()
        ]

    @property
    def total(self):
        return sum((row["total"] for row in self.lines), Decimal("0.00"))

    def __str__(self):
        return self.invoice_no