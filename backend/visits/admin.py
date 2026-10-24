from django.contrib import admin

from .models import Visit


@admin.register(Visit)
class VisitAdmin(admin.ModelAdmin):
    list_display = ("patient", "status", "doctor", "started_at", "completed_at")
    list_filter = ("status",)
