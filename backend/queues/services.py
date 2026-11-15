"""Queue rules: the day's join code, OPD hours, sessions, token numbers and status changes."""

import secrets
from dataclasses import dataclass
from datetime import date, datetime

from django.db.models import Max
from django.utils import timezone

from accounts.models import User
from accounts.permissions import Action, can
from clinics.models import Clinic
from clinics.settings_schema import WEEKDAYS, OpdWindow, QueueSettings
from live import events
from patients.models import Patient
from patients.services import next_clinic_patient_id

from .models import Queue, QueueDay, Token

S = Token.Status


class QueueError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def default_queue(clinic: Clinic) -> Queue:
    queue = Queue.objects.filter(clinic=clinic, is_active=True).order_by("pk").first()
    if queue is None:
        raise QueueError(404, "This clinic has no active queue.")
    return queue


def get_queue(clinic: Clinic, queue_id: int | None) -> Queue:
    if queue_id is None:
        return default_queue(clinic)
    queue = Queue.objects.filter(clinic=clinic, pk=queue_id).first()
    if queue is None:
        raise QueueError(404, "Queue not found.")
    return queue


def windows_on(settings: QueueSettings, day: date) -> list[OpdWindow]:
    return settings.opd_hours.get(WEEKDAYS[day.weekday()], [])


def is_open(settings: QueueSettings, now_local: datetime) -> bool:
    now = now_local.time()
    return any(w.start <= now < w.end for w in windows_on(settings, now_local.date()))


def session_start_for(settings: QueueSettings, now_local: datetime) -> datetime:
    """Start of the numbering period that now falls in: midnight or the latest reset time."""
    start = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    for reset in settings.reset_times:
        candidate = datetime.combine(now_local.date(), reset, tzinfo=now_local.tzinfo)
        if start < candidate <= now_local:
            start = candidate
    return start


def get_or_create_day(queue: Queue, day: date) -> QueueDay:
    queue_day, _ = QueueDay.objects.get_or_create(
        queue=queue,
        date=day,
        defaults={"clinic_id": queue.clinic_id, "join_code": f"{secrets.randbelow(10000):04d}"},
    )
    return queue_day


def expire_old_tokens(queue: Queue, session_start: datetime) -> None:
    """Tokens from an earlier session can't be used any more."""
    Token.objects.filter(
        queue=queue, session_start__lt=session_start, status__in=Token.EXPIRABLE
    ).update(status=S.EXPIRED, updated_at=timezone.now())


@dataclass
class QueueState:
    queue: Queue
    day: QueueDay
    session_start: datetime
    now_local: datetime
    settings: QueueSettings


def current_state(queue: Queue) -> QueueState:
    clinic = queue.clinic
    now_local = clinic.local_now()
    settings = clinic.get_settings().queue
    start = session_start_for(settings, now_local)
    expire_old_tokens(queue, start)
    return QueueState(
        queue=queue,
        day=get_or_create_day(queue, now_local.date()),
        session_start=start,
        now_local=now_local,
        settings=settings,
    )


def joining_open(state: QueueState) -> bool:
    """Whether the QR form takes patients now: the day's manual setting, else the hours."""
    if state.day.joining == QueueDay.Joining.AUTO:
        return is_open(state.settings, state.now_local)
    return state.day.joining == QueueDay.Joining.OPEN


def set_joining(user: User, queue: Queue, mode: str) -> QueueState:
    if not can(user, "open_close_joining"):
        raise QueueError(403, "You don't have permission to open or close joining.")
    state = current_state(queue)
    state.day.joining = mode
    state.day.save(update_fields=["joining"])
    events.queue_changed(queue.clinic_id)
    return state


def create_token(
    state: QueueState,
    *,
    source: str,
    intake: dict,
    patient: Patient | None = None,
    device_key: str = "",
    created_by: User | None = None,
) -> Token:
    # Lock the day's row so two joins at the same moment get different numbers.
    QueueDay.objects.select_for_update().get(pk=state.day.pk)
    last = Token.objects.filter(queue=state.queue, session_start=state.session_start).aggregate(
        last=Max("number")
    )["last"]
    events.queue_changed(state.queue.clinic_id)
    return Token.objects.create(
        clinic_id=state.queue.clinic_id,
        queue=state.queue,
        day=state.day,
        session_start=state.session_start,
        number=(last or 0) + 1,
        source=source,
        match=Token.Match.LINKED if patient else Token.Match.PENDING,
        patient=patient,
        intake=intake,
        status_key=secrets.token_urlsafe(16),
        device_key=device_key,
        created_by=created_by,
    )


