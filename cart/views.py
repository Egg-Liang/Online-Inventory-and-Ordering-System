from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from inventory.models import Product

from .models import Cart, CartItem


def _to_quantity(value, default=1):
    """Turn form input into a whole number; anything else gives the default."""
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


@login_required
def cart_detail(request):
    """Show the cart. Prices are refreshed from the Product table every time."""
    cart, _ = Cart.objects.get_or_create(user=request.user)
    for warning in cart.refresh_prices():
        messages.warning(request, warning)
    return render(request, 'cart/cart_detail.html', {'cart': cart})


@require_POST
@login_required
def add_to_cart(request):
    """Add a product to the cart. Name and price come from the database, never the browser."""
    quantity = max(_to_quantity(request.POST.get('quantity'), 1), 1)
    product = Product.objects.filter(pk=_to_quantity(request.POST.get('product_id'), 0)).first()
    if not product:
        messages.error(request, "Product not found.")
        return redirect('shop')
    if product.stock_quantity < 1:
        messages.error(request, f"{product.name} is out of stock.")
        return redirect('shop')

    cart, _ = Cart.objects.get_or_create(user=request.user)
    cart_item = CartItem.objects.filter(cart=cart, product=product).first()
    if cart_item is None:
        # an older line may exist that only has the product name
        cart_item = CartItem.objects.filter(cart=cart, product__isnull=True, product_name=product.name).first()
    if cart_item is None:
        cart_item = CartItem(cart=cart, quantity=0)
    cart_item.product = product
    cart_item.product_name = product.name
    cart_item.unit_price = product.price
    cart_item.quantity += quantity

    if cart_item.quantity > product.stock_quantity:
        cart_item.quantity = product.stock_quantity
        messages.warning(request, f"Only {product.stock_quantity} of {product.name} in stock, "
                                  f"so your cart was set to that amount.")
    cart_item.save()
    messages.success(request, f"{product.name} added to your cart.")
    return redirect('cart_detail')


@require_POST
@login_required
def update_cart_item(request, item_id):
    """Change the quantity of a cart line (the + and - buttons)."""
    cart_item = get_object_or_404(CartItem, id=item_id, cart__user=request.user)
    new_quantity = _to_quantity(request.POST.get('quantity'), cart_item.quantity)

    product = cart_item.product or Product.objects.filter(name=cart_item.product_name).first()
    if product and new_quantity > product.stock_quantity:
        new_quantity = product.stock_quantity
        messages.warning(request, f"Only {product.stock_quantity} of {product.name} in stock.")
    if new_quantity > 0:
        cart_item.quantity = new_quantity
        cart_item.save()
    else:
        cart_item.delete()
    return redirect('cart_detail')


@require_POST
@login_required
def remove_cart_item(request, item_id):
    """Remove a line from the cart (POST only, so another site cannot trigger it)."""
    cart_item = get_object_or_404(CartItem, id=item_id, cart__user=request.user)
    cart_item.delete()
    messages.info(request, "Item removed from your cart.")
    return redirect('cart_detail')
