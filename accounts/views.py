from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db.models import ProtectedError, Case, Count, IntegerField, Q, Value, When
from django.shortcuts import render, redirect, get_object_or_404

from inventory.models import Product
from orders.models import Order
from .decorators import role_required
from .forms import RegistrationForm, UserForm
from .permissions import PERMISSIONS, ROLE_PERMISSIONS, STAFF_ASSIGNABLE, OWNER_ONLY
from .models import User

# What each built-in role is for (shown on Manage Roles)
ROLE_INFO = [
    ("owner", "Owner", "Full access to every module"),
    ("staff", "Staff", "Manages products, suppliers, orders and customers"),
    ("customer", "Customer", "Browses products and places orders"),
]



def register(request):
    form = RegistrationForm(request.POST or None)
    if form.is_valid():
        user = form.save()          # always a customer: nobody can self-register as owner or staff
        login(request, user)
        messages.success(request, "Registration successful.")
        return redirect("dashboard")
    return render(request, "accounts/register.html", {"form": form})


@login_required
def dashboard(request):
    if request.user.role not in ("owner", "staff") and not request.user.is_staff:
        return redirect("shop")      # customers have no dashboard: the Shop is their home page
    ctx = {"show_stats": False}
    if request.user.role in ("owner", "staff") and request.user.has_permission("dashboard"):
        ctx["show_stats"] = True
        ctx.update(
            customers_count=User.objects.filter(role="customer").count(),
            pending_orders=Order.objects.filter(status="Pending").count(),
            recent_orders=Order.objects.order_by("-created_at")[:3],
            products_count=Product.objects.count(),
            low_stock_count=Product.objects.low_stock().count(),
            low_stock_products=[
                {"name": p.name, "stock": p.stock_quantity, "level": p.low_stock_level,
                 "status": "low" if p.stock_quantity == 0 or p.stock_quantity < p.low_stock_level else "soon"}
                for p in Product.objects.low_stock().order_by("stock_quantity")[:5]
            ],
        )
    return render(request, "accounts/dashboard.html", ctx)


ROLE_ORDER = Case(
    When(role="owner", then=Value(0)), When(role="staff", then=Value(1)), default=Value(2),
    output_field=IntegerField())


def _user_queryset(q=""):
    users = User.objects.annotate(role_order=ROLE_ORDER).order_by("role_order", "first_name", "username")
    if q:
        users = users.filter(Q(first_name__icontains=q) | Q(last_name__icontains=q) |
                             Q(email__icontains=q) | Q(username__icontains=q))
    return users


# ---------- User CRUD (Owner only) ----------
@role_required("owner")
def user_list(request):
    q = request.GET.get("q", "").strip()
    return render(request, "accounts/user_list.html", {"users": _user_queryset(q), "q": q})


@role_required("owner")
def user_create(request):
    form = UserForm(request.POST or None, current_user=request.user)
    if form.is_valid():
        form.save()
        messages.success(request, "User created successfully.")
        return redirect("user_list")
    return render(request, "accounts/user_form.html", {"form": form, "title": "Add User"})


@role_required("owner")
def user_update(request, pk):
    user = get_object_or_404(User, pk=pk)
    form = UserForm(request.POST or None, instance=user, current_user=request.user)
    if form.is_valid():
        form.save()
        messages.success(request, "User updated successfully.")
        return redirect("user_list")
    return render(request, "accounts/user_form.html", {"form": form, "title": "Edit User"})


@role_required("owner")
def user_delete(request, pk):
    user = get_object_or_404(User, pk=pk)
    if user == request.user:
        messages.error(request, "You cannot delete your own account.")
        return redirect("user_list")
    if request.method == "POST":
        if user.orders.exists():
            messages.error(request, "This user has orders and cannot be deleted. Set the user to Inactive instead.")
            return redirect("user_list")
        try:
            user.delete()
        except ProtectedError:
            messages.error(request, "This user is linked to invoices and cannot be deleted. Set the user to Inactive instead.")
            return redirect("user_list")
        messages.success(request, "User deleted successfully.")
        return redirect("user_list")
    # GET: show the Manage Users list with the "Delete user?" pop-up on top (as in the design)
    return render(request, "accounts/user_list.html",
                  {"users": _user_queryset(), "q": "", "delete_target": user,
                   "delete_text": f"Are you sure you want to delete {user.get_full_name() or user.username}? This action cannot be undone."})


# ---------- Roles ----------
@role_required("owner")
def role_list(request):
    counts = dict(User.objects.values_list("role").annotate(n=Count("id")))
    roles = [{"key": k, "name": n, "description": d, "users": counts.get(k, 0)} for k, n, d in ROLE_INFO]
    return render(request, "accounts/role_list.html", {"roles": roles})


@role_required("owner")
def role_assign(request):
    users = list(User.objects.annotate(role_order=ROLE_ORDER).order_by("role_order", "first_name", "username"))
    selected = None
    pk = request.POST.get("user") or request.GET.get("user")
    if pk and str(pk).isdigit():
        selected = next((u for u in users if u.pk == int(pk)), None)
    selected = selected or (users[0] if users else None)

    if request.method == "POST" and selected:
        role = request.POST.get("role")
        if role not in dict(User.ROLES):
            messages.error(request, "Choose a valid role.")
        elif selected == request.user and role != "owner":
            messages.error(request, "You cannot remove your own Owner access.")
        else:
            selected.role = role
            if role == "staff":
                # the ticked boxes (only the ones a Staff member may be given)
                selected.custom_permissions = [k for k in request.POST.getlist("perms") if k in STAFF_ASSIGNABLE]
            else:
                selected.custom_permissions = None
            selected.save(update_fields=["role", "custom_permissions"])
            messages.success(request, f"Role updated for {selected.get_full_name() or selected.username}.")
        return redirect(f"{request.path}?user={selected.pk}")

    return render(request, "accounts/role_assign.html", {
        "users": users, "selected": selected, "role_choices": User.ROLES,
        "permissions": PERMISSIONS, "role_permissions": ROLE_PERMISSIONS,
        "selected_perms": sorted(selected.permission_keys) if selected else [],
        "assignable": STAFF_ASSIGNABLE, "owner_only": OWNER_ONLY,
        "staff_current": sorted(selected.permission_keys) if selected and selected.role == "staff" else ROLE_PERMISSIONS["staff"],
    })
