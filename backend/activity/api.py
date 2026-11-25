from datetime import date, datetime

from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Router, Schema

from accounts.security import doctor_auth, nurse_auth
from patients.models import Patient
from visits.models import Visit

from . import log
from .words import Lookups, describe

router = Router(tags=["activity"], auth=nurse_auth)


class ActivityPatientOut(Schema):
    id: int
    name: str
    clinic_patient_id: str


class ActivityEntryOut(Schema):
    id: str
    at: datetime
    action: str
    # Who did it, as they were named at the time, and their role then.
    by_name: str
    by_role: str
    # A short code for the login session (in effect the device) it came from.
    device: str
    # What was done, as a phrase that follows the person's name.
    text: str
    # Details under it, such as who wrote in which section before a visit was finished.
    lines: list[str]
    # The visit it is about, while that visit is still there.
    visit_id: int | None
    # The patient it is about, as the record names them now. None once the record is gone.
    patient: ActivityPatientOut | None
    # Not in the log yet: it waits for the log to be reachable (D-0018).
    pending: bool


class ActivityOut(Schema):
    # Newest first.
    entries: list[ActivityEntryOut]
    # False when the log couldn't be read: only entries still waiting to reach it are here.
    complete: bool


def _out(request: HttpRequest, found: log.Found) -> ActivityOut:
    clinic = request.auth.clinic
    lookups = Lookups.load(clinic, found.entries)
    entries = []
    for entry in found.entries:
        text, lines = describe(entry, lookups)
        patient = lookups.patients.get(entry.get("patient"))
        entries.append(
            ActivityEntryOut(
                id=entry["id"],
                at=datetime.fromisoformat(entry["at"]),
                action=entry["action"],
                by_name=entry["by_name"],
                by_role=entry["by_role"],
                device=entry["device"],
                text=text,
                lines=lines,
                visit_id=entry["visit"] if entry.get("visit") in lookups.visits else None,
                patient=ActivityPatientOut(
                    id=patient.pk, name=patient.name, clinic_patient_id=patient.clinic_patient_id
                )
                if patient
                else None,
                pending=entry["pending"],
            )
        )
    return ActivityOut(entries=entries, complete=found.complete)


@router.get("/visits/{visit_id}", response=ActivityOut)
def visit_history(request: HttpRequest, visit_id: int):
    """What was done in a visit, and by whom: anyone on staff, like the visit itself."""
    clinic = request.auth.clinic
    visit = get_object_or_404(Visit, pk=visit_id, clinic=clinic)
    return _out(request, log.for_visit(clinic.pk, visit.pk))


@router.get("/patients/{patient_id}", response=ActivityOut)
def patient_history(request: HttpRequest, patient_id: int):
    """Everything done to one patient's record, in every visit, newest first."""
    clinic = request.auth.clinic
    patient = get_object_or_404(Patient, pk=patient_id, clinic=clinic)
    return _out(request, log.for_patient(clinic.pk, patient.pk))


@router.get("", response=ActivityOut, auth=doctor_auth)
def clinic_log(request: HttpRequest, day: date | None = None, user_id: int | None = None):
    """The clinic's log for one day (today by default), maybe one person's only. Doctors only."""
    clinic = request.auth.clinic
    day = day or clinic.local_now().date()
    return _out(request, log.for_day(clinic.pk, day, user_id))
