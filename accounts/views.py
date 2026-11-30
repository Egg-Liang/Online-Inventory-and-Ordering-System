from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.auth import login
from django.contrib import messages
from .decorators import role_required
from .forms import RegistrationForm, UserForm
from .models import User


def register(request):
    form = RegistrationForm(request.POST or None)
    if form.is_valid():
        user = form.save(commit=False)
        user.role = "customer"  # Set the role to "customer" for public sign-up noone can self signup as staff or owner
        user.save()
        login(request, user)
        messages.success(request, "Registration successful.")
        return redirect("dashboard")
    return render(request, "accounts/register.html", {"form": form})

@login_required
def dashboard(request):
    return render(request, "accounts/dashboard.html")

@role_required("owner")
def user_list(request):
    users = User.objects.all().order_by("role", "username")
    return render(request, "accounts/user_list.html", {"users": users})

@role_required("owner")
def user_create(request):
    form = UserForm(request.POST or None)
    if form.is_valid():
        form.save()
        messages.success(request, "User created successfully.")
        return redirect("user_list")
    return render(request, "accounts/user_form.html", {"form": form, "title": "Create User"})

@role_required("owner")
def user_update(request, pk):
    user = get_object_or_404(User, pk=pk)
    form = UserForm(request.POST or None, instance=user)
    if form.is_valid():
        form.save()
        messages.success(request, "User updated successfully.")
        return redirect("user_list")
    return render(request, "accounts/user_form.html", {"form": form, "title": "Update User"})

@role_required("owner")
def user_delete(request, pk):
    user = get_object_or_404(User, pk=pk)
    if user == request.user:
        messages.error(request, "You cannot delete your own account.")
        return redirect("user_list")
    if request.method == "POST":
        user.delete()
        messages.success(request, "User deleted successfully.")
        return redirect("user_list")
    return render(request, "accounts/user_confirm_delete.html", {"user": user})