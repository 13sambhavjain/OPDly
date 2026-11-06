"""Store numbers with their unit, and give fields a list of units (D-0009).

Numbers saved before this were in their field's only unit. Each one is stored
with that unit, so changing a field's default unit later (temperature is now
°C) doesn't change what old values mean.
"""

from django.db import migrations

# The units of the number fields that came with OPDly before this change.
OLD_DEFAULT_UNITS = {"weight": "kg", "temperature": "°F", "pulse": "/min", "spo2": "%"}


def _new_shape(field: dict) -> dict:
    """{"unit": "kg", "min_value": 1} becomes {"units": [{"unit": "kg", "min_value": 1}]}."""
    field = dict(field)
    unit = field.pop("unit", "")
    if field.get("type") == "number" and unit:
        field["units"] = [
            {"unit": unit, "min_value": field.pop("min_value", None), "max_value": field.pop("max_value", None)}
        ]
    elif unit:
        field["units"] = [{"unit": unit}]
    return field


def _number_units(fields: list[dict]) -> dict[str, str]:
    return {f["key"]: f["unit"] for f in fields if f.get("type") == "number" and f.get("unit")}


def _with_units(values: dict, units: dict[str, str]) -> dict:
    changed = dict(values)
    for key, unit in units.items():
        value = changed.get(key)
        if isinstance(value, int | float) and not isinstance(value, bool):
            changed[key] = {"value": value, "unit": unit}
    return changed


def forward(apps, schema_editor):
    Clinic = apps.get_model("clinics", "Clinic")
    Patient = apps.get_model("patients", "Patient")
    PatientCondition = apps.get_model("patients", "PatientCondition")
    Visit = apps.get_model("visits", "Visit")
    for clinic in Clinic.objects.all():
        settings = clinic.settings or {}
        extra_fields = settings.get("extra_fields", {})
        conditions = settings.get("lists", {}).get("conditions")

        visit_units = (
            _number_units(extra_fields["visit"]) if "visit" in extra_fields else OLD_DEFAULT_UNITS
        )
        patient_units = _number_units(extra_fields.get("patient", []))
        condition_units = {c["key"]: _number_units(c.get("fields", [])) for c in conditions or []}

        for visit in Visit.objects.filter(clinic=clinic):
            visit.extra = _with_units(visit.extra, visit_units)
            visit.save(update_fields=["extra"])
        if patient_units:
            for patient in Patient.objects.filter(clinic=clinic):
                patient.extra = _with_units(patient.extra, patient_units)
                patient.save(update_fields=["extra"])
        for condition in PatientCondition.objects.filter(clinic=clinic, key__in=condition_units):
            condition.values = _with_units(condition.values, condition_units[condition.key])
            condition.save(update_fields=["values"])

        for where in ("visit", "patient"):
            if where in extra_fields:
                extra_fields[where] = [_new_shape(f) for f in extra_fields[where]]
        for condition in conditions or []:
            condition["fields"] = [_new_shape(f) for f in condition.get("fields", [])]
        clinic.save(update_fields=["settings"])


class Migration(migrations.Migration):
    dependencies = [
        ("clinics", "0001_initial"),
        ("patients", "0003_real_deletes"),
        ("visits", "0003_visit_screen"),
    ]

    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
