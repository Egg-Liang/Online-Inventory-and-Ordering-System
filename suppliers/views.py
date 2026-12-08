from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from core.mixins import permission_required

from .forms import PurchaseOrderForm, PurchaseOrderItemFormSet, SupplierForm
from .models import PurchaseOrder, Supplier
from .services import (
    cancel_purchase_order,
    create_purchase_order,
    default_dates,
    receive_purchase_order,
    suggest_draft_items,
    supplier_blockers,
    update_purchase_order,
)

PO_FORM_TEMPLATE = "suppliers/purchaseorder_form.html"


# ------------------------------------------------------------------ suppliers
@permission_required("suppliers")
def supplier_list(request):
    suppliers = Supplier.objects.annotate(product_count=Count("products"))
    q = request.GET.get("q", "").strip()
    if q:
        suppliers = suppliers.filter(name__icontains=q)
    return render(request, "suppliers/supplier_list.html", {
        "suppliers": suppliers,
        "q": request.GET.get("q", ""),
    })


def _save_supplier(request, supplier, title, subtitle, verb):
    """Shared by Add Supplier (supplier is None) and Update Supplier."""
    if request.method == "POST":
        form = SupplierForm(request.POST, instance=supplier)
        if form.is_valid():
            form.save()
            messages.success(request, f"Supplier {verb} successfully.")
            return redirect("suppliers:supplier_list")
    else:
        form = SupplierForm(instance=supplier)

    return render(request, "suppliers/supplier_form.html", {
        "form": form,
        "title": title,
        "subtitle": subtitle,
        "cancel_url": reverse("suppliers:supplier_list"),
    })


@permission_required("suppliers")
def supplier_add(request):
    return _save_supplier(request, None, "Add Supplier", "Enter the supplier details", "added")


