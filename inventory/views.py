from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from core.mixins import permission_required

from .forms import ProductForm
from .models import Category, Product
from .services import product_blockers


@permission_required("products")
def product_list(request):
    """View Products and Low Stock Alert (flowchart 2.2.2.1.4)."""
    products = Product.objects.select_related("category")

    q = request.GET.get("q", "").strip()
    category = request.GET.get("category", "").strip()
    if q:
        products = products.filter(name__icontains=q)
    if category.isdigit():
        products = products.filter(category_id=int(category))
    if request.GET.get("low_stock") == "1":
        products = products.low_stock()

    return render(request, "inventory/product_list.html", {
        "products": products,
        "low_stock_count": Product.objects.low_stock().count(),
        "categories": Category.objects.all(),
        "q": request.GET.get("q", ""),
        "selected_category": request.GET.get("category", ""),
    })


def _save_product(request, product, title, subtitle, verb):
    """Shared by Add Product (product is None) and Update Product."""
    if request.method == "POST":
        form = ProductForm(request.POST, request.FILES, instance=product)
        if form.is_valid():
            product = form.save()
            messages.success(request, f"Product {verb} successfully.")
            if product.is_low_stock:
                messages.warning(
                    request,
                    f"Low stock alert: {product.name} has {product.stock_quantity} left "
                    f"(low-stock level is {product.low_stock_level}).",
                )
            return redirect("inventory:product_list")
    else:
        form = ProductForm(instance=product)

    return render(request, "inventory/product_form.html", {
        "form": form,
        "title": title,
        "subtitle": subtitle,
        "cancel_url": reverse("inventory:product_list"),
    })


@permission_required("products")
def product_add(request):
    return _save_product(request, None, "Add Product", "Enter the product details", "added")


@permission_required("products")
def product_edit(request, pk):
    product = get_object_or_404(Product, pk=pk)
    return _save_product(request, product, "Update Product", "Change the product details", "updated")


@permission_required("products")
def product_delete(request, pk):
    """Delete Product: refuse if still in use, otherwise confirm, then delete."""
    product = get_object_or_404(Product, pk=pk)
    list_url = reverse("inventory:product_list")

    blockers = product_blockers(product)
    if blockers:
        messages.error(request, f"Product '{product}' cannot be deleted. " + " ".join(blockers))
        return redirect(list_url)

    if request.method == "POST":
        product.delete()
        messages.success(request, "Product deleted successfully.")
        return redirect(list_url)

    return render(request, "crud/confirm.html", {
        "title": "Delete product?",
        "message": f"Are you sure you want to delete {product}? This action cannot be undone.",
        "confirm_label": "Delete",
        "confirm_class": "btn-danger",
        "cancel_url": list_url,
    })


@login_required
def shop(request):
    """Customer page: browse products that are in stock and add them to the cart."""
    products = Product.objects.select_related("category").filter(stock_quantity__gt=0)
    q = request.GET.get("q", "").strip()
    category = request.GET.get("category", "").strip()
    if q:
        products = products.filter(name__icontains=q)
    if category.isdigit():
        products = products.filter(category_id=int(category))
    return render(request, "inventory/shop.html", {
        "products": products,
        "categories": Category.objects.all(),
        "q": q,
        "selected_category": category,
    })
