"""Business rules for products."""
from suppliers.models import PurchaseOrder


def product_blockers(product):
    """Return the reasons why a product cannot be deleted (empty list = it can).

    A product that is on a purchase order with status 'Ordered' must be kept.
    A product that is on a customer order that is not finished yet must be kept too.
    """
    from orders.models import OrderItem  # imported here to avoid a circular import

    reasons = []
    count = (
        PurchaseOrder.objects.filter(status=PurchaseOrder.Status.ORDERED, items__product=product)
        .distinct().count()
    )
    if count:
        reasons.append(f"It is on {count} purchase order(s) with status 'Ordered'.")
    open_orders = (
        OrderItem.objects.filter(product=product, order__status__in=("Pending", "Processing", "Ready"))
        .values("order").distinct().count()
    )
    if open_orders:
        reasons.append(f"It is on {open_orders} customer order(s) that are not finished yet.")
    return reasons
