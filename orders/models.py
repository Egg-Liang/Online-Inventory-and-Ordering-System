from django.db import models, transaction
from django.db.models import F
from django.conf import settings
import random
import string
from datetime import datetime

from inventory.models import Product

class Order(models.Model):
    STATUS_CHOICES = (
        ('Pending', 'Pending'),
        ('Processing', 'Processing'),
        ('Ready', 'Ready'),
        ('Completed', 'Completed'),
        ('Cancelled', 'Cancelled'),
    )
    
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='orders')
    order_number = models.CharField(max_length=30, unique=True, blank=True)
    full_name = models.CharField(max_length=100) 
    phone = models.CharField(max_length=20)      
    notes = models.CharField(max_length=255, blank=True, null=True)                
    
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00) 
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Pending')
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.order_number:
            date_str = datetime.now().strftime('%Y%m%d')
            random_str = ''.join(random.choices(string.ascii_uppercase + string.digits, k=4))
            self.order_number = f"ORD-{date_str}-{random_str}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.order_number} - {self.user.username}"

    # A finished or cancelled order can no longer change status.
    FINAL_STATUSES = ("Completed", "Cancelled")

    @property
    def is_final(self):
        return self.status in self.FINAL_STATUSES

    def cancel(self):
        """Cancel the order and put its stock back. Returns False if it was already final."""
        with transaction.atomic():
            order = Order.objects.select_for_update().get(pk=self.pk)
            if order.is_final:
                self.status = order.status
                return False
            for item in order.items.all():
                if item.product_id:
                    Product.objects.filter(pk=item.product_id).update(
                        stock_quantity=F("stock_quantity") + item.quantity)
            order.status = "Cancelled"
            order.save(update_fields=["status", "updated_at"])
            self.status = "Cancelled"
        return True


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    product_name = models.CharField(max_length=100)
    quantity = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=10, decimal_places=2) 

    def get_cost(self):
        return self.price * self.quantity