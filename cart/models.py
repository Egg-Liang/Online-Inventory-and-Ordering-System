from django.db import models
from django.conf import settings

# ⚠️ 等队友写好商品表后，取消下面这行的注释
# from products.models import Product

class Cart(models.Model):
    """购物车主表"""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='cart')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.username} 的购物车"

    @property
    def get_total_price(self):
        """自动计算购物车内所有商品的总价"""
        cart_items = self.items.all() # 找到所有关联的明细
        total = sum(item.get_total_price for item in cart_items)
        return total

    @property
    def get_total_quantity(self):
        """自动计算购物车内一共有多少件商品"""
        cart_items = self.items.all()
        total = sum(item.quantity for item in cart_items)
        return total


class CartItem(models.Model):
    """购物车里的具体商品明细"""
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name='items')
    
    # ⚠️ 等队友写好商品表后，换成：product = models.ForeignKey(Product, on_delete=models.CASCADE)
    product_name = models.CharField(max_length=100)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2) # 单价
    quantity = models.PositiveIntegerField(default=1) # 数量，只能是正数

    def __str__(self):
        return f"{self.quantity} x {self.product_name}"

    @property
    def get_total_price(self):
        """计算这一项商品的总价（单价 x 数量）"""
        return self.unit_price * self.quantity