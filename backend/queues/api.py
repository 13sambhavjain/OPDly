import logging
from datetime import date

import redis
from django.conf import settings
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Router, Status
from ninja.errors import HttpError
from ninja.throttling import AnonRateThrottle

from accounts.permissions import allowed_out
from accounts.security import nurse_auth
from activity.log import record
from clinics.models import Clinic
from handoffs.services import with_the_nurses
from patients.models import Patient
from patients.schemas import patient_out
from patients.services import MatchQuery, age_display, find_candidates

from . import services
from .models import Token
from .schemas import (
    CandidateOut,
    DisplayOut,
    JoinIn,
    JoiningIn,
    JoinOut,
    LinkIn,
    OpdWindowOut,
    PublicClinicOut,
    PublicTokenOut,
    QueueOut,
    QueueTodayOut,
    TokenAction,
    TokenDetailOut,
    TokenOut,
    WalkInIn,
)

public_router = Router(tags=["public"], auth=None)
router = Router(tags=["queue"], auth=nurse_auth)

S = Token.Status

logger = logging.getLogger(__name__)


class JoinThrottle(AnonRateThrottle):
    """The QR form's rate limit, counted in Redis. With Redis away nobody is limited: a
    patient turned away is worse, and joining still takes the day's code (D-0016)."""

    def allow_request(self, request: HttpRequest) -> bool:
        try:
            return super().allow_request(request)
        except redis.RedisError as exc:
            logger.warning("QR form not rate limited: %s", exc)
            return True


def token_out(token: Token, today) -> TokenOut:
    patient = token.patient
    intake = token.intake
    if patient:
        name, gender, place = patient.name, patient.gender, patient.place
        age = age_display(patient.date_of_birth, today, patient.dob_approximate)
    else:
        name, gender = intake.get("name", ""), intake.get("gender", "")
        place = intake.get("place", "")
        dob = intake.get("date_of_birth")
        age = (
            age_display(date.fromisoformat(dob), today, intake.get("dob_approximate", False))
            if dob
            else ""
        )
    visit = getattr(token, "visit", None)
    return TokenOut(
        id=token.pk,
        number=token.number,
        status=token.status,
        source=token.source,
        match=token.match,
        name=name,
        age=age,
        gender=gender,
        place=place,
        visited_before=intake.get("visited_before"),
        patient=patient_out(patient, today) if patient else None,
        visit_id=visit.pk if visit else None,
        handoff=visit.handoff if visit else "",
        created_at=token.created_at,
        called_at=token.called_at,
    )


def token_detail(token: Token, clinic: Clinic) -> TokenDetailOut:
    today = clinic.local_now().date()
    candidates = []
    if token.match == Token.Match.PENDING:
        intake = token.intake
        query = MatchQuery(
            name=intake.get("name", ""),
            date_of_birth=(
                date.fromisoformat(intake["date_of_birth"]) if intake.get("date_of_birth") else None
            ),
            dob_approximate=intake.get("dob_approximate", False),
            gender=intake.get("gender", ""),
            place=intake.get("place", ""),
            phone=intake.get("phone", ""),
            clinic_patient_id=intake.get("patient_id", ""),
        )
        candidates = [
            CandidateOut(patient=patient_out(c.patient, today), score=c.score, reasons=c.reasons)
            for c in find_candidates(clinic, query)
        ]
    return TokenDetailOut(token=token_out(token, today), intake=token.intake, candidates=candidates)


# Public: the QR form and the patient's status page. No login.


def _public_clinic(slug: str) -> Clinic:
    return get_object_or_404(Clinic, slug=slug)


@public_router.get("/clinics/{slug}", response=PublicClinicOut)
def public_clinic(request: HttpRequest, slug: str):
    clinic = _public_clinic(slug)
    state = services.current_state(services.default_queue(clinic))
    windows = services.windows_on(state.settings, state.now_local.date())
    return PublicClinicOut(
        name=clinic.name,
        is_open=services.joining_open(state),
        hours_today=[OpdWindowOut(start=w.start, end=w.end) for w in windows],
        phone_required=clinic.get_settings().patient_form.phone_required,
    )


@public_router.post(
    "/clinics/{slug}/join",
    response={200: JoinOut, 201: JoinOut},
    throttle=[JoinThrottle(settings.PUBLIC_JOIN_RATE)],
)
def public_join(request: HttpRequest, slug: str, data: JoinIn):
    clinic = _public_clinic(slug)
    queue = services.default_queue(clinic)
    token, created = services.join_by_qr(
        queue,
        code=data.code,
        intake=data.to_intake(language=data.language),
        device_key=data.device_key,
    )
    body = JoinOut(status_key=token.status_key, number=token.number, already_joined=not created)
    return Status(201 if created else 200, body)


