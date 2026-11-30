from django.contrib import admin
# 从当前 orders/models.py 导入订单相关的表
from .models import Order, OrderItem

admin.site.register(Order)
admin.site.register(OrderItem)