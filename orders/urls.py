from django.urls import path
from . import views

urlpatterns = [
    path('checkout/', views.checkout, name='checkout'),
    path('my-orders/', views.order_list, name='order_list'),
    path('my-orders/<int:order_id>/', views.order_detail, name='order_detail'),
    path('my-orders/<int:order_id>/update-status/', views.update_order_status, name='update_order_status'),
    path('my-orders/<int:order_id>/cancel/', views.cancel_order, name='cancel_order'),
]