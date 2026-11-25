from typing import get_args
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
from activity.log import record
from billing.services import bill_out, fix_prices
from handoffs import services as handoff_services
from handoffs.schemas import TaskOut
from live import editing, events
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
    FinishIn,
    PastVisitOut,
    StartVisitIn,
    TaskIn,
    TestResultIn,
    VisitIn,
    VisitOut,
)

router = Router(tags=["visits"], auth=nurse_auth)

PAST_VISITS = 20


# A visit's orders, with any test results.
ORDERS = Prefetch("orders", queryset=Order.objects.select_related("result__recorded_by"))
# The current visit's orders also need who did each task and the list prices.
ORDER_DETAILS = ("result__recorded_by", "done_by", "drug", "procedure", "lab_test")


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
    orders = list(visit.orders.select_related(*ORDER_DETAILS))
    return VisitOut(
        id=visit.pk,
        status=visit.status,
        started_at=visit.started_at,
        completed_at=visit.completed_at,
        handoff=visit.handoff,
        patient_copy=visit.patient_copy,
        can_reopen=_can_reopen(visit, user),
        version=visit.version,
        allowed=allowed_out(user),
        token_number=visit.token.number if visit.token else None,
        patient=patient_record_out(visit.patient, clinic),
        content=services.content_out(visit, orders),
        test_results=services.results_out(orders),
        bill=bill_out(visit, user, orders),
        handoffs=handoff_services.visit_handoffs(visit, orders),
        past_visits=[_past_visit_out(v, history) for v in past],
    )


def _can_reopen(visit: Visit, user: User) -> bool:
    """A doctor reopens a visit finished on the day it started: one visit covers the
    patient's stay in the OPD that day (D-0014). A later day needs a new visit."""
    if visit.status != Visit.Status.COMPLETED or not user.has_role(Role.DOCTOR):
        return False
    clinic = visit.patient.clinic
    return clinic.local_date(visit.started_at) == clinic.local_now().date()


def _written(visit: Visit) -> dict[str, list[str]]:
    """Who wrote in which section since the visit was started or reopened, by name,
    in the order of the visit screen's sections."""
    ids = {pk for people in visit.written_by.values() for pk in people}
    names = {u.pk: u.display_name for u in User.objects.filter(pk__in=ids)}
    return {
        section: [names.get(pk, "someone") for pk in visit.written_by[section]]
        for section in get_args(editing.Section)
        if visit.written_by.get(section)
    }


def _status_changed(visit: Visit) -> None:
    """Finished or reopened: the queue, the Tasks screen and the visit all show it."""
    events.queue_changed(visit.clinic_id)
    events.handoffs_changed(visit.clinic_id)
    events.visit_changed(visit.clinic_id, visit.pk)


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
    record(request, "visit_started", visit=visit, token=token.number)
    events.queue_changed(user.clinic_id)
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
        services.save_content(visit, data, request.auth.clinic.get_settings(), user)
    except services.StaleVersion:
        raise HttpError(
            409, "This visit was changed on another device. Reload to see the latest."
        ) from None
    events.visit_changed(visit.clinic_id, visit.pk, visit.version)
    # The Tasks screen shows these rows. This runs as people type, so only then.
    if visit.handoffs.exists():
        events.handoffs_changed(visit.clinic_id)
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
    # A reopened visit was finished once, so it isn't discarded either.
    if visit.status != Visit.Status.IN_PROGRESS or visit.completed_at is not None:
        raise HttpError(409, "A finished visit can't be discarded.")
    token = visit.token
    clinic_id, gone = visit.clinic_id, visit.pk
    # Before the visit goes, so the entry can name it. Nothing written in it is kept.
    record(
        request,
        "visit_discarded",
        visit=visit,
        token=token.number if token else None,
        written=_written(visit),
    )
    visit.delete()
    if token:
        token.status = Token.Status.MISSED
        token.save(update_fields=["status", "updated_at"])
    events.queue_changed(clinic_id)
    events.visit_changed(clinic_id, gone)
    editing.clear_after_commit(gone)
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
    had = TestResult.objects.filter(order=order).values_list("text", flat=True).first()
    if text:
        TestResult.objects.update_or_create(
            order=order,
            defaults={"clinic_id": visit.clinic_id, "text": text, "recorded_by": user},
        )
    else:
        TestResult.objects.filter(order=order).delete()
    if (had or "") != text:
        outcome = "typed" if had is None else "changed" if text else "cleared"
        record(request, "result_set", visit=visit, uid=str(uid), outcome=outcome)
    events.visit_changed(visit.clinic_id, visit.pk)
    return visit_out(visit, user)


