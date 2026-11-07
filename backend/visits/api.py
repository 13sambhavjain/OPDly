from uuid import UUID

from django.db.models import Prefetch
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Router, Status
from ninja.errors import HttpError

from accounts.models import Role, User
from accounts.permissions import allowed_out, can
from accounts.security import doctor_auth, nurse_auth
from medicines.models import Drug
from medicines.rules import Facts, clean_visit_values, suggest
from medicines.schemas import SuggestionOut, suggestion_out
from medicines.services import banned_matches, banned_warning, rules_by_drug
from patients.models import PatientCondition
from patients.schemas import PatientHistory, patient_record_out
from queues import services as queue_services
from queues.models import Token

from . import services
from .models import Order, TestResult, Visit
from .schemas import (
    DoseSuggestionsIn,
    PastVisitOut,
    StartVisitIn,
    TestResultIn,
    VisitIn,
    VisitOut,
)

router = Router(tags=["visits"], auth=nurse_auth)

PAST_VISITS = 20


# A visit's orders, with any test results.
ORDERS = Prefetch("orders", queryset=Order.objects.select_related("result__recorded_by"))


def _past_visit_out(past: Visit, history: PatientHistory) -> PastVisitOut:
    conditions, family_history = history.on(history.clinic.local_date(past.started_at))
    orders = list(past.orders.all())
    return PastVisitOut(
        id=past.pk,
        started_at=past.started_at,
        status=past.status,
        doctor_name=past.doctor.display_name if past.doctor else "",
        content=services.content_out(past, orders),
        test_results=services.results_out(orders),
        conditions=conditions,
        family_history=family_history,
    )


def visit_out(visit: Visit, user: User) -> VisitOut:
    clinic = visit.patient.clinic
    past = (
        Visit.objects.filter(clinic_id=visit.clinic_id, patient=visit.patient)
        .exclude(pk=visit.pk)
        .select_related("doctor")
        .prefetch_related(ORDERS)
        .order_by("-started_at")[:PAST_VISITS]
    )
    history = PatientHistory(visit.patient, clinic)
    orders = list(visit.orders.select_related("result__recorded_by"))
    return VisitOut(
        id=visit.pk,
        status=visit.status,
        started_at=visit.started_at,
        completed_at=visit.completed_at,
        version=visit.version,
        allowed=allowed_out(user),
        token_number=visit.token.number if visit.token else None,
        patient=patient_record_out(visit.patient, clinic),
        content=services.content_out(visit, orders),
        test_results=services.results_out(orders),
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


class DoseSuggestionOut(SuggestionOut):
    drug_id: int
    # Empty, or why the medicine may be a banned fixed-dose combination.
    banned_warning: str


@router.post("/{visit_id}/dose-suggestions", response=list[DoseSuggestionOut])
def dose_suggestions(request: HttpRequest, visit_id: int, data: DoseSuggestionsIn):
    """What each medicine's live rules (or its defaults) fill in for this patient (D-0012).

    The web app sends the visit fields as they are on screen, so a weight just
    typed counts before it is saved. Nothing is saved here.
    """
    clinic = request.auth.clinic
    settings = clinic.get_settings()
    visit = _visit(request, visit_id)
    drugs = list(Drug.objects.filter(clinic=clinic, pk__in=data.drug_ids))
    rules = rules_by_drug(drugs, live_only=True)
    banned = banned_matches(drugs, settings)
    conditions = PatientCondition.objects.filter(
        clinic=clinic, patient=visit.patient, ended_on=None
    ).values_list("key", flat=True)
    facts = Facts.for_patient(
        visit.patient,
        clinic.local_date(visit.started_at),
        clean_visit_values(settings.extra_fields.visit, data.extra),
        conditions,
    )
    return [
        DoseSuggestionOut(
            **suggestion_out(suggest(d, rules[d.pk], facts, settings)).model_dump(),
            drug_id=d.pk,
            banned_warning=banned_warning(banned.get(d.pk)),
        )
        for d in drugs
    ]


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


@router.put("/{visit_id}/tests/{uid}/result", response=VisitOut)
def set_test_result(request: HttpRequest, visit_id: int, uid: UUID, data: TestResultIn):
    """Type in a test's result, or clear it. Also after the visit is finished (D-0013)."""
    user = request.auth
    if not can(user, "write_visit"):
        raise HttpError(403, "You don't have permission to write in a visit.")
    visit = _visit(request, visit_id)
    order = Order.objects.filter(visit=visit, uid=uid, kind=Order.Kind.TEST).first()
    if order is None:
        raise HttpError(404, "This test isn't saved in the visit yet.")
    text = data.text.strip()
    if text:
        TestResult.objects.update_or_create(
            order=order,
            defaults={"clinic_id": visit.clinic_id, "text": text, "recorded_by": user},
        )
    else:
        TestResult.objects.filter(order=order).delete()
    return visit_out(visit, user)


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
