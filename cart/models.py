from django.db import models
from django.conf import settings

from inventory.models import Product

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

    def refresh_prices(self):
        """Bring every line up to date with the Product table.

        Fills in the product link for old lines that only have a name, copies
        the current price, and returns a list of warnings for the customer.
        """
        warnings = []
        for item in self.items.select_related("product"):
            if item.product_id is None:
                item.product = Product.objects.filter(name=item.product_name).first()
                if item.product is None:
                    warnings.append(f"{item.product_name} is no longer available.")
                    continue
            product = item.product
            if item.unit_price != product.price:
                warnings.append(f"The price of {product.name} changed to RM {product.price:.2f}.")
                item.unit_price = product.price
            item.save()
        return warnings

    @property
    def get_total_quantity(self):
        """自动计算购物车内一共有多少件商品"""
        cart_items = self.items.all()
        total = sum(item.quantity for item in cart_items)
        return total


class CartItem(models.Model):
    """购物车里的具体商品明细"""
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name='items')
    
    # The real product. Stock is checked and reduced through this link.
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    product_name = models.CharField(max_length=100)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2) # 单价
    quantity = models.PositiveIntegerField(default=1) # 数量，只能是正数

    def __str__(self):
        return f"{self.quantity} x {self.product_name}"

    @property
    def get_total_price(self):
        """计算这一项商品的总价（单价 x 数量）"""
        return self.unit_price * self.quantity