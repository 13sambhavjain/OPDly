from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Router, Status
from ninja.errors import HttpError

from accounts.permissions import Action, can
from accounts.security import nurse_auth
from activity.log import record
from clinics.fields import FieldError, merge_values, missing_required
from live import events

from .models import FamilyHistory, Patient, PatientCondition
from .schemas import (
    ConditionIn,
    ConditionOut,
    ConditionUpdateIn,
    FamilyHistoryIn,
    FamilyHistoryOut,
    PatientDetailsIn,
    PatientExtraIn,
    PatientOut,
    PatientRecordOut,
    condition_out,
    family_history_out,
    patient_out,
    patient_record_out,
)
from .services import search_patients

router = Router(tags=["patients"], auth=nurse_auth)


def _patient(request: HttpRequest, patient_id: int) -> Patient:
    return get_object_or_404(Patient, pk=patient_id, clinic=request.auth.clinic)


def _require(request: HttpRequest, action: Action):
    """Refuse unless the clinic lets this user's role do the action (D-0010)."""
    if not can(request.auth, action):
        raise HttpError(403, "You don't have permission to do this.")


@router.get("", response=list[PatientOut])
def list_patients(request: HttpRequest, q: str = ""):
    """Search by name, phone or patient ID."""
    clinic = request.auth.clinic
    today = clinic.local_now().date()
    return [patient_out(p, today) for p in search_patients(clinic, q)]


@router.get("/{patient_id}", response=PatientOut)
def get_patient(request: HttpRequest, patient_id: int):
    clinic = request.auth.clinic
    patient = get_object_or_404(Patient, pk=patient_id, clinic=clinic)
    return patient_out(patient, clinic.local_now().date())


@router.put("/{patient_id}", response=PatientOut)
def update_details(request: HttpRequest, patient_id: int, data: PatientDetailsIn):
    """Correct a patient's own details, such as a name typed wrongly on the QR form."""
    _require(request, "edit_patient")
    clinic = request.auth.clinic
    patient = _patient(request, patient_id)
    changed = []
    for field, value in data.model_dump().items():
        if getattr(patient, field) != value:
            changed.append(field)
        setattr(patient, field, value)
    patient.save()
    if changed:
        # Which details, not what they were or became (D-0018).
        record(request, "details_corrected", patient=patient, fields=changed)
    events.patient_changed(clinic.pk)
    return patient_out(patient, clinic.local_now().date())


@router.put("/{patient_id}/extra", response=PatientRecordOut)
def update_extra(request: HttpRequest, patient_id: int, data: PatientExtraIn):
    """Values of the clinic's patient fields, such as blood group."""
    _require(request, "edit_patient")
    clinic = request.auth.clinic
    patient = _patient(request, patient_id)
    fields = clinic.get_settings().extra_fields.patient
    before = patient.extra
    patient.extra = merge_values(fields, patient.extra, data.extra)
    patient.save(update_fields=["extra", "updated_at"])
    keys = before.keys() | patient.extra.keys()
    changed = sorted(k for k in keys if before.get(k) != patient.extra.get(k))
    if changed:
        record(request, "patient_fields", patient=patient, fields=changed)
    events.patient_changed(clinic.pk)
    return patient_record_out(patient, clinic)


# Special conditions ---------------------------------------------------------


def _condition(request: HttpRequest, patient_id: int, condition_id: int) -> PatientCondition:
    return get_object_or_404(
        PatientCondition.objects.select_related("recorded_by"),
        pk=condition_id,
        patient_id=patient_id,
        clinic=request.auth.clinic,
    )


@router.post("/{patient_id}/conditions", response={201: ConditionOut})
def add_condition(request: HttpRequest, patient_id: int, data: ConditionIn):
    """Record a condition from the clinic's list, or one typed by hand."""
    _require(request, "write_history")
    clinic = request.auth.clinic
    patient = _patient(request, patient_id)
    ongoing = PatientCondition.objects.filter(clinic=clinic, patient=patient, ended_on=None)
    if data.key:
        definition = clinic.get_settings().lists.condition(data.key)
        if definition is None:
            raise HttpError(422, "This condition isn't on the clinic's list.")
        label = definition.label
        values = merge_values(definition.fields, {}, data.values)
        missing = missing_required(definition.fields, values)
        if missing:
            raise FieldError(f"Fill in: {', '.join(missing)}.")
        duplicate = ongoing.filter(key=data.key)
    else:
        label = " ".join(data.label.split())
        if not label:
            raise HttpError(422, "Pick a condition or type one.")
        if data.values:
            raise FieldError("A condition typed by hand has no fields. Use the note.")
        values = {}
        duplicate = ongoing.filter(key="", label__iexact=label)
    if duplicate.exists():
        raise HttpError(409, f"{label} is already recorded.")
    entry = PatientCondition.objects.create(
        clinic=clinic,
        patient=patient,
        key=data.key,
        label=label,
        values=values,
        note=data.note.strip(),
        recorded_by=request.auth,
    )
    record(request, "condition_added", patient=patient, condition=entry.pk)
    events.patient_changed(clinic.pk)
    return Status(201, condition_out(entry, clinic, clinic.local_now().date()))


