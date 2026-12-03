from decimal import Decimal

from django.core.management.base import BaseCommand

from inventory.models import Category, Product
from suppliers.models import Supplier
from suppliers.services import create_purchase_order


class Command(BaseCommand):
    help = "Create sample categories, suppliers, products and one purchase order (safe to run twice)."

    def handle(self, *args, **options):
        cats = {n: Category.objects.get_or_create(name=n)[0] for n in ("Groceries", "Household")}

        sweet, _ = Supplier.objects.get_or_create(
            name="Sweet Foods Sdn Bhd",
            defaults={"contact_person": "Ahmad Faizal", "phone": "0321234567",
                      "email": "sales@sweetfoods.my", "address": "Lot 12, Jalan Industri, Shah Alam",
                      "typical_delivery_days": 3})
        golden, _ = Supplier.objects.get_or_create(
            name="Golden Oil Trading",
            defaults={"contact_person": "Chong Mei Ling", "phone": "0387654321",
                      "email": "orders@goldenoil.my", "typical_delivery_days": 3})
        clean, _ = Supplier.objects.get_or_create(
            name="Clean Home Distributors",
            defaults={"contact_person": "Nur Aina", "phone": "0342223344",
                      "email": "aina@cleanhome.my", "typical_delivery_days": 5})

        samples = [  # name, category, supplier, price, stock, low-stock level
            ("Brown sugar 1kg", "Groceries", sweet, "4.50", 4, 10),
            ("Cooking oil 2L", "Groceries", golden, "12.00", 6, 10),
            ("Rice 5kg", "Groceries", sweet, "41.50", 35, 10),
            ("Dish soap 500ml", "Household", clean, "5.90", 48, 15),
            ("Instant noodles", "Groceries", sweet, "1.20", 120, 40),
        ]
        for name, cat, supplier, price, stock, level in samples:
            Product.objects.get_or_create(name=name, defaults={
                "category": cats[cat], "supplier": supplier, "price": Decimal(price),
                "stock_quantity": stock, "low_stock_level": level})

        if not sweet.purchase_orders.exists():
            create_purchase_order(supplier=sweet, items=[
                (Product.objects.get(name="Brown sugar 1kg"), 50, Decimal("3.20")),
                (Product.objects.get(name="Rice 5kg"), 20, Decimal("8.00")),
            ])
        self.stdout.write(self.style.SUCCESS("Sample data ready."))