@permission_required("suppliers")
def supplier_edit(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    return _save_supplier(
        request, supplier, "Update Supplier", "Change the supplier details", "updated")


@permission_required("suppliers")
def supplier_delete(request, pk):
    """Delete Supplier: refuse if it has 'Ordered' orders, otherwise confirm, then delete."""
    supplier = get_object_or_404(Supplier, pk=pk)
    list_url = reverse("suppliers:supplier_list")

    blockers = supplier_blockers(supplier)
    if blockers:
        messages.error(request, f"Supplier '{supplier}' cannot be deleted. " + " ".join(blockers))
        return redirect(list_url)

    if request.method == "POST":
        supplier.delete()
        messages.success(request, "Supplier deleted successfully.")
        return redirect(list_url)

    return render(request, "crud/confirm.html", {
        "title": "Delete supplier?",
        "message": f"Are you sure you want to delete {supplier}? This action cannot be undone.",
        "confirm_label": "Delete",
        "confirm_class": "btn-danger",
        "cancel_url": list_url,
    })


# ------------------------------------------------------------ purchase orders
@permission_required("suppliers")
def purchase_order_list(request):
    # item_count and order_total are worked out by the database for each order
    orders = PurchaseOrder.objects.annotate(
        item_count=Count("items"),
        order_total=Sum(ExpressionWrapper(
            F("items__quantity") * F("items__unit_cost"),
            output_field=DecimalField(max_digits=12, decimal_places=2),
        )),
    )

    q = request.GET.get("q", "").strip()
    if q:
        # match the supplier name, or the PO number ("PO-0012" or just "12")
        condition = Q(supplier_name__icontains=q)
        digits = q.upper().replace("PO-", "").replace("PO", "").strip().lstrip("0")
        if digits.isdigit():
            condition |= Q(pk=int(digits))
        orders = orders.filter(condition)

    status = request.GET.get("status", "")
    if status in PurchaseOrder.Status.values:
        orders = orders.filter(status=status)

    return render(request, "suppliers/purchaseorder_list.html", {
        "orders": orders,
        "statuses": PurchaseOrder.Status.choices,
        "q": request.GET.get("q", ""),
        "selected_status": status,
    })


@permission_required("suppliers")
def purchase_order_detail(request, pk):
    order = get_object_or_404(PurchaseOrder, pk=pk)
    return render(request, "suppliers/purchaseorder_detail.html", {"order": order})


def _po_page(request, **context):
    return render(request, PO_FORM_TEMPLATE, context)


@permission_required("suppliers")
def purchase_order_create(request):
    """Record Purchase Order (flowchart 2.2.2.2.4).

    The supplier dropdown reloads the page with ?supplier=<id>. The item rows
    then start pre-filled with that supplier's low-stock products.
    """
    base = {"mode": "create", "suppliers": Supplier.objects.all(),
            "supplier": None, "po_form": None, "formset": None}

    supplier_id = request.GET.get("supplier")
    if not supplier_id:
        return _po_page(request, **base)
    try:
        supplier = Supplier.objects.get(pk=supplier_id)
    except (Supplier.DoesNotExist, ValueError):
        messages.error(request, "That supplier does not exist.")
        return _po_page(request, **base)
    base["supplier"] = supplier

    if not supplier.products.exists():
        messages.error(
            request,
            f"{supplier.name} has no products yet. Choose this supplier on a product first.",
        )
        return _po_page(request, **base)

    if request.method == "POST":
        po_form = PurchaseOrderForm(request.POST)
        formset = PurchaseOrderItemFormSet(request.POST, supplier=supplier)
        valid = po_form.is_valid()
        valid = formset.is_valid() and valid
        if valid:
            try:
                order = create_purchase_order(
                    supplier=supplier, items=formset.get_items(), user=request.user,
                    order_date=po_form.cleaned_data["order_date"],
                    expected_delivery=po_form.cleaned_data["expected_delivery"],
                )
            except ValidationError as exc:
                messages.error(request, " ".join(exc.messages))
            else:
                messages.success(request, f"Purchase order {order.reference} recorded successfully.")
                return redirect("suppliers:po_detail", pk=order.pk)
    else:
        order_date, expected = default_dates(supplier)
        po_form = PurchaseOrderForm(initial={"order_date": order_date, "expected_delivery": expected})
        draft = suggest_draft_items(supplier)
        formset = PurchaseOrderItemFormSet(
            initial=[
                {"product": d["product"].pk, "quantity": d["quantity"], "unit_cost": d["unit_cost"]}
                for d in draft
            ],
            supplier=supplier,
        )
        if draft:
            plural = "" if len(draft) == 1 else "s"
            messages.info(
                request,
                f"Draft pre-filled from {len(draft)} low-stock product{plural}. "
                "Review and adjust before saving.",
            )

    return _po_page(request, **{**base, "po_form": po_form, "formset": formset})


@permission_required("suppliers")
def purchase_order_edit(request, pk):
    order = get_object_or_404(PurchaseOrder, pk=pk)
    detail_url = reverse("suppliers:po_detail", args=[order.pk])
    if not order.is_open:
        messages.error(request, "Only purchase orders with status 'Ordered' can be edited.")
        return redirect(detail_url)
    supplier = order.supplier
    if supplier is None:
        messages.error(request, "The supplier of this order no longer exists, so it cannot be edited.")
        return redirect(detail_url)

    if request.method == "POST":
        po_form = PurchaseOrderForm(request.POST)
        formset = PurchaseOrderItemFormSet(request.POST, supplier=supplier)
        valid = po_form.is_valid()
        valid = formset.is_valid() and valid
        if valid:
            try:
                update_purchase_order(
                    order, items=formset.get_items(),
                    order_date=po_form.cleaned_data["order_date"],
                    expected_delivery=po_form.cleaned_data["expected_delivery"],
                )
            except ValidationError as exc:
                messages.error(request, " ".join(exc.messages))
            else:
                messages.success(request, f"Purchase order {order.reference} updated successfully.")
                return redirect(detail_url)
    else:
        po_form = PurchaseOrderForm(initial={
            "order_date": order.order_date, "expected_delivery": order.expected_delivery})
        formset = PurchaseOrderItemFormSet(
            initial=[
                {"product": item.product_id, "quantity": item.quantity, "unit_cost": item.unit_cost}
                for item in order.items.all() if item.product_id
            ],
            supplier=supplier,
        )

    return _po_page(
        request, mode="edit", order=order, supplier=supplier, suppliers=None,
        po_form=po_form, formset=formset,
    )


@permission_required("suppliers")
def purchase_order_cancel(request, pk):
    order = get_object_or_404(PurchaseOrder, pk=pk)
    detail_url = reverse("suppliers:po_detail", args=[order.pk])
    if not order.is_open:
        messages.error(request, "Only purchase orders with status 'Ordered' can be cancelled.")
        return redirect(detail_url)
    if request.method == "POST":
        try:
            cancel_purchase_order(order)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        else:
            messages.success(request, f"Purchase order {order.reference} cancelled.")
        return redirect(detail_url)
    return render(request, "crud/confirm.html", {
        "title": "Cancel order?",
        "message": f"Cancel purchase order {order.reference} to {order.supplier_name}? "
                   "Product stock will not change.",
        "confirm_label": "Cancel order",
        "confirm_class": "btn-danger",
        "cancel_url": detail_url,
    })


@permission_required("suppliers")
def purchase_order_receive(request, pk):
    order = get_object_or_404(PurchaseOrder, pk=pk)
    detail_url = reverse("suppliers:po_detail", args=[order.pk])
    if not order.is_open:
        messages.error(request, "Delivery cannot be received: the order is not in 'Ordered' status.")
        return redirect(detail_url)
    if request.method == "POST":
        try:
            receive_purchase_order(order)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        else:
            messages.success(request, f"{order.reference} received. Product stock has been updated.")
        return redirect(detail_url)
    return render(request, "crud/confirm.html", {
        "title": "Mark as received?",
        "message": "Confirm that the delivery has arrived. The ordered quantities "
                   "will be added to product stock.",
        "confirm_label": "Mark as received",
        "confirm_class": "btn-success",
        "cancel_url": detail_url,
        "items": order.items.all(),
    })