@router.post("/{visit_id}/finish", response=VisitOut, auth=doctor_auth)
def finish_visit(request: HttpRequest, visit_id: int, data: FinishIn):
    """Finish the visit and send the patient to the nurses or straight home (requirements §6).

    The doctor also says whether the patient gets a printed copy (§8). The web
    app prints it straight away when the patient goes home; the nurses see it on
    their Tasks screen otherwise.
    """
    user = request.auth
    settings = user.clinic.get_settings()
    visit = _visit(request, visit_id, for_update=True)
    if visit.status != Visit.Status.IN_PROGRESS:
        raise HttpError(409, "This visit is already finished.")
    missing = services.missing_before_finish(visit, settings)
    if missing:
        raise HttpError(409, f"Fill in before finishing: {', '.join(missing)}.")
    to_user = None
    if data.handoff == "nurses":
        try:
            to_user = handoff_services.recipient(user.clinic_id, data.to_user_id)
        except handoff_services.HandoffError as exc:
            raise HttpError(exc.status, exc.message) from exc
    again = visit.completed_at is not None
    written = _written(visit)
    visit.written_by = {}
    visit.status = Visit.Status.COMPLETED
    visit.completed_at = timezone.now()
    visit.handoff = data.handoff
    visit.patient_copy = data.patient_copy or Visit.Copy.NOT_CHOSEN
    visit.doctor = visit.doctor or user
    visit.save(
        update_fields=[
            "status",
            "completed_at",
            "handoff",
            "patient_copy",
            "doctor",
            "written_by",
            "updated_at",
        ]
    )
    if visit.token:
        visit.token.status = Token.Status.DONE
        visit.token.save(update_fields=["status", "updated_at"])
    fix_prices(visit, settings)
    if data.handoff == "nurses":
        handoff_services.hand_off_at_finish(visit, user, to_user, data.message)
    record(
        request,
        "visit_finished",
        visit=visit,
        handoff=data.handoff,
        to=to_user.display_name if to_user else None,
        copy=visit.patient_copy,
        again=again,
        written=written,
    )
    _status_changed(visit)
    editing.clear_after_commit(visit.pk)
    return visit_out(visit, user)


@router.post("/{visit_id}/reopen", response=VisitOut, auth=doctor_auth)
def reopen_visit(request: HttpRequest, visit_id: int):
    """Reopen a visit finished today, e.g. when the patient comes back with a report (D-0014).

    Everything in it can be changed again, and the token goes back to "with the
    doctor". An open hand-off to the nurses stays open, with its tasks as they are.
    """
    visit = _visit(request, visit_id, for_update=True)
    if visit.status != Visit.Status.COMPLETED:
        raise HttpError(409, "This visit isn't finished.")
    if not _can_reopen(visit, request.auth):
        raise HttpError(409, "Only a visit finished today can be reopened.")
    visit.status = Visit.Status.IN_PROGRESS
    visit.handoff = Visit.Handoff.NONE
    visit.patient_copy = Visit.Copy.NOT_CHOSEN
    visit.written_by = {}
    visit.save(update_fields=["status", "handoff", "patient_copy", "written_by", "updated_at"])
    record(request, "visit_reopened", visit=visit)
    if visit.token and visit.token.status == Token.Status.DONE:
        visit.token.status = Token.Status.IN_VISIT
        visit.token.save(update_fields=["status", "updated_at"])
    _status_changed(visit)
    return visit_out(visit, request.auth)


@router.put("/{visit_id}/tasks/{uid}", response=TaskOut)
def mark_task(request: HttpRequest, visit_id: int, uid: UUID, data: TaskIn):
    """Mark a medicine given, a procedure done or a precaution explained, or undo it.

    Anyone on staff can, in any visit: it is not writing in the visit (D-0014).
    """
    # Locking the visit keeps this from crossing a save of the same rows.
    visit = _visit(request, visit_id, for_update=True)
    order = (
        Order.objects.filter(visit=visit, uid=uid, kind__in=Order.TASK_KINDS)
        .select_related("done_by")
        .first()
    )
    if order is None:
        raise HttpError(404, "This row isn't saved in the visit yet.")
    if data.done and order.done_at is None:
        order.done_at, order.done_by = timezone.now(), request.auth
        order.changed_after_done = False
        record(request, "task_done", visit=visit, uid=str(uid))
    elif not data.done and order.done_at is not None:
        order.done_at, order.done_by = None, None
        record(request, "task_undone", visit=visit, uid=str(uid))
    order.save(update_fields=["done_at", "done_by", "changed_after_done", "updated_at"])
    events.visit_changed(visit.clinic_id, visit.pk)
    events.handoffs_changed(visit.clinic_id)
    return handoff_services.task_out(order)
