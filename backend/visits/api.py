from datetime import datetime

from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Router, Schema, Status
from ninja.errors import HttpError

from accounts.models import Role
from accounts.permissions import can
from accounts.security import doctor_auth, nurse_auth
from patients.schemas import PatientOut, patient_out
from queues import services as queue_services
from queues.models import Token

from .models import Visit

router = Router(tags=["visits"], auth=nurse_auth)


class StartVisitIn(Schema):
    token_id: int


class PastVisitOut(Schema):
    id: int
    started_at: datetime
    status: str
    notes: str


class VisitOut(Schema):
    id: int
    status: str
    started_at: datetime
    completed_at: datetime | None
    notes: str
    token_number: int | None
    patient: PatientOut
    past_visits: list[PastVisitOut]


class VisitNotesIn(Schema):
    notes: str


def visit_out(visit: Visit) -> VisitOut:
    clinic = visit.patient.clinic
    past = (
        Visit.objects.filter(clinic_id=visit.clinic_id, patient=visit.patient)
        .exclude(pk=visit.pk)
        .order_by("-started_at")[:20]
    )
    return VisitOut(
        id=visit.pk,
        status=visit.status,
        started_at=visit.started_at,
        completed_at=visit.completed_at,
        notes=visit.notes,
        token_number=visit.token.number if visit.token else None,
        patient=patient_out(visit.patient, clinic.local_now().date()),
        past_visits=[
            PastVisitOut(id=v.pk, started_at=v.started_at, status=v.status, notes=v.notes)
            for v in past
        ],
    )


def _visit(request: HttpRequest, visit_id: int) -> Visit:
    return get_object_or_404(
        Visit.objects.select_related("patient__clinic", "token"),
        pk=visit_id,
        clinic=request.auth.clinic,
    )


@router.post("", response={201: VisitOut})
def start_visit(request: HttpRequest, data: StartVisitIn):
    """Take a patient from the queue: the doctor, or a nurse if the clinic allows it."""
    user = request.auth
    if not can(user, "start_visit"):
        raise HttpError(403, "You don't have permission to start a visit.")
    try:
        token = queue_services.locked_token(user.clinic, data.token_id)
    except queue_services.QueueError as exc:
        raise HttpError(exc.status, exc.message) from exc
    S = Token.Status
    if token.status not in (S.WAITING, S.CALLED, S.SKIPPED, S.MISSED):
        raise HttpError(409, f"Token #{token.number} is {token.get_status_display().lower()}.")
    if token.patient is None:
        raise HttpError(409, "Match this patient to a record (or mark them new) first.")
    token.status = S.IN_VISIT
    token.called_at = token.called_at or timezone.now()
    token.save()
    visit = Visit.objects.create(
        clinic=user.clinic,
        patient=token.patient,
        token=token,
        doctor=user if user.has_role(Role.DOCTOR) else None,
        started_by=user,
    )
    return Status(201, visit_out(visit))


@router.get("/{visit_id}", response=VisitOut)
def get_visit(request: HttpRequest, visit_id: int):
    return visit_out(_visit(request, visit_id))


@router.put("/{visit_id}/notes", response=VisitOut, auth=doctor_auth)
def update_notes(request: HttpRequest, visit_id: int, data: VisitNotesIn):
    visit = _visit(request, visit_id)
    if visit.status != Visit.Status.IN_PROGRESS:
        raise HttpError(409, "This visit is finished.")
    visit.notes = data.notes
    visit.doctor = visit.doctor or request.auth
    visit.save(update_fields=["notes", "doctor"])
    return visit_out(visit)


@router.post("/{visit_id}/finish", response=VisitOut, auth=doctor_auth)
def finish_visit(request: HttpRequest, visit_id: int):
    visit = _visit(request, visit_id)
    if visit.status != Visit.Status.IN_PROGRESS:
        raise HttpError(409, "This visit is already finished.")
    visit.status = Visit.Status.COMPLETED
    visit.completed_at = timezone.now()
    visit.doctor = visit.doctor or request.auth
    visit.save(update_fields=["status", "completed_at", "doctor"])
    if visit.token:
        visit.token.status = Token.Status.DONE
        visit.token.save(update_fields=["status", "updated_at"])
    return visit_out(visit)
