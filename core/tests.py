from decimal import Decimal
from django.test import TestCase
from django.urls import reverse
from accounts.models import User
from cart.models import Cart, CartItem
from customers.models import Invoice, Customer
from inventory.models import Product
from inventory.services import product_blockers
from orders.models import Order, OrderItem


def mk(email, role="customer"):
    return User.objects.create_user(email, email, "Str0ng!pass9", role=role)


class Base(TestCase):
    def setUp(self):
        self.cust = mk("c@x.com"); self.cust2 = mk("c2@x.com")
        self.staff = mk("s@x.com", "staff"); self.owner = mk("o@x.com", "owner")
        self.milk = Product.objects.create(name="Milk", price=5, stock_quantity=10, low_stock_level=2)
        self.egg = Product.objects.create(name="Egg", price=1, stock_quantity=3, low_stock_level=1)

    def add(self, user, product, qty):
        self.client.force_login(user)
        return self.client.post(reverse("add_to_cart"), {"product_id": product.pk, "quantity": qty})

    def checkout(self, user, phone="0123456789"):
        self.client.force_login(user)
        return self.client.post(reverse("checkout"), {"full_name": "A B", "phone": phone})


class StockTests(Base):
    def test_checkout_reduces_stock_and_links_product(self):
        self.add(self.cust, self.milk, 4)
        r = self.checkout(self.cust); self.assertEqual(r.status_code, 200)
        self.milk.refresh_from_db(); self.assertEqual(self.milk.stock_quantity, 6)
        item = OrderItem.objects.get(); self.assertEqual(item.product, self.milk)
        self.assertEqual(Order.objects.get().total_amount, Decimal("20.00"))
        self.assertEqual(CartItem.objects.count(), 0)

    def test_checkout_rechecks_stock(self):
        self.add(self.cust, self.egg, 3)
        self.add(self.cust2, self.egg, 3)
        self.checkout(self.cust)                       # takes the last 3
        r = self.checkout(self.cust2)                  # must fail, not oversell
        self.assertEqual(r.status_code, 302)
        self.egg.refresh_from_db(); self.assertEqual(self.egg.stock_quantity, 0)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(CartItem.objects.filter(cart__user=self.cust2).count(), 1)  # cart kept

    def test_all_or_nothing(self):
        self.add(self.cust, self.milk, 2); self.add(self.cust, self.egg, 3)
        Product.objects.filter(pk=self.egg.pk).update(stock_quantity=1)
        self.checkout(self.cust)
        self.milk.refresh_from_db(); self.assertEqual(self.milk.stock_quantity, 10)
        self.assertEqual(Order.objects.count(), 0)

    def test_cancel_restores_stock_once(self):
        self.add(self.cust, self.milk, 4); self.checkout(self.cust)
        o = Order.objects.get()
        self.client.force_login(self.staff)
        self.client.post(reverse("cancel_order", args=[o.id]))
        self.client.post(reverse("cancel_order", args=[o.id]))   # second time must not add again
        self.milk.refresh_from_db(); self.assertEqual(self.milk.stock_quantity, 10)
        self.assertEqual(Order.objects.get().status, "Cancelled")

    def test_status_update_to_cancelled_restores(self):
        self.add(self.cust, self.milk, 4); self.checkout(self.cust); o = Order.objects.get()
        self.client.force_login(self.staff)
        self.client.post(reverse("update_order_status", args=[o.id]), {"status": "Cancelled"})
        self.milk.refresh_from_db(); self.assertEqual(self.milk.stock_quantity, 10)

    def test_customer_cancel_rules(self):
        self.add(self.cust, self.milk, 1); self.checkout(self.cust); o = Order.objects.get()
        self.client.force_login(self.cust2)
        self.client.post(reverse("cancel_order", args=[o.id])); self.assertEqual(Order.objects.get().status, "Pending")
        self.client.force_login(self.cust)
        o.status = "Processing"; o.save()
        self.client.post(reverse("cancel_order", args=[o.id])); self.assertEqual(Order.objects.get().status, "Processing")
        o.status = "Pending"; o.save()
        self.client.post(reverse("cancel_order", args=[o.id])); self.assertEqual(Order.objects.get().status, "Cancelled")

    def test_completed_cannot_go_back(self):
        self.add(self.cust, self.milk, 1); self.checkout(self.cust); o = Order.objects.get()
        self.client.force_login(self.staff)
        self.client.post(reverse("update_order_status", args=[o.id]), {"status": "Completed"})
        self.client.post(reverse("update_order_status", args=[o.id]), {"status": "Pending"})
        self.assertEqual(Order.objects.get().status, "Completed")
        self.client.post(reverse("cancel_order", args=[o.id]))
        self.assertEqual(Order.objects.get().status, "Completed")
        self.milk.refresh_from_db(); self.assertEqual(self.milk.stock_quantity, 9)

    def test_status_update_is_post_only_and_staff_only(self):
        self.add(self.cust, self.milk, 1); self.checkout(self.cust); o = Order.objects.get()
        self.assertEqual(self.client.get(reverse("update_order_status", args=[o.id])).status_code, 405)
        self.client.post(reverse("update_order_status", args=[o.id]), {"status": "Completed"})
        self.assertEqual(Order.objects.get().status, "Pending")

    def test_product_with_open_order_cannot_be_deleted(self):
        self.add(self.cust, self.milk, 1); self.checkout(self.cust)
        self.assertTrue(product_blockers(self.milk))
        o = Order.objects.get(); o.status = "Completed"; o.save()
        self.assertFalse(product_blockers(self.milk))

    def test_invalid_contact_details_take_no_stock(self):
        self.add(self.cust, self.milk, 1)
        r = self.checkout(self.cust, phone="abc"); self.assertContains(r, "valid phone")
        self.milk.refresh_from_db(); self.assertEqual(self.milk.stock_quantity, 10)


