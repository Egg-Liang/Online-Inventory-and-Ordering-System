import io
import os
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from suppliers.models import PurchaseOrder, PurchaseOrderItem, Supplier

from .forms import ProductForm
from .models import Category, Product

User = get_user_model()


def groceries():
    return Category.objects.get_or_create(name="Groceries")[0]


def make_product(name="Pen", stock=10, level=5, price="1.00", supplier=None, category=None):
    return Product.objects.create(
        name=name, category=category or groceries(), supplier=supplier,
        price=Decimal(price), stock_quantity=stock, low_stock_level=level,
    )


def png_file(name="p.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


def messages_of(response):
    return [str(m) for m in get_messages(response.wsgi_request)]


class ProductModelTests(TestCase):
    def test_low_stock_includes_equal_and_below(self):
        make_product("Below", stock=2, level=5)
        make_product("Equal", stock=5, level=5)
        make_product("Above", stock=6, level=5)
        names = set(Product.objects.low_stock().values_list("name", flat=True))
        self.assertEqual(names, {"Below", "Equal"})

    def test_is_low_stock_property(self):
        self.assertTrue(make_product("A", stock=5, level=5).is_low_stock)
        self.assertFalse(make_product("B", stock=6, level=5).is_low_stock)

    def test_default_categories_exist_after_migrate(self):
        self.assertTrue(Category.objects.filter(name="Groceries").exists())


class ProductFormTests(TestCase):
    def data(self, **extra):
        data = {"name": "Pen", "description": "", "category": groceries().pk, "supplier": "",
                "price": "1.50", "stock_quantity": 10, "low_stock_level": 3}
        data.update(extra)
        return data

    def test_valid(self):
        self.assertTrue(ProductForm(self.data()).is_valid())

    def test_duplicate_name_rejected_case_insensitively(self):
        make_product("Pen")
        form = ProductForm(self.data(name="  pEN "))
        self.assertFalse(form.is_valid())
        self.assertIn("Product already exists.", form.errors["name"])

    def test_editing_own_name_is_not_a_duplicate(self):
        product = make_product("Pen")
        self.assertTrue(ProductForm(self.data(), instance=product).is_valid())

    def test_negative_values_rejected(self):
        form = ProductForm(self.data(price="-1", stock_quantity=-5))
        self.assertFalse(form.is_valid())
        self.assertIn("price", form.errors)
        self.assertIn("stock_quantity", form.errors)

    def test_category_is_required(self):
        form = ProductForm(self.data(category=""))
        self.assertFalse(form.is_valid())
        self.assertIn("category", form.errors)

    def test_png_image_accepted(self):
        self.assertTrue(ProductForm(self.data(), files={"image": png_file()}).is_valid())

    def test_non_image_rejected(self):
        fake = SimpleUploadedFile("a.png", b"this is not an image", content_type="image/png")
        form = ProductForm(self.data(), files={"image": fake})
        self.assertFalse(form.is_valid())
        self.assertIn("image", form.errors)

    def test_image_over_2mb_rejected(self):
        buffer = io.BytesIO()
        Image.frombytes("RGB", (1200, 1200), os.urandom(1200 * 1200 * 3)).save(buffer, "PNG")
        big = SimpleUploadedFile("big.png", buffer.getvalue(), content_type="image/png")
        self.assertGreater(big.size, 2 * 1024 * 1024)
        form = ProductForm(self.data(), files={"image": big})
        self.assertFalse(form.is_valid())
        self.assertIn("2 MB", form.errors["image"][0])


class ProductViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user("staff", password="pw", is_staff=True)
        cls.customer = User.objects.create_user("cust", password="pw")

    def login_staff(self):
        self.client.login(username="staff", password="pw")

    def test_anonymous_is_redirected_to_login(self):
        self.assertEqual(self.client.get(reverse("inventory:product_list")).status_code, 302)

    def test_non_staff_gets_403(self):
        self.client.login(username="cust", password="pw")
        self.assertEqual(self.client.get(reverse("inventory:product_list")).status_code, 403)

    def test_list_search_category_and_banner(self):
        self.login_staff()
        household = Category.objects.get_or_create(name="Household")[0]
        make_product("Brown sugar", stock=1, level=5)
        make_product("Dish soap", stock=50, level=5, category=household)
        url = reverse("inventory:product_list")

        response = self.client.get(url)
        self.assertEqual(response.context["low_stock_count"], 1)
        self.assertContains(response, "1 product is at or below its low-stock level.")

        response = self.client.get(url + "?q=soap")
        self.assertEqual([p.name for p in response.context["products"]], ["Dish soap"])

        response = self.client.get(url + f"?category={household.pk}")
        self.assertEqual([p.name for p in response.context["products"]], ["Dish soap"])

    def test_add_product(self):
        self.login_staff()
        supplier = Supplier.objects.create(name="S", phone="1")
        response = self.client.post(reverse("inventory:product_add"), {
            "name": "Ruler", "description": "30cm", "category": groceries().pk,
            "supplier": supplier.pk, "price": "2.00", "stock_quantity": 20, "low_stock_level": 5,
        })
        self.assertRedirects(response, reverse("inventory:product_list"))
        product = Product.objects.get(name="Ruler")
        self.assertEqual(product.supplier, supplier)
        self.assertIn("Product added successfully.", messages_of(response))

    def test_update_to_low_stock_shows_alert(self):
        self.login_staff()
        product = make_product("Ruler", stock=20, level=5)
        response = self.client.post(reverse("inventory:product_edit", args=[product.pk]), {
            "name": "Ruler", "description": "", "category": groceries().pk, "supplier": "",
            "price": "2.00", "stock_quantity": 3, "low_stock_level": 5,
        })
        texts = messages_of(response)
        self.assertIn("Product updated successfully.", texts)
        self.assertTrue(any("Low stock alert" in t for t in texts))

    def test_delete_unused_product(self):
        self.login_staff()
        product = make_product("Ruler")
        url = reverse("inventory:product_delete", args=[product.pk])
        self.assertEqual(self.client.get(url).status_code, 200)       # confirmation page
        response = self.client.post(url)
        self.assertFalse(Product.objects.filter(pk=product.pk).exists())
        self.assertIn("Product deleted successfully.", messages_of(response))

    def test_delete_refused_when_on_ordered_purchase_order(self):
        self.login_staff()
        supplier = Supplier.objects.create(name="S", phone="1")
        product = make_product("Ruler", supplier=supplier)
        order = PurchaseOrder.objects.create(supplier=supplier, supplier_name="S")
        PurchaseOrderItem.objects.create(
            purchase_order=order, product=product, product_name="Ruler",
            quantity=5, unit_cost=Decimal("1.00"))
        self.client.post(reverse("inventory:product_delete", args=[product.pk]))
        self.assertTrue(Product.objects.filter(pk=product.pk).exists())

    def test_delete_allowed_after_order_cancelled_and_keeps_history(self):
        self.login_staff()
        supplier = Supplier.objects.create(name="S", phone="1")
        product = make_product("Ruler", supplier=supplier)
        order = PurchaseOrder.objects.create(
            supplier=supplier, supplier_name="S", status=PurchaseOrder.Status.CANCELLED)
        item = PurchaseOrderItem.objects.create(
            purchase_order=order, product=product, product_name="Ruler",
            quantity=5, unit_cost=Decimal("1.00"))
        self.client.post(reverse("inventory:product_delete", args=[product.pk]))
        self.assertFalse(Product.objects.filter(pk=product.pk).exists())
        item.refresh_from_db()
        self.assertIsNone(item.product)
        self.assertEqual(item.product_name, "Ruler")
