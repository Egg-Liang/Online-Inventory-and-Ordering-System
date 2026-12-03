"""Business rules for products."""
from suppliers.models import PurchaseOrder


def product_blockers(product):
    """Return the reasons why a product cannot be deleted (empty list = it can).

    A product that is on a purchase order with status 'Ordered' must be kept.
    When Module 5/6 (customer orders) are ready, add their check here too.
    """
    reasons = []
    count = (
        PurchaseOrder.objects.filter(status=PurchaseOrder.Status.ORDERED, items__product=product)
        .distinct().count()
    )
    if count:
        reasons.append(f"It is on {count} purchase order(s) with status 'Ordered'.")
    return reasons
