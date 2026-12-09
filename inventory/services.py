"""Business rules for products."""
from suppliers.models import PurchaseOrder


def product_blockers(product):
    """Return the reasons why a product cannot be deleted (empty list = it can).

    A product that is on a purchase order with status 'Ordered' must be kept.
    A product that is on a customer order that is not finished yet must be kept too.
    """
    from orders.models import OrderItem  # imported here to avoid a circular import

    reasons = []
    pos = list(
        PurchaseOrder.objects.filter(status=PurchaseOrder.Status.ORDERED, items__product=product)
        .distinct()
    )
    if pos:
        names = ", ".join(po.reference for po in pos[:5]) + (" ..." if len(pos) > 5 else "")
        reasons.append(f"It is on {len(pos)} purchase order(s) with status 'Ordered' ({names}). "
                       f"Receive or cancel those purchase orders first.")
    open_orders = list(
        OrderItem.objects.filter(product=product, order__status__in=("Pending", "Processing", "Ready"))
        .select_related("order").order_by("order_id")
    )
    if open_orders:
        numbers = []
        for item in open_orders:
            label = f"{item.order.order_number} ({item.order.status})"
            if label not in numbers:
                numbers.append(label)
        shown = ", ".join(numbers[:5]) + (" ..." if len(numbers) > 5 else "")
        reasons.append(f"It is on {len(numbers)} customer order(s) that are not finished yet: {shown}. "
                       f"Complete or cancel those orders first.")
    return reasons
