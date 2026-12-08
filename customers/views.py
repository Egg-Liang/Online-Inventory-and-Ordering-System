from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import ProtectedError, Q
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render, redirect, get_object_or_404
from django.template.loader import get_template
from xhtml2pdf import pisa

from accounts.decorators import role_required
from core.mixins import permission_required
from .forms import CustomerForm, InvoiceForm
from .models import Customer, Invoice

STAFF = ("owner", "staff")


def user_can_manage(user):
    return user.has_permission("invoices") and user.role in STAFF


def _can_view(user, invoice):
    """Anyone with the Manage invoices permission sees everything. Everyone else sees only their own."""
    if user.has_permission("invoices") and user.role in STAFF:
        return True
    return invoice.order.user_id == user.id


# ---------------- Customer CRUD (Owner + Staff) ----------------
@permission_required("customers")
def customer_list(request):
    q = request.GET.get("q", "").strip()
    customers = Customer.objects.select_related("user").order_by("user__username")
    if q:
        customers = customers.filter(Q(user__username__icontains=q) |
                                     Q(user__first_name__icontains=q) |
                                     Q(user__last_name__icontains=q) |
                                     Q(user__email__icontains=q))
    return render(request, "customers/customer_list.html", {"customers": customers, "q": q})


@permission_required("customers")
def customer_create(request):
    form = CustomerForm(request.POST or None)
    if form.is_valid():
        form.save()
        messages.success(request, "Customer created.")
        return redirect("customer_list")
    return render(request, "customers/customer_form.html", {"form": form, "title": "Add Customer"})


@permission_required("customers")
def customer_update(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    form = CustomerForm(request.POST or None, instance=customer)
    if form.is_valid():
        form.save()
        messages.success(request, "Customer updated.")
        return redirect("customer_list")
    return render(request, "customers/customer_form.html", {"form": form, "title": "Edit Customer"})


@role_required("owner")
def customer_delete(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    if request.method == "POST":
        if customer.user.orders.exists():
            messages.error(request, "This customer has orders and cannot be deleted.")
            return redirect("customer_list")
        try:
            customer.user.delete()          # also deletes the Customer profile
            messages.success(request, "Customer deleted.")
        except ProtectedError:
            messages.error(request, "This customer has invoices and cannot be deleted.")
        return redirect("customer_list")
    # GET: show the customer list with the "Delete customer?" pop-up on top (as in the design)
    customers = Customer.objects.select_related("user").order_by("user__username")
    return render(request, "customers/customer_list.html", {
        "customers": customers, "q": "", "delete_target": customer,
        "delete_text": f"Are you sure you want to delete {customer}? This action cannot be undone."})


# ---------------- Invoices ----------------
@login_required
def invoice_list(request):
    if request.user.has_permission("invoices") and request.user.role in STAFF:
        invoices = Invoice.objects.select_related("order__user")
    else:
        invoices = Invoice.objects.filter(order__user=request.user)
    return render(request, "customers/invoice_list.html", {"invoices": invoices.order_by("-issued_at"),
                   "can_manage": request.user.has_permission("invoices") and request.user.role in STAFF})


@permission_required("invoices")
def invoice_create(request):
    form = InvoiceForm(request.POST or None)
    if form.is_valid():
        invoice = form.save()
        messages.success(request, f"Invoice {invoice.invoice_no} created.")
        return redirect("invoice_detail", pk=invoice.pk)
    return render(request, "customers/invoice_form.html", {"form": form})


@login_required
def invoice_detail(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    if not _can_view(request.user, invoice):
        return HttpResponseForbidden("This is not your invoice.")
    return render(request, "customers/invoice_detail.html", {"invoice": invoice, "can_manage": user_can_manage(request.user)})


@permission_required("invoices")
def invoice_cancel(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    if invoice.status == "cancelled":
        messages.info(request, "This invoice is already cancelled.")
        return redirect("invoice_detail", pk=pk)
    if request.method == "POST":
        invoice.status = "cancelled"
        invoice.save()
        messages.success(request, "Invoice cancelled.")
        return redirect("invoice_detail", pk=pk)
    # GET: show the invoice with the "Cancel invoice?" pop-up on top
    return render(request, "customers/invoice_detail.html", {"invoice": invoice, "confirm_cancel": True, "can_manage": True})


# ---------------- UNIQUE FEATURE: PDF invoice ----------------
@login_required
def invoice_pdf(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    if not _can_view(request.user, invoice):
        return HttpResponseForbidden("This is not your invoice.")
    logo_data = ""
    try:
        import base64
        from django.conf import settings
        logo_data = base64.b64encode((settings.BASE_DIR / "static" / "img" / "logo.png").read_bytes()).decode()
    except OSError:
        pass  # invoice still works without the logo
    html = get_template("customers/invoice_pdf.html").render({"invoice": invoice, "logo_data": logo_data})
    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{invoice.invoice_no}.pdf"'
    result = pisa.CreatePDF(html, dest=response)
    if result.err:
        return HttpResponse("Could not create the PDF.", status=500)
    return response