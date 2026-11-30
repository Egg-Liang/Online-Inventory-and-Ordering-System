import uuid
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
        rows = []
        for item in self.order.items.select_related("product"):
            rows.append({"name": item.product.name, "qty": item.quantity,
                         "price": item.unit_price, "total": item.quantity * item.unit_price})
        return rows

    @property
    def total(self):
        return sum(r["total"] for r in self.lines)

    def __str__(self):
        return self.invoice_no