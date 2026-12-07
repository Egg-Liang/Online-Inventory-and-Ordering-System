from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from .models import Cart, CartItem
from django.contrib import messages
from inventory.models import Product

@login_required
def cart_detail(request):
    """查看购物车页面"""
    # 如果用户没有购物车，自动创建一个
    cart, created = Cart.objects.get_or_create(user=request.user)
    return render(request, 'cart/cart_detail.html', {'cart': cart})

@login_required
def add_to_cart(request):
    """添加商品到购物车"""
    if request.method == 'POST':
        quantity = max(int(request.POST.get('quantity', 1) or 1), 1)
        product = Product.objects.filter(pk=request.POST.get('product_id')).first()
        if not product:
            messages.error(request, "Product not found.")
            return redirect('shop')
        # name and price always come from the database, never from the browser
        product_name = product.name
        unit_price = product.price
        if product.stock_quantity < quantity:
            messages.error(request, f"Only {product.stock_quantity} of {product.name} left in stock.")
            return redirect('shop')

        cart, created = Cart.objects.get_or_create(user=request.user)
        
        # 检查购物车里是不是已经有这个商品了
        cart_item, item_created = CartItem.objects.get_or_create(
            cart=cart, 
            product_name=product_name,
            defaults={'unit_price': unit_price}
        )
        
        if not item_created:
            # 如果已经存在，数量累加
            cart_item.quantity += quantity
        else:
            # 如果是新加的，设置数量
            cart_item.quantity = quantity
            
        if cart_item.quantity > product.stock_quantity:
            cart_item.quantity = product.stock_quantity
            messages.warning(request, f"Only {product.stock_quantity} of {product.name} in stock, so your cart was set to that amount.")
        cart_item.save()
        messages.success(request, f"{product_name} added to your cart.")
        
    return redirect('cart_detail') # 添加完跳回购物车页面

@login_required
def update_cart_item(request, item_id):
    """修改购物车里的商品数量（+ 或 -）"""
    if request.method == 'POST':
        cart_item = get_object_or_404(CartItem, id=item_id, cart__user=request.user)
        new_quantity = int(request.POST.get('quantity'))
        
        product = Product.objects.filter(name=cart_item.product_name).first()
        if product and new_quantity > product.stock_quantity:
            new_quantity = product.stock_quantity
            messages.warning(request, f"Only {product.stock_quantity} of {product.name} in stock.")
        if new_quantity > 0:
            cart_item.quantity = new_quantity
            cart_item.save()
        else:
            # 如果数量减到 0，直接删除该商品
            cart_item.delete()
            
    return redirect('cart_detail')

@login_required
def remove_cart_item(request, item_id):
    """彻底删除购物车里的某个商品"""
    cart_item = get_object_or_404(CartItem, id=item_id, cart__user=request.user)
    cart_item.delete()
    messages.info(request, "Item removed from your cart.")
    return redirect('cart_detail')