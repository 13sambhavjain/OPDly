from django.contrib import admin

from .models import Order, Visit


class OrderInline(admin.TabularInline):
    model = Order
    extra = 0
    fields = ("kind", "position", "name", "dose", "frequency", "timing", "duration", "note")


@admin.register(Visit)
class VisitAdmin(admin.ModelAdmin):
    list_display = ("patient", "status", "doctor", "started_at", "completed_at")
    list_filter = ("status",)
    readonly_fields = ("version",)
    inlines = [OrderInline]