@router.put("/{patient_id}/conditions/{condition_id}", response=ConditionOut)
def update_condition(
    request: HttpRequest, patient_id: int, condition_id: int, data: ConditionUpdateIn
):
    """Change a condition's values or note, or mark it ended (or ongoing again)."""
    _require(request, "write_history")
    clinic = request.auth.clinic
    entry = _condition(request, patient_id, condition_id)
    today = clinic.local_now().date()
    if data.ended_on and data.ended_on > today:
        raise HttpError(422, "The end date can't be in the future.")
    definition = clinic.get_settings().lists.condition(entry.key)
    fields = definition.fields if definition else []
    entry.values = merge_values(fields, entry.values, data.values)
    missing = missing_required(fields, entry.values)
    if missing:
        raise FieldError(f"Fill in: {', '.join(missing)}.")
    if definition:
        # Keep the stored name in step with the list, for when the item is removed from it.
        entry.label = definition.label
    ended = None
    if bool(entry.ended_on) != bool(data.ended_on):
        ended = "ended" if data.ended_on else "ongoing"
    entry.note = data.note.strip()
    entry.ended_on = data.ended_on
    entry.save(update_fields=["label", "values", "note", "ended_on"])
    record(request, "condition_changed", patient=entry.patient_id, condition=entry.pk, ended=ended)
    events.patient_changed(clinic.pk)
    return condition_out(entry, clinic, today)


@router.delete("/{patient_id}/conditions/{condition_id}", response={204: None})
def delete_condition(request: HttpRequest, patient_id: int, condition_id: int):
    """Delete an entry made by mistake, for good, from every visit too (D-0011).

    A condition that is over is marked ended instead.
    """
    _require(request, "write_history")
    entry = _condition(request, patient_id, condition_id)
    # That an entry was deleted, never what it said: it is gone for good (D-0011).
    record(request, "condition_deleted", patient=entry.patient_id, condition=entry.pk)
    entry.delete()
    events.patient_changed(request.auth.clinic_id)
    return Status(204, None)


# Family history -------------------------------------------------------------


@router.post("/{patient_id}/family-history", response={201: FamilyHistoryOut})
def add_family_history(request: HttpRequest, patient_id: int, data: FamilyHistoryIn):
    _require(request, "write_history")
    clinic = request.auth.clinic
    patient = _patient(request, patient_id)
    condition = " ".join(data.condition.split())
    if not condition:
        raise HttpError(422, "Type or pick a condition.")
    duplicate = FamilyHistory.objects.filter(
        clinic=clinic,
        patient=patient,
        condition__iexact=condition,
        relation=data.relation,
    )
    if duplicate.exists():
        raise HttpError(409, "This is already recorded.")
    entry = FamilyHistory.objects.create(
        clinic=clinic,
        patient=patient,
        condition=condition,
        relation=data.relation,
        note=data.note.strip(),
        recorded_by=request.auth,
    )
    record(request, "family_added", patient=patient, entry=entry.pk)
    events.patient_changed(clinic.pk)
    return Status(201, family_history_out(entry))


@router.delete("/{patient_id}/family-history/{entry_id}", response={204: None})
def delete_family_history(request: HttpRequest, patient_id: int, entry_id: int):
    """Delete an entry made by mistake, for good, from every visit too (D-0011)."""
    _require(request, "write_history")
    entry = get_object_or_404(
        FamilyHistory, pk=entry_id, patient_id=patient_id, clinic=request.auth.clinic
    )
    record(request, "family_deleted", patient=entry.patient_id, entry=entry.pk)
    entry.delete()
    events.patient_changed(request.auth.clinic_id)
    return Status(204, None)
