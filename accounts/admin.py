from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User

@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("Role", {"fields": ("role", "phone")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("Role", {"fields": ("role", "phone")}),)
    list_display = UserAdmin.list_display + ("username", "email", "role", "is_active", "is_staff")
    list_editable = ["role"]
    list_filter = ("role", "is_active")