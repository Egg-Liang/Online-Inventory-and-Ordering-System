from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from .models import Cart, CartItem
from django.contrib import messages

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
        # 这里假设前端传过来了商品名字、价格和数量
        # (等队友的商品表做好后，这里改成通过 product_id 去数据库查)
        product_name = request.POST.get('product_name')
        unit_price = request.POST.get('unit_price')
        quantity = int(request.POST.get('quantity', 1))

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
            
        cart_item.save()
        messages.success(request, f"成功将 {product_name} 加入购物车！")
        
    return redirect('cart_detail') # 添加完跳回购物车页面

@login_required
def update_cart_item(request, item_id):
    """修改购物车里的商品数量（+ 或 -）"""
    if request.method == 'POST':
        cart_item = get_object_or_404(CartItem, id=item_id, cart__user=request.user)
        new_quantity = int(request.POST.get('quantity'))
        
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
    messages.info(request, "商品已从购物车移除。")
    return redirect('cart_detail')