class CartTests(Base):
    def test_bad_quantity_does_not_crash(self):
        self.client.force_login(self.cust)
        for q in ("abc", "", "1.5", "-3", "0", "9999999999999999999"):
            r = self.client.post(reverse("add_to_cart"), {"product_id": self.milk.pk, "quantity": q})
            self.assertEqual(r.status_code, 302, q)
        r = self.client.post(reverse("add_to_cart"), {"product_id": "x", "quantity": 1}); self.assertEqual(r.status_code, 302)
        item = CartItem.objects.get()
        r = self.client.post(reverse("update_cart_item", args=[item.id]), {"quantity": "abc"}); self.assertEqual(r.status_code, 302)
        r = self.client.post(reverse("update_cart_item", args=[item.id]), {}); self.assertEqual(r.status_code, 302)

    def test_remove_needs_post(self):
        self.add(self.cust, self.milk, 1); item = CartItem.objects.get()
        self.assertEqual(self.client.get(reverse("remove_cart_item", args=[item.id])).status_code, 405)
        self.assertEqual(CartItem.objects.count(), 1)
        self.client.post(reverse("remove_cart_item", args=[item.id])); self.assertEqual(CartItem.objects.count(), 0)

    def test_cannot_touch_other_peoples_cart(self):
        self.add(self.cust, self.milk, 1); item = CartItem.objects.get()
        self.client.force_login(self.cust2)
        self.assertEqual(self.client.post(reverse("remove_cart_item", args=[item.id])).status_code, 404)

    def test_price_change_is_picked_up(self):
        self.add(self.cust, self.milk, 2)
        Product.objects.filter(pk=self.milk.pk).update(price=8)
        r = self.client.get(reverse("cart_detail")); self.assertContains(r, "changed to RM 8.00")
        self.assertEqual(CartItem.objects.get().unit_price, Decimal("8.00"))
        self.checkout(self.cust); self.assertEqual(Order.objects.get().total_amount, Decimal("16.00"))

    def test_old_line_without_product_is_linked_by_name(self):
        cart = Cart.objects.create(user=self.cust)
        CartItem.objects.create(cart=cart, product_name="Milk", unit_price=5, quantity=2)
        self.client.force_login(self.cust)
        self.client.get(reverse("cart_detail")); self.assertEqual(CartItem.objects.get().product, self.milk)
        self.checkout(self.cust); self.milk.refresh_from_db(); self.assertEqual(self.milk.stock_quantity, 8)

    def test_two_adds_make_one_line(self):
        self.add(self.cust, self.milk, 1); self.add(self.cust, self.milk, 2)
        self.assertEqual(CartItem.objects.get().quantity, 3)


class UserTests(Base):
    def test_delete_user_with_orders_is_blocked(self):
        self.add(self.cust, self.milk, 1); self.checkout(self.cust)
        self.client.force_login(self.owner)
        r = self.client.post(reverse("user_delete", args=[self.cust.pk]), follow=True)
        self.assertEqual(r.status_code, 200); self.assertContains(r, "has orders")
        self.assertTrue(User.objects.filter(pk=self.cust.pk).exists()); self.assertEqual(Order.objects.count(), 1)

    def test_delete_user_with_invoice_is_blocked_not_500(self):
        self.add(self.cust, self.milk, 1); self.checkout(self.cust)
        o = Order.objects.get(); o.status = "Ready"; o.save(); Invoice.objects.create(order=o)
        self.client.force_login(self.owner)
        r = self.client.post(reverse("user_delete", args=[self.cust.pk]), follow=True)
        self.assertEqual(r.status_code, 200); self.assertTrue(User.objects.filter(pk=self.cust.pk).exists())

    def test_delete_user_without_orders_works(self):
        self.client.force_login(self.owner)
        self.client.post(reverse("user_delete", args=[self.cust2.pk]))
        self.assertFalse(User.objects.filter(pk=self.cust2.pk).exists())

    def test_register_phone(self):
        d = {"full_name": "A B", "email": "n@x.com", "password1": "Str0ng!pass9", "password2": "Str0ng!pass9"}
        r = self.client.post(reverse("register"), {**d, "phone": "abc"}); self.assertContains(r, "valid phone")
        self.assertFalse(User.objects.filter(email="n@x.com").exists())
        r = self.client.post(reverse("register"), {**d, "phone": "012-3456789"}); self.assertEqual(r.status_code, 302)
        self.assertTrue(User.objects.filter(email="n@x.com").exists())

    def test_add_user_phone(self):
        self.client.force_login(self.owner)
        d = {"full_name": "A B", "email": "n@x.com", "password": "Str0ng!pass9", "role": "staff", "status": "active"}
        r = self.client.post(reverse("user_create"), {**d, "phone": "12"}); self.assertContains(r, "valid phone")
        r = self.client.post(reverse("user_create"), {**d, "phone": "0123456789"}); self.assertEqual(r.status_code, 302)


