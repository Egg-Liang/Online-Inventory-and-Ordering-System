from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from .models import Order, OrderItem
from cart.models import Cart, CartItem  # 借用你写的购物车模块
from django.db.models import Q 
import re

@login_required
def checkout(request):
    """处理结账逻辑：把购物车变成订单"""
    cart = Cart.objects.filter(user=request.user).first()
    
    # 如果购物车是空的，不让他结账
    if not cart or not cart.items.exists():
        messages.warning(request, "Your cart is empty, please add some items.")
        return redirect('cart_detail') # 跳回购物车页面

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
        if not re.fullmatch(r'\+?[0-9][0-9 \-]{7,14}[0-9]', phone):
            errors['phone'] = 'Enter a valid phone number, e.g. 0123456789'

    if request.method == 'POST' and not errors:
        # 2. 创建订单主表记录
        order = Order.objects.create(
            user=request.user,
            full_name=full_name,
            phone=phone,
            notes=notes,
            total_amount=cart.get_total_price # 借用购物车算好的总价
        )

        # 3. 把购物车里的东西，复制到订单明细里
        for item in cart.items.all():
            OrderItem.objects.create(
                order=order,
                product_name=item.product_name,
                quantity=item.quantity,
                price=item.unit_price
            )

        # 4. 清空购物车（因为已经结账了）
        cart.items.all().delete()

        messages.success(request, f"Order {order.order_number} created successfully!")
        # 结账成功后跳转到成功页
        return render(request, 'orders/order_success.html', {'order': order})

    # 如果是 GET 请求，展示结账页面（填地址）
    return render(request, 'orders/checkout.html', {'cart': cart, 'errors': errors, 'values': values})


@login_required
def order_list(request):
    """查看我的订单列表（支持搜索和筛选）"""
    if request.user.is_staff_member:
        orders = Order.objects.all().order_by('-created_at')
    else:
        orders = Order.objects.filter(user=request.user).order_by('-created_at')
        
    # 获取前端传过来的搜索词 (q) 和 状态 (status)
    query = request.GET.get('q')
    status = request.GET.get('status')

    # 如果有搜索词，去订单号和客户名字里找
    if query:
        orders = orders.filter(
            Q(order_number__icontains=query) | 
            Q(full_name__icontains=query)
        )
        
    # 如果有选状态，就筛选状态
    if status:
        orders = orders.filter(status=status)

    return render(request, 'orders/order_list.html', {'orders': orders})

@login_required
def order_detail(request, order_id):
    """查看单个订单详情（包含物流追踪）"""
    order = get_object_or_404(Order, id=order_id)
    
    # 安全防护：普通客户不能看别人的订单
    if not request.user.is_staff_member and order.user != request.user:
        messages.error(request, "You are not authorized to view this order.")
        return redirect('order_list')

    return render(request, 'orders/order_detail.html', {'order': order})


@login_required
def update_order_status(request, order_id):
    """员工更新订单状态（发货、完成等）"""
    # 只有员工才能改状态
    if not request.user.is_staff_member:
        return redirect('order_list')

    order = get_object_or_404(Order, id=order_id)
    
    if request.method == 'POST':
        new_status = request.POST.get('status')
        if new_status in dict(Order.STATUS_CHOICES):
            order.status = new_status
            order.save()
            messages.success(request, f"Order {order.order_number} status has been updated to {new_status}")
            
    return redirect('order_detail', order_id=order.id)