@public_router.get("/tokens/{status_key}", response=PublicTokenOut)
def public_token(request: HttpRequest, status_key: str):
    token = get_object_or_404(
        Token.objects.select_related("queue__clinic", "day"), status_key=status_key
    )
    clinic = token.queue.clinic
    if not clinic.get_settings().queue.patient_status_page:
        raise HttpError(404, "Not found.")
    services.current_state(token.queue)
    token.refresh_from_db()
    session = Token.objects.filter(queue=token.queue, session_start=token.session_start)
    ahead = (
        session.filter(status=S.WAITING, number__lt=token.number).count()
        if token.status == S.WAITING
        else 0
    )
    now_serving = list(
        session.filter(status__in=[S.CALLED, S.IN_VISIT])
        .order_by("-called_at", "-number")
        .values_list("number", flat=True)[:3]
    )
    return PublicTokenOut(
        clinic_name=clinic.name,
        clinic_slug=clinic.slug,
        number=token.number,
        status=token.status,
        date=token.day.date,
        ahead=ahead,
        now_serving=now_serving,
        go_to_nurse=token.status == S.DONE and with_the_nurses(token),
    )


# Staff


@router.get("/today", response=QueueTodayOut)
def queue_today(request: HttpRequest, queue_id: int | None = None):
    clinic = request.auth.clinic
    queue = services.get_queue(clinic, queue_id)
    state = services.current_state(queue)
    tokens = (
        Token.objects.filter(queue=queue, session_start=state.session_start)
        .select_related("patient", "visit")
        .order_by("number")
    )
    today = state.now_local.date()
    return QueueTodayOut(
        queue=QueueOut(id=queue.pk, name=str(queue)),
        date=today,
        session_start=state.session_start,
        join_code=state.day.join_code,
        is_open=services.joining_open(state),
        joining=state.day.joining,
        within_hours=services.is_open(state.settings, state.now_local),
        allowed=allowed_out(request.auth),
        tokens=[token_out(t, today) for t in tokens],
    )


@router.put("/joining", response=QueueTodayOut)
def set_joining(request: HttpRequest, data: JoiningIn, queue_id: int | None = None):
    """Open or close the QR form by hand for today, or go back to following the hours."""
    queue = services.get_queue(request.auth.clinic, queue_id)
    services.set_joining(request.auth, queue, data.mode)
    record(request, "joining", mode=data.mode)
    return queue_today(request, queue_id)


@router.get("/display", response=DisplayOut)
def display(request: HttpRequest, queue_id: int | None = None):
    """For the screen in the clinic: the day's code and who is being called."""
    clinic = request.auth.clinic
    queue = services.get_queue(clinic, queue_id)
    state = services.current_state(queue)
    session = Token.objects.filter(queue=queue, session_start=state.session_start)
    return DisplayOut(
        clinic_name=clinic.name,
        clinic_slug=clinic.slug,
        queue_id=queue.pk,
        join_code=state.day.join_code,
        date=state.now_local.date(),
        is_open=services.joining_open(state),
        now_calling=list(
            session.filter(status=S.CALLED).order_by("-called_at").values_list("number", flat=True)
        ),
        waiting=session.filter(status=S.WAITING).count(),
    )


@router.post("/tokens", response={201: TokenOut})
def add_walk_in(request: HttpRequest, data: WalkInIn, queue_id: int | None = None):
    user = request.auth
    queue = services.get_queue(user.clinic, queue_id)
    patient = None
    if data.patient_id is not None:
        patient = get_object_or_404(Patient, pk=data.patient_id, clinic=user.clinic)
    intake = data.intake.to_intake() if data.intake else {}
    token = services.add_walk_in(queue, user, intake=intake, patient=patient)
    # Not the details typed for a new patient: they belong to the record, once matched.
    record(request, "walk_in", patient=patient, token=token.number)
    return Status(201, token_out(token, user.clinic.local_now().date()))


@router.get("/tokens/{token_id}", response=TokenDetailOut)
def get_token(request: HttpRequest, token_id: int):
    """A token with the details as entered and, until matched, possible earlier records."""
    clinic = request.auth.clinic
    token = get_object_or_404(Token.objects.select_related("patient"), pk=token_id, clinic=clinic)
    return token_detail(token, clinic)


@router.post("/tokens/{token_id}/link", response=TokenOut)
def link(request: HttpRequest, token_id: int, data: LinkIn):
    user = request.auth
    patient = get_object_or_404(Patient, pk=data.patient_id, clinic=user.clinic)
    token = services.link_patient(user, token_id, patient)
    record(request, "matched", patient=patient, token=token.number)
    return token_out(token, user.clinic.local_now().date())


@router.post("/tokens/{token_id}/new-patient", response=TokenOut)
def new_patient(request: HttpRequest, token_id: int):
    user = request.auth
    token = services.create_patient_from_intake(user, token_id)
    record(request, "matched", patient=token.patient_id, token=token.number, new=True)
    return token_out(token, user.clinic.local_now().date())


@router.post("/tokens/{token_id}/{action}", response=TokenOut)
def token_action(request: HttpRequest, token_id: int, action: TokenAction):
    """call (doctor only), skip, miss, requeue or cancel."""
    user = request.auth
    token = services.apply_action(user, token_id, action)
    return token_out(token, user.clinic.local_now().date())