def _same_name(a: str, b: str) -> bool:
    return " ".join(a.lower().split()) == " ".join(b.lower().split())


def join_by_qr(queue: Queue, *, code: str, intake: dict, device_key: str) -> tuple[Token, bool]:
    """Add a patient from the public form. Returns the token and whether it is new."""
    state = current_state(queue)
    if not joining_open(state):
        raise QueueError(403, "The clinic is not taking patients right now.")
    if code.strip() != state.day.join_code:
        raise QueueError(400, "That code is not right. Check today's code on the clinic screen.")
    if queue.clinic.get_settings().patient_form.phone_required and not intake.get("phone"):
        raise QueueError(400, "Phone number is required.")

    # The same person on the same phone already has a token: give it back
    # instead of a second one. Family members sharing a phone can still join.
    if device_key:
        same_device = Token.objects.filter(
            queue=queue,
            session_start=state.session_start,
            device_key=device_key,
            status__in=Token.ACTIVE,
        )
        for token in same_device:
            if _same_name(token.intake.get("name", ""), intake["name"]):
                return token, False

    token = create_token(state, source=Token.Source.QR, intake=intake, device_key=device_key)
    return token, True


def add_walk_in(queue: Queue, user: User, *, intake: dict, patient: Patient | None) -> Token:
    state = current_state(queue)
    if state.settings.walk_ins_only_in_opd_hours and not joining_open(state):
        raise QueueError(403, "Walk-ins can only be added during OPD hours.")
    if patient is not None:
        active = Token.objects.filter(
            queue=queue, session_start=state.session_start, patient=patient, status__in=Token.ACTIVE
        ).first()
        if active is not None:
            raise QueueError(409, f"{patient.name} is already in the queue as #{active.number}.")
    return create_token(
        state, source=Token.Source.STAFF, intake=intake, patient=patient, created_by=user
    )


# action: (statuses it can start from, resulting status, clinic permission
# needed; None means any staff member)
TRANSITIONS: dict[str, tuple[set[str], str, Action | None]] = {
    "call": ({S.WAITING, S.CALLED, S.SKIPPED, S.MISSED}, S.CALLED, "call_patient"),
    "skip": ({S.WAITING, S.CALLED}, S.SKIPPED, None),
    "miss": ({S.CALLED}, S.MISSED, None),
    "requeue": ({S.SKIPPED, S.MISSED}, S.WAITING, None),
    "cancel": ({S.WAITING, S.CALLED, S.SKIPPED, S.MISSED}, S.CANCELLED, None),
}


def locked_token(clinic: Clinic, token_id: int) -> Token:
    token = Token.objects.select_for_update().filter(clinic=clinic, pk=token_id).first()
    if token is None:
        raise QueueError(404, "Token not found.")
    current_state(token.queue)
    token.refresh_from_db()
    return token


def apply_action(user: User, token_id: int, action: str) -> Token:
    allowed_from, result, permission = TRANSITIONS[action]
    if permission and not can(user, permission):
        raise QueueError(403, "You don't have permission to do this.")
    token = locked_token(user.clinic, token_id)
    if token.status not in allowed_from:
        raise QueueError(409, f"Token #{token.number} is {token.get_status_display().lower()}.")
    token.status = result
    if result == S.CALLED:
        token.called_at = timezone.now()
    token.save()
    events.queue_changed(token.clinic_id)
    return token


def link_patient(user: User, token_id: int, patient: Patient) -> Token:
    token = locked_token(user.clinic, token_id)
    if token.status not in Token.ACTIVE or token.status == S.IN_VISIT:
        raise QueueError(409, f"Token #{token.number} can't be changed now.")
    token.patient = patient
    token.match = Token.Match.LINKED
    token.save()
    events.queue_changed(token.clinic_id)
    return token


def create_patient_from_intake(user: User, token_id: int) -> Token:
    token = locked_token(user.clinic, token_id)
    if token.match != Token.Match.PENDING:
        raise QueueError(409, f"Token #{token.number} is already matched.")
    if token.status not in Token.ACTIVE:
        raise QueueError(409, f"Token #{token.number} can't be changed now.")
    intake = token.intake
    token.patient = Patient.objects.create(
        clinic=user.clinic,
        clinic_patient_id=next_clinic_patient_id(user.clinic),
        name=intake["name"],
        date_of_birth=date.fromisoformat(intake["date_of_birth"]),
        dob_approximate=intake.get("dob_approximate", False),
        gender=intake["gender"],
        place=intake.get("place", ""),
        phone=intake.get("phone", ""),
    )
    token.match = Token.Match.NEW
    token.save()
    events.queue_changed(token.clinic_id)
    return token
