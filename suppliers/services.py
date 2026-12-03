"""Business rules for suppliers and purchase orders (Module 4)."""
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from inventory.models import Product

from .models import PurchaseOrder, PurchaseOrderItem

Status = PurchaseOrder.Status

# When suggesting a draft order, aim to bring stock back up to this many times
# the product's low-stock level. Change it to suit the shop.
TARGET_STOCK_MULTIPLIER = 2


# ----------------------------------------------------------- delete checks
def supplier_blockers(supplier):
    count = supplier.purchase_orders.filter(status=Status.ORDERED).count()
    if count:
        return [f"It still has {count} purchase order(s) with status 'Ordered'."]
    return []


# ---------------------------------------------------------- draft suggestions
def last_unit_cost(product):
    """The unit cost paid the last time this product was ordered (or None)."""
    item = (
        PurchaseOrderItem.objects.filter(product=product)
        .exclude(purchase_order__status=Status.CANCELLED)
        .order_by("-purchase_order__order_date", "-id").first()
    )
    return item.unit_cost if item else None


def suggest_draft_items(supplier):
    """Low-stock products of this supplier with a suggested quantity and cost."""
    low = Product.objects.low_stock().filter(supplier=supplier)
    return [
        {
            "product": p,
            "quantity": max(p.low_stock_level * TARGET_STOCK_MULTIPLIER - p.stock_quantity, 1),
            "unit_cost": last_unit_cost(p),
        }
        for p in low
    ]


def default_dates(supplier):
    """(order date, expected delivery) to pre-fill a new order."""
    today = timezone.localdate()
    return today, today + timedelta(days=supplier.typical_delivery_days)


# ---------------------------------------------------------- purchase orders
def _validate(supplier, items, order_date, expected_delivery):
    """`items` is a list of (product, quantity, unit_cost)."""
    if not items:
        raise ValidationError("A purchase order needs at least one item.")
    if expected_delivery and expected_delivery < order_date:
        raise ValidationError("Expected delivery cannot be before the order date.")
    seen = set()
    for product, quantity, unit_cost in items:
        if quantity < 1:
            raise ValidationError(f"Quantity for '{product.name}' must be at least 1.")
        if unit_cost < 0:
            raise ValidationError(f"Unit cost for '{product.name}' cannot be negative.")
        if product.supplier_id != supplier.pk:
            raise ValidationError(f"'{product.name}' is not provided by {supplier.name}.")
        if product.pk in seen:
            raise ValidationError(f"'{product.name}' appears more than once.")
        seen.add(product.pk)


def _make_items(order, items):
    PurchaseOrderItem.objects.bulk_create([
        PurchaseOrderItem(
            purchase_order=order, product=product, product_name=product.name,
            quantity=quantity, unit_cost=unit_cost,
        )
        for product, quantity, unit_cost in items
    ])


@transaction.atomic
def create_purchase_order(*, supplier, items, order_date=None, expected_delivery=None, user=None):
    """Create an 'Ordered' purchase order. Raises ValidationError if invalid."""
    default_order_date, default_expected = default_dates(supplier)
    order_date = order_date or default_order_date
    if expected_delivery is None:
        expected_delivery = order_date + timedelta(days=supplier.typical_delivery_days)
    _validate(supplier, items, order_date, expected_delivery)
    order = PurchaseOrder.objects.create(
        supplier=supplier, supplier_name=supplier.name,
        order_date=order_date, expected_delivery=expected_delivery,
        created_by=user if getattr(user, "is_authenticated", False) else None,
    )
    _make_items(order, items)
    return order


def _lock_open_order(order, action):
    """Re-read the order with a row lock and make sure it is still 'Ordered'."""
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    if order.status != Status.ORDERED:
        raise ValidationError(
            f"Only purchase orders with status 'Ordered' can be {action}. "
            f"{order.reference} is '{order.get_status_display()}'."
        )
    return order


@transaction.atomic
def update_purchase_order(order, *, items, order_date, expected_delivery):
    """Edit an order that is still 'Ordered': replaces its dates and items."""
    order = _lock_open_order(order, "edited")
    if order.supplier is None:
        raise ValidationError("The supplier of this order no longer exists.")
    _validate(order.supplier, items, order_date, expected_delivery)
    order.order_date = order_date
    order.expected_delivery = expected_delivery
    order.save(update_fields=["order_date", "expected_delivery"])
    order.items.all().delete()
    _make_items(order, items)
    return order


@transaction.atomic
def cancel_purchase_order(order):
    order = _lock_open_order(order, "cancelled")
    order.status = Status.CANCELLED
    order.save(update_fields=["status"])
    return order


@transaction.atomic
def receive_purchase_order(order):
    """Mark a delivery as received and add the quantities to product stock."""
    order = _lock_open_order(order, "received")
    for item in order.items.all():
        if item.product_id:  # product may have been deleted since ordering
            Product.objects.filter(pk=item.product_id).update(
                stock_quantity=F("stock_quantity") + item.quantity
            )
    order.status = Status.RECEIVED
    order.received_date = timezone.now()
    order.save(update_fields=["status", "received_date"])
    return order
