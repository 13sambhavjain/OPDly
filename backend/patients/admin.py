from django.contrib import admin

from .models import FamilyHistory, Patient, PatientCondition


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ("clinic_patient_id", "name", "date_of_birth", "gender", "place", "phone")
    list_filter = ("clinic", "gender")
    search_fields = ("name", "clinic_patient_id", "phone")
    readonly_fields = ("clinic_patient_id", "created_at", "updated_at")


@admin.register(PatientCondition)
class PatientConditionAdmin(admin.ModelAdmin):
    list_display = ("patient", "label", "ended_on", "recorded_at", "removed_at")
    list_filter = ("clinic", "key")
    search_fields = ("patient__name", "patient__clinic_patient_id", "label")
    readonly_fields = ("recorded_by", "recorded_at", "removed_by", "removed_at")


@admin.register(FamilyHistory)
class FamilyHistoryAdmin(admin.ModelAdmin):
    list_display = ("patient", "condition", "relation", "recorded_at", "removed_at")
    list_filter = ("clinic", "relation")
    search_fields = ("patient__name", "patient__clinic_patient_id", "condition")
    readonly_fields = ("recorded_by", "recorded_at", "removed_by", "removed_at")
