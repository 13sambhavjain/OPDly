from datetime import datetime, time
from zoneinfo import ZoneInfo

from django.db.models import Prefetch, Q
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Router, Status
from ninja.errors import HttpError

from accounts.security import nurse_auth
from activity.log import record
from billing.services import bill_out
from live import events
from patients.services import age_display
from visits.models import Order, Visit

from . import services
from .models import Handoff
from .schemas import DoneIn, HandoffIn, HandoffListItem, HandoffOut

router = Router(tags=["hand-offs"], auth=nurse_auth)

ORDERS = Prefetch(
    "visit__orders",
    queryset=Order.objects.select_related("done_by", "drug", "procedure", "lab_test"),
)


def _list_item(handoff: Handoff, request: HttpRequest, today) -> HandoffListItem:
    visit = handoff.visit
    patient = visit.patient
    orders = list(visit.orders.all())
    return HandoffListItem(
        **services.handoff_out(handoff, orders).model_dump(),
        visit_status=visit.status,
        token_number=visit.token.number if visit.token else None,
        patient_name=patient.name,
        patient_age=age_display(patient.date_of_birth, today, patient.dob_approximate),
        patient_gender=patient.gender,
        clinic_patient_id=patient.clinic_patient_id,
        for_me=handoff.to_user_id == request.auth.pk,
        bill=bill_out(visit, request.auth, orders) if handoff.at_finish else None,
        patient_copy=visit.patient_copy,
    )


@router.get("", response=list[HandoffListItem])
def list_handoffs(request: HttpRequest):
    """What is passed to the logged-in user or to the nurses: open ones, and those done
    today, which stay on the Tasks screen for the rest of the day.

    Doctors see the nurses' hand-offs too, because they can do anything a nurse can.
    """
    user = request.auth
    clinic = user.clinic
    now = clinic.local_now()
    today_start = datetime.combine(now.date(), time.min, tzinfo=ZoneInfo(clinic.timezone))
    found = (
        services.with_people(Handoff.objects.filter(clinic=clinic))
        .filter(Q(to_user=user) | Q(to_user=None))
        .filter(Q(done_at=None) | Q(done_at__gte=today_start))
        .select_related("visit__patient", "visit__token", "visit__clinic", "visit__bill")
        .prefetch_related(ORDERS)
    )
    return [_list_item(h, request, now.date()) for h in found]


def _visit(request: HttpRequest, visit_id: int) -> Visit:
    return get_object_or_404(Visit, pk=visit_id, clinic=request.auth.clinic)


def _out(handoff: Handoff) -> HandoffOut:
    orders = list(handoff.visit.orders.select_related("done_by"))
    found = services.with_people(Handoff.objects.filter(pk=handoff.pk)).get()
    return services.handoff_out(found, orders)


def _changed(handoff: Handoff) -> None:
    events.handoffs_changed(handoff.clinic_id)
    events.visit_changed(handoff.clinic_id, handoff.visit_id)


@router.post("", response={201: HandoffOut})
def pass_on(request: HttpRequest, data: HandoffIn):
    """Pass the patient, or one section of the visit, to someone on staff or to the nurses."""
    user = request.auth
    visit = _visit(request, data.visit_id)
    try:
        to_user = services.recipient(user.clinic_id, data.to_user_id)
    except services.HandoffError as exc:
        raise HttpError(exc.status, exc.message) from exc
    if to_user is not None and to_user.pk == user.pk:
        raise HttpError(422, "Pass it to someone else.")
    handoff = Handoff.objects.create(
        clinic=user.clinic,
        visit=visit,
        section=data.section,
        to_user=to_user,
        message=" ".join(data.message.split()),
        created_by=user,
    )
    # Not the message: it can say anything about the patient.
    record(
        request,
        "passed_on",
        visit=visit,
        handoff=handoff.pk,
        section=handoff.section,
        to=to_user.display_name if to_user else None,
    )
    _changed(handoff)
    return Status(201, _out(handoff))


@router.put("/{handoff_id}/done", response=HandoffOut)
def mark_done(request: HttpRequest, handoff_id: int, data: DoneIn):
    """Anyone on staff marks a hand-off done, or open again."""
    handoff = get_object_or_404(
        Handoff.objects.select_related("visit", "to_user"),
        pk=handoff_id,
        clinic=request.auth.clinic,
    )
    if bool(handoff.done_at) != data.done:
        record(
            request,
            "handoff_done",
            visit=handoff.visit,
            handoff=handoff.pk,
            section=handoff.section,
            to=handoff.to_user.display_name if handoff.to_user else None,
            done=data.done,
        )
    if data.done and handoff.done_at is None:
        handoff.done_at, handoff.done_by = timezone.now(), request.auth
    elif not data.done:
        handoff.done_at, handoff.done_by = None, None
    handoff.save(update_fields=["done_at", "done_by", "updated_at"])
    _changed(handoff)
    # The patient's status page says "go to the nurse" until this one is done.
    if handoff.at_finish:
        events.queue_changed(handoff.clinic_id)
    return _out(handoff)