class CustomerFormTests(Base):
    def setUp(self):
        super().setUp(); self.client.force_login(self.owner)
        self.d = {"username": "newc", "email": "new@x.com", "phone": "0123456789", "password": "Str0ng!pass9", "address": "KL"}

    def test_ok(self):
        self.assertEqual(self.client.post(reverse("customer_create"), self.d).status_code, 302)
        self.assertTrue(Customer.objects.filter(user__username="newc").exists())

    def test_duplicate_email(self):
        r = self.client.post(reverse("customer_create"), {**self.d, "email": "C@x.com"})
        self.assertContains(r, "Email already registered"); self.assertFalse(User.objects.filter(username="newc").exists())

    def test_weak_password(self):
        for pw in ("1", "password", "12345678"):
            r = self.client.post(reverse("customer_create"), {**self.d, "password": pw})
            self.assertEqual(r.status_code, 200, pw); self.assertFalse(User.objects.filter(username="newc").exists(), pw)

    def test_bad_phone(self):
        r = self.client.post(reverse("customer_create"), {**self.d, "phone": "x"}); self.assertContains(r, "valid phone")

    def test_edit_keeps_own_email(self):
        self.client.post(reverse("customer_create"), self.d)
        c = Customer.objects.get(user__username="newc")
        r = self.client.post(reverse("customer_update", args=[c.pk]), {**self.d, "password": ""})
        self.assertEqual(r.status_code, 302)


class InvoiceTests(Base):
    def make_order(self, status):
        self.add(self.cust, self.milk, 1); self.checkout(self.cust)
        o = Order.objects.latest("id"); o.status = status; o.save(); return o

    def test_no_invoice_for_pending_or_cancelled(self):
        p = self.make_order("Pending"); c = self.make_order("Cancelled"); ok = self.make_order("Ready")
        self.client.force_login(self.staff)
        for o in (p, c):
            r = self.client.post(reverse("invoice_create"), {"order": o.id, "notes": ""})
            self.assertEqual(r.status_code, 200); self.assertEqual(Invoice.objects.count(), 0)
        r = self.client.post(reverse("invoice_create"), {"order": ok.id, "notes": ""}); self.assertEqual(r.status_code, 302)
        self.assertEqual(Invoice.objects.count(), 1)

    def test_cancel_twice(self):
        o = self.make_order("Ready"); inv = Invoice.objects.create(order=o)
        self.client.force_login(self.staff)
        self.client.post(reverse("invoice_cancel", args=[inv.pk]))
        r = self.client.post(reverse("invoice_cancel", args=[inv.pk]), follow=True)
        self.assertContains(r, "already cancelled"); self.assertEqual(Invoice.objects.get().status, "cancelled")


class PagesRender(Base):
    def test_pages(self):
        self.add(self.cust, self.milk, 2); self.checkout(self.cust); o = Order.objects.get()
        for u in (self.cust, self.staff, self.owner):
            self.client.force_login(u)
            for name, args in [("order_list", []), ("order_detail", [o.id]), ("cart_detail", []), ("shop", []), ("dashboard", [])]:
                self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200, (u.role, name))
        self.client.force_login(self.staff)
        r = self.client.get(reverse("order_detail", args=[o.id])); self.assertContains(r, "Cancel order")
        self.client.post(reverse("cancel_order", args=[o.id]))
        r = self.client.get(reverse("order_detail", args=[o.id])); self.assertNotContains(r, "Cancel order"); self.assertContains(r, "bg-danger")
        self.client.force_login(self.cust)
        self.add(self.cust, self.milk, 1); self.checkout(self.cust); o2 = Order.objects.latest("id")
        self.assertContains(self.client.get(reverse("order_detail", args=[o2.id])), "Cancel my order")
