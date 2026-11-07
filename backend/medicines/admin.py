from django.contrib import admin

from .models import BannedCombination, DoseRule, Drug


class DoseRuleInline(admin.StackedInline):
    model = DoseRule
    extra = 0
    fields = (
        "position",
        "status",
        "conditions",
        ("dose_text", "mg_per_kg", "max_mg"),
        ("frequency", "duration"),
        "warning",
        "note",
    )
    readonly_fields = ("status",)

    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)
        formset.form.base_fields["conditions"].help_text = (
            'All must hold. For example [{"field": "age_years", "op": "<", "value": 12}, '
            '{"field": "visit.weight", "op": ">=", "value": 10, "unit": "kg"}]. '
            "Fields: age_years, age_months, gender (is/is_not), condition (has/has_not a key), "
            "visit.<key>, patient.<key>. A changed rule goes back to draft; "
            "make it live on the Medicines screen after trying it."
        )
        return formset


@admin.register(Drug)
class DrugAdmin(admin.ModelAdmin):
    list_display = ("name", "form", "dose", "frequency", "price", "is_active")
    list_filter = ("clinic", "form", "is_active")
    search_fields = ("name",)
    inlines = [DoseRuleInline]

    def save_formset(self, request, form, formset, change):
        rules = formset.save(commit=False)
        for rule in rules:
            rule.clinic_id = form.instance.clinic_id
            rule.updated_by = request.user
            rule.save()
        for rule in formset.deleted_objects:
            rule.delete()


@admin.register(BannedCombination)
class BannedCombinationAdmin(admin.ModelAdmin):
    list_display = ("__str__", "notification", "notified_on")
    search_fields = ("description",)
