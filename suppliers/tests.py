from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from inventory.models import Category, Product

from .models import PurchaseOrder, Supplier
from .services import (
    cancel_purchase_order,
    create_purchase_order,
    receive_purchase_order,
    suggest_draft_items,
    supplier_blockers,
    update_purchase_order,
)

User = get_user_model()
Status = PurchaseOrder.Status
COST = Decimal("2.00")


def make_product(name, supplier=None, stock=10, level=5):
    return Product.objects.create(
        name=name, category=Category.objects.get_or_create(name="Groceries")[0],
        supplier=supplier, price=Decimal("1.00"), stock_quantity=stock, low_stock_level=level)


def messages_of(response):
    return [str(m) for m in get_messages(response.wsgi_request)]


class ServiceTests(TestCase):
    def setUp(self):
        self.supplier = Supplier.objects.create(name="Acme", phone="123", typical_delivery_days=3)
        self.low = make_product("Low", self.supplier, stock=2, level=5)
        self.ok = make_product("Ok", self.supplier, stock=50, level=5)
        self.other = make_product("NotSupplied", Supplier.objects.create(name="Other", phone="9"))

    def order(self, *pairs, **kwargs):
        return create_purchase_order(
            supplier=self.supplier, items=[(p, q, COST) for p, q in pairs], **kwargs)

    # -- drafts
    def test_suggest_draft_items_low_stock_of_this_supplier_only(self):
        draft = suggest_draft_items(self.supplier)
        self.assertEqual([d["product"] for d in draft], [self.low])
        self.assertEqual(draft[0]["quantity"], 8)       # 5 * 2 - 2
        self.assertIsNone(draft[0]["unit_cost"])

    def test_suggested_unit_cost_is_the_last_one_paid(self):
        create_purchase_order(supplier=self.supplier, items=[(self.low, 5, Decimal("3.20"))])
        self.assertEqual(suggest_draft_items(self.supplier)[0]["unit_cost"], Decimal("3.20"))

    # -- create
    def test_create_sets_items_dates_and_total(self):
        order = create_purchase_order(
            supplier=self.supplier,
            items=[(self.low, 10, Decimal("3.20")), (self.ok, 5, Decimal("8.00"))],
            order_date=date(2026, 11, 12))
        self.assertEqual(order.status, Status.ORDERED)
        self.assertEqual(order.supplier_name, "Acme")
        self.assertEqual(order.items.count(), 2)
        self.assertEqual(order.expected_delivery, date(2026, 11, 15))   # +3 days
        self.assertEqual(order.total, Decimal("72.00"))                 # 32 + 40
        self.assertTrue(order.reference.startswith("PO-"))

    def test_create_rejects_invalid_orders(self):
        bad = [
            dict(items=[]),
            dict(items=[(self.low, 0, COST)]),
            dict(items=[(self.low, 1, Decimal("-1"))]),
            dict(items=[(self.other, 3, COST)]),                       # other supplier's product
            dict(items=[(self.low, 1, COST), (self.low, 2, COST)]),    # duplicate
            dict(items=[(self.low, 1, COST)], order_date=date(2026, 11, 12),
                 expected_delivery=date(2026, 11, 1)),                 # delivery before order
        ]
        for kwargs in bad:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValidationError):
                    create_purchase_order(supplier=self.supplier, **kwargs)
        self.assertEqual(PurchaseOrder.objects.count(), 0)

    # -- update
    def test_update_replaces_items_and_dates(self):
        order = self.order((self.low, 10))
        update_purchase_order(
            order, items=[(self.ok, 7, Decimal("1.50"))],
            order_date=date(2026, 12, 1), expected_delivery=date(2026, 12, 4))
        order.refresh_from_db()
        self.assertEqual([(i.product_name, i.quantity) for i in order.items.all()], [("Ok", 7)])
        self.assertEqual(order.expected_delivery, date(2026, 12, 4))

    def test_update_refused_unless_ordered(self):
        order = self.order((self.low, 10))
        cancel_purchase_order(order)
        with self.assertRaises(ValidationError):
            update_purchase_order(order, items=[(self.ok, 1, COST)],
                                  order_date=date(2026, 12, 1), expected_delivery=None)

    # -- cancel / receive
    def test_cancel_only_when_ordered_and_stock_unchanged(self):
        order = self.order((self.low, 5))
        cancel_purchase_order(order)
        order.refresh_from_db()
        self.assertEqual(order.status, Status.CANCELLED)
        with self.assertRaises(ValidationError):
            cancel_purchase_order(order)
        self.low.refresh_from_db()
        self.assertEqual(self.low.stock_quantity, 2)

    def test_receive_increases_stock_and_updates_order(self):
        order = self.order((self.low, 10), (self.ok, 5))
        receive_purchase_order(order)
        self.low.refresh_from_db()
        self.ok.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(self.low.stock_quantity, 12)
        self.assertEqual(self.ok.stock_quantity, 55)
        self.assertEqual(order.status, Status.RECEIVED)
        self.assertIsNotNone(order.received_date)

    def test_cannot_receive_twice_or_after_cancel(self):
        order = self.order((self.low, 10))
        receive_purchase_order(order)
        with self.assertRaises(ValidationError):
            receive_purchase_order(order)
        self.low.refresh_from_db()
        self.assertEqual(self.low.stock_quantity, 12)               # added once only

        order2 = self.order((self.low, 10))
        cancel_purchase_order(order2)
        with self.assertRaises(ValidationError):
            receive_purchase_order(order2)

    def test_receive_skips_product_deleted_after_ordering(self):
        order = self.order((self.low, 10), (self.ok, 5))
        self.low.delete()
        receive_purchase_order(order)
        self.ok.refresh_from_db()
        self.assertEqual(self.ok.stock_quantity, 55)

    def test_supplier_blockers(self):
        self.assertEqual(supplier_blockers(self.supplier), [])
        order = self.order((self.low, 5))
        self.assertEqual(len(supplier_blockers(self.supplier)), 1)
        cancel_purchase_order(order)
        self.assertEqual(supplier_blockers(self.supplier), [])


class SupplierViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user("staff", password="pw", is_staff=True)

    def setUp(self):
        self.client.login(username="staff", password="pw")

    def test_add_supplier(self):
        response = self.client.post(reverse("suppliers:supplier_add"), {
            "name": "Sweet Foods Sdn Bhd", "contact_person": "Ahmad", "phone": "0321234567",
            "email": "sales@sweetfoods.my", "address": "Shah Alam", "typical_delivery_days": 5,
        })
        self.assertRedirects(response, reverse("suppliers:supplier_list"))
        self.assertEqual(Supplier.objects.get().typical_delivery_days, 5)
        self.assertIn("Supplier added successfully.", messages_of(response))

    def test_duplicate_supplier_rejected(self):
        Supplier.objects.create(name="Acme", phone="1")
        response = self.client.post(reverse("suppliers:supplier_add"), {
            "name": "acme", "phone": "012", "typical_delivery_days": 3})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Supplier.objects.count(), 1)

    def test_list_shows_product_count_and_searches(self):
        acme = Supplier.objects.create(name="Acme", phone="1")
        Supplier.objects.create(name="Beta", phone="2")
        make_product("A", acme)
        make_product("B", acme)
        url = reverse("suppliers:supplier_list")
        counts = {s.name: s.product_count for s in self.client.get(url).context["suppliers"]}
        self.assertEqual(counts, {"Acme": 2, "Beta": 0})
        found = self.client.get(url + "?q=bet").context["suppliers"]
        self.assertEqual([s.name for s in found], ["Beta"])

    def test_delete_supplier_refused_with_ordered_po_then_allowed(self):
        supplier = Supplier.objects.create(name="Acme", phone="1")
        product = make_product("A", supplier)
        order = create_purchase_order(supplier=supplier, items=[(product, 5, COST)])
        url = reverse("suppliers:supplier_delete", args=[supplier.pk])
        self.client.post(url)
        self.assertTrue(Supplier.objects.filter(pk=supplier.pk).exists())

        cancel_purchase_order(order)
        self.client.post(url)
        self.assertFalse(Supplier.objects.filter(pk=supplier.pk).exists())
        order.refresh_from_db()
        product.refresh_from_db()
        self.assertIsNone(order.supplier)
        self.assertEqual(order.supplier_name, "Acme")          # history kept
        self.assertIsNone(product.supplier)                    # product stays, supplier cleared


class PurchaseOrderViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user("staff", password="pw", is_staff=True)

    def setUp(self):
        self.client.login(username="staff", password="pw")
        self.supplier = Supplier.objects.create(name="Sweet Foods", phone="1", typical_delivery_days=3)
        self.low = make_product("Brown sugar", self.supplier, stock=4, level=10)
        self.ok = make_product("Rice", self.supplier, stock=35, level=10)

    def post_rows(self, rows, order_date="2026-11-12", expected="2026-11-15"):
        data = {
            "order_date": order_date, "expected_delivery": expected,
            "form-TOTAL_FORMS": str(len(rows)), "form-INITIAL_FORMS": "0",
            "form-MIN_NUM_FORMS": "0", "form-MAX_NUM_FORMS": "1000",
        }
        for i, (product, qty, cost) in enumerate(rows):
            data[f"form-{i}-product"] = product.pk if product else ""
            data[f"form-{i}-quantity"] = qty
            data[f"form-{i}-unit_cost"] = cost
        return data

    def create_url(self):
        return reverse("suppliers:po_create") + f"?supplier={self.supplier.pk}"

    # -- create
    def test_create_page_without_supplier_asks_to_choose_one(self):
        response = self.client.get(reverse("suppliers:po_create"))
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["supplier"])
        self.assertContains(response, "Select a supplier to load its products.")

    def test_create_page_is_prefilled_with_low_stock_products(self):
        response = self.client.get(self.create_url())
        self.assertEqual(response.status_code, 200)
        first = response.context["formset"].forms[0]
        self.assertEqual(first.initial["product"], self.low.pk)
        self.assertIn("Draft pre-filled from 1 low-stock product. Review and adjust before saving.",
                      messages_of(response))

    def test_create_po(self):
        response = self.client.post(self.create_url(), self.post_rows([
            (self.low, 50, "3.20"), (self.ok, 20, "8.00"), (None, "", "")]))
        order = PurchaseOrder.objects.get()
        self.assertRedirects(response, reverse("suppliers:po_detail", args=[order.pk]))
        self.assertEqual(order.items.count(), 2)
        self.assertEqual(order.total, Decimal("320.00"))
        self.assertEqual(order.order_date, date(2026, 11, 12))
        self.assertEqual(order.expected_delivery, date(2026, 11, 15))
        self.assertEqual(order.created_by, self.staff)

    def test_create_po_with_no_items_shows_error(self):
        response = self.client.post(self.create_url(), self.post_rows([(None, "", "")]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(PurchaseOrder.objects.count(), 0)

    def test_create_po_row_missing_unit_cost_shows_error(self):
        response = self.client.post(self.create_url(), self.post_rows([(self.low, 5, "")]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(PurchaseOrder.objects.count(), 0)

    def test_create_po_rejects_delivery_before_order_date(self):
        response = self.client.post(self.create_url(), self.post_rows(
            [(self.low, 5, "3.00")], order_date="2026-11-12", expected="2026-11-01"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(PurchaseOrder.objects.count(), 0)

    # -- list / detail
    def test_list_search_filter_and_totals(self):
        first = create_purchase_order(supplier=self.supplier, items=[(self.low, 10, Decimal("3.00"))])
        second = create_purchase_order(supplier=self.supplier, items=[(self.ok, 2, Decimal("5.00"))])
        cancel_purchase_order(second)
        url = reverse("suppliers:po_list")

        orders = {o.pk: o for o in self.client.get(url).context["orders"]}
        self.assertEqual(orders[first.pk].order_total, Decimal("30.00"))
        self.assertEqual(orders[first.pk].item_count, 1)

        found = self.client.get(url + f"?q={first.reference}").context["orders"]
        self.assertEqual([o.pk for o in found], [first.pk])
        found = self.client.get(url + "?status=cancelled").context["orders"]
        self.assertEqual([o.pk for o in found], [second.pk])
        found = self.client.get(url + "?q=sweet").context["orders"]
        self.assertEqual(len(found), 2)

    def test_detail_page(self):
        order = create_purchase_order(supplier=self.supplier, items=[(self.low, 50, Decimal("3.20"))])
        response = self.client.get(reverse("suppliers:po_detail", args=[order.pk]))
        self.assertContains(response, "Total: RM 160.00")
        self.assertContains(response, "Mark as received")

    # -- edit
    def test_edit_page_is_prefilled_and_post_updates(self):
        order = create_purchase_order(supplier=self.supplier, items=[(self.low, 10, Decimal("2.00"))])
        url = reverse("suppliers:po_edit", args=[order.pk])
        first = self.client.get(url).context["formset"].forms[0]
        self.assertEqual(first.initial["unit_cost"], Decimal("2.00"))

        response = self.client.post(url, self.post_rows([(self.ok, 3, "4.00")]))
        self.assertRedirects(response, reverse("suppliers:po_detail", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual([i.product_name for i in order.items.all()], ["Rice"])
        self.assertEqual(order.total, Decimal("12.00"))

    def test_edit_refused_when_not_ordered(self):
        order = create_purchase_order(supplier=self.supplier, items=[(self.low, 10, COST)])
        cancel_purchase_order(order)
        response = self.client.get(reverse("suppliers:po_edit", args=[order.pk]))
        self.assertRedirects(response, reverse("suppliers:po_detail", args=[order.pk]))

    # -- receive / cancel
    def test_receive_view_updates_stock(self):
        order = create_purchase_order(supplier=self.supplier, items=[(self.low, 10, COST)])
        url = reverse("suppliers:po_receive", args=[order.pk])
        self.assertEqual(self.client.get(url).status_code, 200)       # confirmation page
        self.client.post(url)
        self.low.refresh_from_db()
        self.assertEqual(self.low.stock_quantity, 14)

    def test_cancel_view(self):
        order = create_purchase_order(supplier=self.supplier, items=[(self.low, 10, COST)])
        self.client.post(reverse("suppliers:po_cancel", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.status, Status.CANCELLED)
