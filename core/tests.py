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
                want = 302 if (name == "dashboard" and u.role == "customer") else 200
                self.assertEqual(self.client.get(reverse(name, args=args)).status_code, want, (u.role, name))
        self.client.force_login(self.staff)
        r = self.client.get(reverse("order_detail", args=[o.id])); self.assertContains(r, "Cancel order")
        self.client.post(reverse("cancel_order", args=[o.id]))
        r = self.client.get(reverse("order_detail", args=[o.id])); self.assertNotContains(r, "Cancel order"); self.assertContains(r, "bg-danger")
        self.client.force_login(self.cust)
        self.add(self.cust, self.milk, 1); self.checkout(self.cust); o2 = Order.objects.latest("id")
        self.assertContains(self.client.get(reverse("order_detail", args=[o2.id])), "Cancel my order")


# ===================== password change removed + working permissions =====================
class PasswordEditTests(Base):
    def test_edit_user_has_no_password_field_and_ignores_it(self):
        self.client.force_login(self.owner)
        r = self.client.get(reverse("user_update", args=[self.cust.pk]))
        self.assertEqual(r.status_code, 200); self.assertNotContains(r, 'name="password"')
        old = User.objects.get(pk=self.cust.pk).password
        d = {"full_name": "New Name", "email": "c@x.com", "phone": "", "role": "customer", "status": "active",
             "password": "Hack3d!pass99"}
        self.assertEqual(self.client.post(reverse("user_update", args=[self.cust.pk]), d).status_code, 302)
        u = User.objects.get(pk=self.cust.pk); self.assertEqual(u.password, old); self.assertEqual(u.first_name, "New")
        self.assertTrue(u.check_password("Str0ng!pass9"))

    def test_create_user_still_needs_password(self):
        self.client.force_login(self.owner)
        r = self.client.get(reverse("user_create")); self.assertContains(r, 'name="password"')
        d = {"full_name": "A B", "email": "n@x.com", "phone": "", "role": "staff", "status": "active"}
        self.assertEqual(self.client.post(reverse("user_create"), d).status_code, 200)
        self.assertEqual(self.client.post(reverse("user_create"), {**d, "password": "Str0ng!pass9"}).status_code, 302)

    def test_edit_customer_has_no_password_field_and_ignores_it(self):
        self.client.force_login(self.owner)
        self.client.post(reverse("customer_create"), {"username": "newc", "email": "new@x.com", "phone": "0123456789",
                                                      "password": "Str0ng!pass9", "address": "KL"})
        c = Customer.objects.get(user__username="newc")
        r = self.client.get(reverse("customer_update", args=[c.pk])); self.assertNotContains(r, 'name="password"')
        for who in (self.staff, self.owner):
            self.client.force_login(who)
            self.client.post(reverse("customer_update", args=[c.pk]), {"username": "newc", "email": "new@x.com",
                             "phone": "0123456789", "password": "Hack3d!pass99", "address": "Penang"})
            c.refresh_from_db(); self.assertEqual(c.address, "Penang")
            self.assertTrue(c.user.check_password("Str0ng!pass9"))


