from django.contrib import admin

from .models import PrescriptionSet


@admin.register(PrescriptionSet)
class PrescriptionSetAdmin(admin.ModelAdmin):
    list_display = ("name", "tags", "updated_at")
    list_filter = ("clinic",)
    search_fields = ("name",)
