from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class FamilyUserAdmin(UserAdmin):
    search_fields = ("username", "display_name", "email")
    list_display = ("username", "display_name", "email", "is_superuser", "can_create_families", "is_active")
    fieldsets = UserAdmin.fieldsets + (
        ("Family Tree", {"fields": ("display_name", "theme", "can_create_families", "two_factor_method")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Family Tree", {"fields": ("display_name", "can_create_families")}),
    )