class PermissionTests(Base):
    def assign(self, user, role, perms=None):
        self.client.force_login(self.owner)
        data = {"user": user.pk, "role": role}
        if perms is not None:
            data["perms"] = perms
        r = self.client.post(reverse("role_assign"), data); self.assertEqual(r.status_code, 302)
        user.refresh_from_db()

    def codes(self, user):
        self.client.force_login(user)
        urls = {"products": reverse("inventory:product_list"), "suppliers": reverse("suppliers:supplier_list"),
                "customers": reverse("customer_list"), "invoices": reverse("invoice_create")}
        out = {k: self.client.get(u).status_code for k, u in urls.items()}
        out["orders"] = self.client.get(reverse("order_list")).context["orders"].count()
        return out

    def test_default_staff_has_everything_but_users_and_roles(self):
        c = self.codes(self.staff)
        self.assertTrue(all(c[k] == 200 for k in ("products", "suppliers", "customers", "invoices")))
        self.assertEqual(self.client.get(reverse("user_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("role_assign")).status_code, 403)

    def test_ticked_permissions_are_saved_and_enforced(self):
        self.assign(self.staff, "staff", ["products", "orders"])
        self.assertEqual(self.staff.custom_permissions, ["products", "orders"])
        c = self.codes(self.staff)
        self.assertEqual(c["products"], 200)
        self.assertEqual((c["suppliers"], c["customers"], c["invoices"]), (403, 403, 403))
        # the assign page shows the saved ticks
        self.client.force_login(self.owner)
        html = self.client.get(reverse("role_assign") + f"?user={self.staff.pk}").content.decode()
        self.assertRegex(html, r'value="products"[^>]*checked'); self.assertNotRegex(html, r'value="suppliers"[^>]*checked')
        self.assertRegex(html, r'value="users"[^>]*disabled')

    def test_navbar_shows_only_allowed_links(self):
        self.assign(self.staff, "staff", ["products"])
        self.client.force_login(self.staff)
        html = self.client.get(reverse("dashboard")).content.decode()
        self.assertIn("Products</a>", html)
        for word in ("Suppliers</a>", "Orders</a>", "Customers</a>", "Invoices</a>", "Users</a>"):
            self.assertNotIn(word, html)

    def test_orders_permission(self):
        self.add(self.cust, self.milk, 1); self.checkout(self.cust); o = Order.objects.get()
        self.assign(self.staff, "staff", ["products"])
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("order_detail", args=[o.id])).status_code, 302)
        self.client.post(reverse("update_order_status", args=[o.id]), {"status": "Completed"})
        self.assertEqual(Order.objects.get().status, "Pending")
        self.assign(self.staff, "staff", ["orders"])
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("order_detail", args=[o.id])).status_code, 200)
        self.client.post(reverse("update_order_status", args=[o.id]), {"status": "Processing"})
        self.assertEqual(Order.objects.get().status, "Processing")

    def test_invoices_permission(self):
        self.add(self.cust, self.milk, 1); self.checkout(self.cust)
        o = Order.objects.get(); o.status = "Ready"; o.save(); inv = Invoice.objects.create(order=o)
        self.assign(self.staff, "staff", ["products"])
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("invoice_detail", args=[inv.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("invoice_pdf", args=[inv.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("invoice_list")).context["invoices"].count(), 0)
        self.assign(self.staff, "staff", ["invoices"])
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("invoice_detail", args=[inv.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("invoice_list")).context["invoices"].count(), 1)

    def test_dashboard_permission(self):
        self.assign(self.staff, "staff", ["products"])
        self.client.force_login(self.staff)
        r = self.client.get(reverse("dashboard")); self.assertContains(r, "Welcome"); self.assertNotContains(r, "Low stock")
        self.assign(self.staff, "staff", ["dashboard"])
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse("dashboard")), "Overview of your shop")

    def test_owner_only_keys_cannot_be_given(self):
        self.assign(self.staff, "staff", ["users", "roles", "products"])
        self.assertEqual(self.staff.custom_permissions, ["products"])
        self.assertFalse(self.staff.has_permission("users"))
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("user_list")).status_code, 403)

    def test_only_owner_can_assign(self):
        self.client.force_login(self.staff)
        r = self.client.post(reverse("role_assign"), {"user": self.staff.pk, "role": "owner"})
        self.assertEqual(r.status_code, 403); self.staff.refresh_from_db(); self.assertEqual(self.staff.role, "staff")

    def test_role_change_resets_custom_permissions(self):
        self.assign(self.staff, "staff", ["products"])
        self.assign(self.staff, "customer")
        self.assertIsNone(self.staff.custom_permissions)
        self.assertEqual(self.staff.permission_keys, {"dashboard"})
        self.assign(self.staff, "staff", None)      # back to staff with nothing ticked
        self.assertEqual(self.staff.custom_permissions, [])
        self.assertEqual(self.staff.permission_keys, set())

    def test_owner_always_has_everything_and_customer_nothing_extra(self):
        self.assertEqual(len(self.owner.permission_keys), 8)
        self.assign(self.cust, "customer", ["products", "orders"])
        self.assertEqual(self.cust.permission_keys, {"dashboard"})
        self.client.force_login(self.cust)
        self.assertEqual(self.client.get(reverse("inventory:product_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("customer_list")).status_code, 403)

    def test_assign_page_renders_for_each_role(self):
        self.client.force_login(self.owner)
        for u in (self.owner, self.staff, self.cust):
            self.assertEqual(self.client.get(reverse("role_assign") + f"?user={u.pk}").status_code, 200)

    def test_all_pages_still_load_for_default_staff(self):
        self.client.force_login(self.staff)
        for n in ("dashboard", "order_list", "customer_list", "invoice_list", "inventory:product_list",
                  "suppliers:supplier_list", "suppliers:po_list", "shop"):
            self.assertEqual(self.client.get(reverse(n)).status_code, 200, n)


class CustomerHomeTests(Base):
    def test_customer_home_is_shop(self):
        self.client.force_login(self.cust)
        r = self.client.get(reverse("dashboard")); self.assertRedirects(r, reverse("shop"))
        html = self.client.get(reverse("shop")).content.decode()
        self.assertNotIn(">Home</a>", html); self.assertNotIn("Dashboard</a>", html)
        for w in ("Shop</a>", "Cart</a>", "My Orders</a>", "My Invoices</a>"):
            self.assertIn(w, html)
        self.assertLess(html.index("Shop</a>"), html.index("Cart</a>"))

    def test_login_and_register_land_on_shop(self):
        r = self.client.post(reverse("login"), {"username": "c@x.com", "password": "Str0ng!pass9"}, follow=True)
        self.assertEqual(r.redirect_chain[-1][0], reverse("shop")); self.assertContains(r, "Add to cart")
        self.client.logout()
        d = {"full_name": "N N", "email": "n@x.com", "phone": "", "password1": "Str0ng!pass9", "password2": "Str0ng!pass9"}
        r = self.client.post(reverse("register"), d, follow=True)
        self.assertEqual(r.redirect_chain[-1][0], reverse("shop"))

    def test_staff_and_owner_still_get_dashboard(self):
        for u in (self.staff, self.owner):
            self.client.force_login(u); self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)
            self.assertIn("Dashboard</a>", self.client.get(reverse("dashboard")).content.decode())


class WelcomeAndWordingTests(Base):
    def test_shop_has_welcome_line(self):
        self.cust.first_name = "Cus"; self.cust.save()
        self.client.force_login(self.cust)
        self.assertContains(self.client.get(reverse("shop")), "Welcome, Cus")
        self.cust.first_name = ""; self.cust.save()
        self.assertContains(self.client.get(reverse("shop")), "Welcome, c@x.com")

    def test_orders_page_title(self):
        self.client.force_login(self.staff)
        r = self.client.get(reverse("order_list")); self.assertContains(r, ">Orders</h2>"); self.assertNotContains(r, "My Orders")
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse("order_list")), ">Orders</h2>")
        self.client.force_login(self.cust)
        self.assertContains(self.client.get(reverse("order_list")), "My Orders")

    def test_delete_product_rules_and_messages(self):
        free = Product.objects.create(name="Free", price=1, stock_quantity=1)
        self.add(self.cust, self.milk, 1); self.checkout(self.cust); o = Order.objects.get()
        self.client.force_login(self.owner)
        r = self.client.post(reverse("inventory:product_delete", args=[self.milk.pk]), follow=True)
        self.assertContains(r, o.order_number); self.assertContains(r, "Complete or cancel")
        self.assertTrue(Product.objects.filter(pk=self.milk.pk).exists())
        r = self.client.post(reverse("inventory:product_delete", args=[free.pk]), follow=True)
        self.assertContains(r, "Product deleted successfully."); self.assertFalse(Product.objects.filter(pk=free.pk).exists())
        o.status = "Completed"; o.save()
        self.client.post(reverse("inventory:product_delete", args=[self.milk.pk]))
        self.assertFalse(Product.objects.filter(pk=self.milk.pk).exists())
        item = OrderItem.objects.get(); self.assertIsNone(item.product); self.assertEqual(item.product_name, "Milk")


class OrderSuccessPageTests(Base):
    def test_page_starts_with_doctype(self):
        self.add(self.cust, self.milk, 1)
        r = self.checkout(self.cust)
        self.assertEqual(r.status_code, 200); self.assertContains(r, "Order placed successfully")
        self.assertTrue(r.content.decode().lstrip().startswith("<!DOCTYPE html>"))   # no stray text above the navbar


class CancelPopupTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from orders.models import Order
        U = get_user_model()
        self.owner = U.objects.create_user("own_pop", password="x", role="owner")
        self.order = Order.objects.create(user=self.owner, status="Pending", total_amount=10)

    def test_detail_uses_custom_dialog(self):
        self.client.force_login(self.owner)
        html = self.client.get(f"/orders/my-orders/{self.order.id}/").content.decode()
        self.assertIn("data-confirm-title", html)
        self.assertNotIn("onsubmit=\"return confirm", html)

    def test_get_shows_confirm_page_and_does_not_cancel(self):
        self.client.force_login(self.owner)
        r = self.client.get(f"/orders/my-orders/{self.order.id}/cancel/")
        self.assertEqual(r.status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "Pending")
