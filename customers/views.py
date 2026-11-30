from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import ProtectedError, Q
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render, redirect, get_object_or_404
from django.template.loader import get_template
from xhtml2pdf import pisa

from accounts.decorators import role_required
from .forms import CustomerForm, InvoiceForm
from .models import Customer, Invoice

STAFF = ("owner", "staff")


def _can_view(user, invoice):
    """Owner/Staff see everything. A customer sees only their own invoice."""
    if user.role in STAFF:
        return True
    return invoice.order.customer.user_id == user.id


# ---------------- Customer CRUD (Owner + Staff) ----------------
@role_required(*STAFF)
def customer_list(request):
    q = request.GET.get("q", "").strip()
    customers = Customer.objects.select_related("user").order_by("user__username")
    if q:
        customers = customers.filter(Q(user__username__icontains=q) |
                                     Q(user__first_name__icontains=q) |
                                     Q(user__last_name__icontains=q) |
                                     Q(user__email__icontains=q))
    return render(request, "customers/customer_list.html", {"customers": customers, "q": q})


@role_required(*STAFF)
def customer_create(request):
    form = CustomerForm(request.POST or None)
    if form.is_valid():
        form.save()
        messages.success(request, "Customer created.")
        return redirect("customer_list")
    return render(request, "customers/customer_form.html", {"form": form, "title": "Add Customer"})


@role_required(*STAFF)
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
        try:
            customer.user.delete()          # also deletes the Customer profile
            messages.success(request, "Customer deleted.")
        except ProtectedError:
            messages.error(request, "This customer has invoices and cannot be deleted.")
        return redirect("customer_list")
    return render(request, "customers/customer_confirm_delete.html", {"customer": customer})


# ---------------- Invoices ----------------
@login_required
def invoice_list(request):
    if request.user.role in STAFF:
        invoices = Invoice.objects.select_related("order__customer__user")
    else:
        invoices = Invoice.objects.filter(order__customer__user=request.user)
    return render(request, "customers/invoice_list.html", {"invoices": invoices.order_by("-issued_at")})


@role_required(*STAFF)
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
    return render(request, "customers/invoice_detail.html", {"invoice": invoice})


@role_required(*STAFF)
def invoice_cancel(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    if request.method == "POST":
        invoice.status = "cancelled"
        invoice.save()
        messages.success(request, "Invoice cancelled.")
    return redirect("invoice_detail", pk=pk)


# ---------------- UNIQUE FEATURE: PDF invoice ----------------
@login_required
def invoice_pdf(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    if not _can_view(request.user, invoice):
        return HttpResponseForbidden("This is not your invoice.")
    html = get_template("customers/invoice_pdf.html").render({"invoice": invoice})
    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{invoice.invoice_no}.pdf"'
    result = pisa.CreatePDF(html, dest=response)
    if result.err:
        return HttpResponse("Could not create the PDF.", status=500)
    return response