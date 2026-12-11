from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from cart.models import Cart
from core.validators import PHONE_ERROR, PHONE_RE
from inventory.models import Product

from .models import Order, OrderItem

def _place_order(request, cart, full_name, phone, notes):
    """Turn the cart into an order and take the stock, all or nothing.

    The product rows are locked while we check, so two customers cannot buy the
    same last items. Returns the Order, or None if something could not be bought
    (the reason is added to the messages).
    """
    cart.refresh_prices()
    with transaction.atomic():
        items = list(cart.items.select_related('product'))
        locked = {p.pk: p for p in Product.objects.select_for_update()
                  .filter(pk__in=[i.product_id for i in items if i.product_id])}
        problems = []
        for item in items:
            product = locked.get(item.product_id)
            if product is None:
                problems.append(f"{item.product_name} is no longer available.")
            elif product.stock_quantity < item.quantity:
                problems.append(f"Only {product.stock_quantity} of {product.name} left in stock "
                                f"(you have {item.quantity} in your cart).")
        if problems:
            for text in problems:
                messages.error(request, text)
            return None

        order = Order.objects.create(
            user=request.user, full_name=full_name, phone=phone, notes=notes,
            total_amount=sum(locked[i.product_id].price * i.quantity for i in items),
        )
        for item in items:
            product = locked[item.product_id]
            OrderItem.objects.create(order=order, product=product, product_name=product.name,
                                     quantity=item.quantity, price=product.price)
            Product.objects.filter(pk=product.pk).update(stock_quantity=F('stock_quantity') - item.quantity)
        cart.items.all().delete()
    return order


@login_required
def checkout(request):
    cart = Cart.objects.filter(user=request.user).first()
    
    if not cart or not cart.items.exists():
        messages.warning(request, "shopping cart is empty—go ahead and start shopping!")
        return redirect('cart_detail') 

    errors = {}
    values = {
        'full_name': request.user.get_full_name(),
        'phone': getattr(request.user, 'phone', '') or '',
        'notes': '',
    }

    if request.method == 'POST':
        # 1. Read and validate the contact details
        full_name = request.POST.get('full_name', '').strip()
        phone = request.POST.get('phone', '').strip()
        notes = request.POST.get('notes', '').strip()
        values = {'full_name': full_name, 'phone': phone, 'notes': notes}

        if not full_name:
            errors['full_name'] = 'Please enter your full name.'
        if not PHONE_RE.fullmatch(phone):
            errors['phone'] = PHONE_ERROR

    if request.method == 'POST' and not errors:
        order = _place_order(request, cart, full_name, phone, notes)
        if order:
            messages.success(request, f"Order {order.order_number} created successfully!")
            return render(request, 'orders/order_success.html', {'order': order})
        return redirect('cart_detail')

    return render(request, 'orders/checkout.html', {'cart': cart, 'errors': errors, 'values': values})


@login_required
def order_list(request):
    if request.user.can_manage_orders:
        orders = Order.objects.all().order_by('-created_at')
    else:
        orders = Order.objects.filter(user=request.user).order_by('-created_at')
        
    query = request.GET.get('q')
    status = request.GET.get('status')

    if query:
        orders = orders.filter(
            Q(order_number__icontains=query) | 
            Q(full_name__icontains=query)
        )
        
    if status:
        orders = orders.filter(status=status)

    return render(request, 'orders/order_list.html', {'orders': orders})

@login_required
def order_detail(request, order_id):
    order = get_object_or_404(Order, id=order_id)
    
    if not request.user.can_manage_orders and order.user != request.user:
        messages.error(request, "You do not have permission to view this order.")
        return redirect('order_list')

    return render(request, 'orders/order_detail.html', {'order': order})


@require_POST
@login_required
def update_order_status(request, order_id):
    """Staff moves an order along (Pending -> Processing -> Ready -> Completed)."""
    if not request.user.can_manage_orders:
        return redirect('order_list')

    order = get_object_or_404(Order, id=order_id)
    new_status = request.POST.get('status')

    if order.is_final:
        messages.error(request, f"Order {order.order_number} is {order.status} and can no longer be changed.")
    elif new_status == 'Cancelled':
        order.cancel()
        messages.success(request, f"Order {order.order_number} was cancelled and its stock was put back.")
    elif new_status in dict(Order.STATUS_CHOICES):
        order.status = new_status
        order.save()
        messages.success(request, f"Order {order.order_number} status has been updated to {new_status}")
    return redirect('order_detail', order_id=order.id)


@require_http_methods(["GET", "POST"])
@login_required
def cancel_order(request, order_id):
    """Cancel an order and put its stock back.

    Staff can cancel any open order. A customer can cancel their own order
    only while it is still Pending (staff have not started on it).
    GET shows a confirmation page (used when JavaScript is off); POST cancels.
    """
    order = get_object_or_404(Order, id=order_id)
    own_pending = order.user_id == request.user.id and order.status == 'Pending'
    if not (request.user.can_manage_orders or own_pending):
        messages.error(request, "You cannot cancel this order.")
        return redirect('order_list')
    if request.method == 'GET':
        if order.is_final:
            messages.error(request, f"Order {order.order_number} is {order.status} and cannot be cancelled.")
            return redirect('order_detail', order_id=order.id)
        return render(request, "crud/confirm.html", {
            "title": "Cancel order?",
            "message": f"Cancel order {order.order_number}? Its stock will be put back. This action cannot be undone.",
            "confirm_label": "Yes, cancel order",
            "confirm_class": "btn-danger",
            "cancel_url": reverse("order_detail", args=[order.id]),
        })
    if order.cancel():
        messages.success(request, f"Order {order.order_number} was cancelled.")
    else:
        messages.error(request, f"Order {order.order_number} is {order.status} and cannot be cancelled.")
    return redirect('order_detail', order_id=order.id)
