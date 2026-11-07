from django.contrib import admin

from .models import LabTest, Procedure


@admin.register(LabTest)
class LabTestAdmin(admin.ModelAdmin):
    list_display = ("name", "instructions", "price", "is_active")
    list_filter = ("clinic", "is_active")
    search_fields = ("name",)


@admin.register(Procedure)
class ProcedureAdmin(admin.ModelAdmin):
    list_display = ("name", "instructions", "price", "is_active")
    list_filter = ("clinic", "is_active")
    search_fields = ("name",)
