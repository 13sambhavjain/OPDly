from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Router, Status
from ninja.errors import HttpError

from accounts.models import Role, User
from accounts.permissions import allowed_out, can
from accounts.security import doctor_auth, nurse_auth
from patients.schemas import PatientHistory, patient_record_out
from queues import services as queue_services
from queues.models import Token

from . import services
from .models import Visit
from .schemas import PastVisitOut, StartVisitIn, VisitIn, VisitOut

router = Router(tags=["visits"], auth=nurse_auth)

PAST_VISITS = 20


def _past_visit_out(past: Visit, history: PatientHistory) -> PastVisitOut:
    conditions, family_history = history.on(history.clinic.local_date(past.started_at))
    return PastVisitOut(
        id=past.pk,
        started_at=past.started_at,
        status=past.status,
        doctor_name=past.doctor.display_name if past.doctor else "",
        content=services.content_out(past, list(past.orders.all())),
        conditions=conditions,
        family_history=family_history,
    )


def visit_out(visit: Visit, user: User) -> VisitOut:
    clinic = visit.patient.clinic
    past = (
        Visit.objects.filter(clinic_id=visit.clinic_id, patient=visit.patient)
        .exclude(pk=visit.pk)
        .select_related("doctor")
        .prefetch_related("orders")
        .order_by("-started_at")[:PAST_VISITS]
    )
    history = PatientHistory(visit.patient, clinic)
    return VisitOut(
        id=visit.pk,
        status=visit.status,
        started_at=visit.started_at,
        completed_at=visit.completed_at,
        version=visit.version,
        allowed=allowed_out(user),
        token_number=visit.token.number if visit.token else None,
        patient=patient_record_out(visit.patient, clinic),
        content=services.content_out(visit),
        past_visits=[_past_visit_out(v, history) for v in past],
    )


def _visit(request: HttpRequest, visit_id: int, for_update: bool = False) -> Visit:
    visits = Visit.objects.select_related("patient__clinic", "token")
    if for_update:
        visits = visits.select_for_update(of=("self",))
    return get_object_or_404(visits, pk=visit_id, clinic=request.auth.clinic)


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
    return Status(201, visit_out(visit, user))


@router.get("/{visit_id}", response=VisitOut)
def get_visit(request: HttpRequest, visit_id: int):
    return visit_out(_visit(request, visit_id), request.auth)


@router.put("/{visit_id}", response=VisitOut)
def save_visit(request: HttpRequest, visit_id: int, data: VisitIn):
    """Save everything written in the visit. The web app saves as the doctor types."""
    user = request.auth
    if not can(user, "write_visit"):
        raise HttpError(403, "You don't have permission to write in a visit.")
    visit = _visit(request, visit_id, for_update=True)
    if visit.status != Visit.Status.IN_PROGRESS:
        raise HttpError(409, "This visit is finished.")
    # The doctor who writes in a visit a nurse started becomes its doctor (D-0008).
    if visit.doctor is None and user.has_role(Role.DOCTOR):
        visit.doctor = user
    try:
        services.save_content(visit, data, request.auth.clinic.get_settings())
    except services.StaleVersion:
        raise HttpError(
            409, "This visit was changed on another device. Reload to see the latest."
        ) from None
    return visit_out(visit, request.auth)


@router.delete("/{visit_id}", response={204: None})
def discard_visit(request: HttpRequest, visit_id: int):
    """Discard a visit that isn't finished, when the patient left before the checkup (D-0011).

    The visit and its rows are deleted, and the token goes back to "missed" so
    the patient can rejoin the queue. The patient's history is not touched.
    """
    if not can(request.auth, "start_visit"):
        raise HttpError(403, "You don't have permission to discard a visit.")
    visit = _visit(request, visit_id, for_update=True)
    if visit.status != Visit.Status.IN_PROGRESS:
        raise HttpError(409, "A finished visit can't be discarded.")
    token = visit.token
    visit.delete()
    if token:
        token.status = Token.Status.MISSED
        token.save(update_fields=["status", "updated_at"])
    return Status(204, None)


@router.post("/{visit_id}/finish", response=VisitOut, auth=doctor_auth)
def finish_visit(request: HttpRequest, visit_id: int):
    visit = _visit(request, visit_id, for_update=True)
    if visit.status != Visit.Status.IN_PROGRESS:
        raise HttpError(409, "This visit is already finished.")
    missing = services.missing_before_finish(visit, request.auth.clinic.get_settings())
    if missing:
        raise HttpError(409, f"Fill in before finishing: {', '.join(missing)}.")
    visit.status = Visit.Status.COMPLETED
    visit.completed_at = timezone.now()
    visit.doctor = visit.doctor or request.auth
    visit.save(update_fields=["status", "completed_at", "doctor", "updated_at"])
    if visit.token:
        visit.token.status = Token.Status.DONE
        visit.token.save(update_fields=["status", "updated_at"])
    return visit_out(visit, request.auth)
