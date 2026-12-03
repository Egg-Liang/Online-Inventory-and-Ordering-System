from django.urls import path

from . import views

app_name = "suppliers"

urlpatterns = [
    path("", views.supplier_list, name="supplier_list"),
    path("add/", views.supplier_add, name="supplier_add"),
    path("<int:pk>/edit/", views.supplier_edit, name="supplier_edit"),
    path("<int:pk>/delete/", views.supplier_delete, name="supplier_delete"),
    path("orders/", views.purchase_order_list, name="po_list"),
    path("orders/new/", views.purchase_order_create, name="po_create"),
    path("orders/<int:pk>/", views.purchase_order_detail, name="po_detail"),
    path("orders/<int:pk>/edit/", views.purchase_order_edit, name="po_edit"),
    path("orders/<int:pk>/cancel/", views.purchase_order_cancel, name="po_cancel"),
    path("orders/<int:pk>/receive/", views.purchase_order_receive, name="po_receive"),
]
