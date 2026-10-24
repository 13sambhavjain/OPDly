from django.contrib import admin

from .models import Patient


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ("clinic_patient_id", "name", "date_of_birth", "gender", "place", "phone")
    list_filter = ("clinic", "gender")
    search_fields = ("name", "clinic_patient_id", "phone")
    readonly_fields = ("clinic_patient_id", "created_at", "updated_at")
