from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "first_name", "last_name", "role", "clinic", "is_active")
    list_filter = ("role", "clinic", "is_active")
    fieldsets = BaseUserAdmin.fieldsets + (
        ("Clinic", {"fields": ("clinic", "role")}),
        (
            "On prescriptions",
            {
                "fields": (
                    "print_name",
                    "qualifications",
                    "registration_number",
                    "print_registration",
                )
            },
        ),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (("Clinic", {"fields": ("clinic", "role")}),)
