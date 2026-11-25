"""Writing to the activity log and reading it back (D-0018).

An endpoint calls record() as it makes a change. The entry says who did what
kind of thing, when, on which device, and to which visit or patient. It never
holds what was written about the patient: it names rows, conditions and scans
by their IDs, and screens look them up when they show the entry. So an entry
deleted from the record is gone from the log too (D-0011).

Entries go through a table in PostgreSQL (the outbox) on their way to DynamoDB,
so the entry and the change it describes are saved together or not at all.
"""

import json
import logging
import secrets
import uuid
from datetime import date, timedelta

from django.conf import settings
from django.core.cache import cache
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.utils import timezone
from django.utils.crypto import salted_hmac

from accounts.models import Role, User
from config import aws

from . import store
from .models import OutboxEntry

logger = logging.getLogger(__name__)

# After the log fails to answer, requests stop trying it for this long, so a log
# that is away costs one slow request, not every one. Entries wait meanwhile.
AWAY_SECONDS = 30
AWAY_KEY = "activity:away"
# Sent entries are read from here as well for this long (see OutboxEntry).
KEEP_SENT = timedelta(minutes=10)
# How many waiting entries one request sends at most.
SEND_AT_ONCE = 100


# A random ID each staff browser gets at login, kept for years (see device_of).
DEVICE_COOKIE = "opdly_device"
DEVICE_COOKIE_SECONDS = 5 * 365 * 24 * 60 * 60


def device_of(request: HttpRequest) -> str:
    """A short code for the browser this request came from: in effect, the device.

    It stays the same across logins, so the clinic can tell its devices apart,
    a shared one included, though not the people using it (D-0003). The cookie's
    value itself is never stored, so the log can't be used to copy it.
    """
    value = getattr(request, "_opdly_device", None) or request.COOKIES.get(DEVICE_COOKIE)
    if not value:
        return ""
    return salted_hmac("activity.device", value, algorithm="sha256").hexdigest()[:6]


def remember_device(request: HttpRequest, response: HttpResponse) -> None:
    """Give this browser its device ID, if it has none yet. Called at login."""
    if request.COOKIES.get(DEVICE_COOKIE):
        return
    value = secrets.token_urlsafe(16)
    request._opdly_device = value  # so this request's own entry has it already
    response.set_cookie(
        DEVICE_COOKIE,
        value,
        max_age=DEVICE_COOKIE_SECONDS,
        httponly=True,
        samesite="Lax",
        secure=settings.SESSION_COOKIE_SECURE,
    )


def _id(thing) -> int | None:
    return thing if thing is None or isinstance(thing, int) else thing.pk


def record(
    request: HttpRequest,
    action: str,
    *,
    visit=None,
    patient=None,
    user: User | None = None,
    **details,
) -> None:
    """Add an entry to the log, as part of the change this request is making.

    - `visit`: the Visit it is about. Its patient is taken from it.
    - `patient`: the Patient (or patient ID) it is about, when there is no visit.
    - `user`: who did it, when it isn't the logged-in user (a login, say).
    - `details`: what kind of change, in small values: IDs, section names, amounts.
      Never what was written about the patient.
    """
    user = user or getattr(request, "auth", None) or request.user
    clinic = user.clinic
    now = timezone.now()
    day = clinic.local_date(now)
    entry_id = uuid.uuid7()
    visit_id = _id(visit)
    patient_id = _id(patient) if patient is not None else getattr(visit, "patient_id", None)
    data = {
        "id": str(entry_id),
        "at": store.utc_text(now),
        "clinic": clinic.pk,
        "day": day.isoformat(),
        "action": action,
        "by": user.pk,
        # As they were at the time: a name changed later doesn't change the log.
        "by_name": user.display_name,
        "by_role": Role(user.role).name.lower(),
        "device": device_of(request),
        "visit": visit_id,
        "patient": patient_id,
        # Decimals and dates become text, as they would in any JSON.
        "details": json.loads(json.dumps(details, cls=DjangoJSONEncoder)),
    }
    OutboxEntry.objects.create(
        id=entry_id,
        clinic=clinic,
        at=now,
        day=day,
        visit_id=visit_id,
        patient_id=patient_id,
        user_id=user.pk,
        data=data,
    )
    # After the commit, so a change that is rolled back sends nothing. robust: a
    # failure to send must never turn a change that was saved into an error.
    transaction.on_commit(send_waiting, robust=True)


def _away() -> bool:
    try:
        return bool(cache.get(AWAY_KEY))
    except Exception:  # Redis away too: try the log anyway.
        return False


def _mark_away() -> None:
    try:
        cache.set(AWAY_KEY, True, AWAY_SECONDS)
    except Exception:
        pass


def send_waiting(*, retry_now: bool = False) -> int:
    """Send entries waiting in the outbox to the log, oldest first. Returns how many.

    Each request that records something calls this once it commits, so entries
    that waited for the log go with the next change. `manage.py send_activity`
    calls it too, with retry_now, which doesn't wait out a recent failure.
    """
    if not settings.ACTIVITY_TABLE or (_away() and not retry_now):
        return 0
    sent = 0
    for entry in OutboxEntry.objects.filter(sent_at=None).order_by("at")[:SEND_AT_ONCE]:
        try:
            store.put(entry.data)
        except aws.AwsError:
            logger.warning("The activity log can't be reached; entries wait in the outbox.")
            _mark_away()
            break
        OutboxEntry.objects.filter(pk=entry.pk).update(sent_at=timezone.now())
        sent += 1
    OutboxEntry.objects.filter(sent_at__lt=timezone.now() - KEEP_SENT).delete()
    return sent


class Found:
    """Entries read back, newest first, each with `pending` when it is still waiting."""

    def __init__(self, entries: list[dict], complete: bool):
        self.entries = entries
        # False when the log couldn't be read, so only entries in the outbox are here.
        self.complete = complete


def _read(outbox, from_log, limit: int) -> Found:
    # The outbox first: an entry sent between the two reads is then in one or the other.
    local = {row.data["id"]: (row.data, row.sent_at is None) for row in outbox}
    stored: list[dict] = []
    complete = True
    if settings.ACTIVITY_TABLE:
        try:
            stored = from_log()
        except aws.AwsError:
            logger.warning("The activity log can't be read.")
            complete = False
    entries = {entry["id"]: {**entry, "pending": False} for entry in stored}
    for entry_id, (entry, waiting) in local.items():
        entries.setdefault(entry_id, {**entry, "pending": waiting})
    newest_first = sorted(entries.values(), key=lambda e: (e["at"], e["id"]), reverse=True)
    return Found(newest_first[:limit], complete)


def for_visit(clinic_id: int, visit_id: int, limit: int = 500) -> Found:
    outbox = OutboxEntry.objects.filter(clinic_id=clinic_id, visit_id=visit_id)
    return _read(outbox, lambda: store.for_visit(clinic_id, visit_id, limit), limit)


def for_patient(clinic_id: int, patient_id: int, limit: int = 300) -> Found:
    outbox = OutboxEntry.objects.filter(clinic_id=clinic_id, patient_id=patient_id)
    return _read(outbox, lambda: store.for_patient(clinic_id, patient_id, limit), limit)


def for_day(clinic_id: int, day: date, user_id: int | None = None, limit: int = 1000) -> Found:
    outbox = OutboxEntry.objects.filter(clinic_id=clinic_id, day=day)
    if user_id is not None:
        outbox = outbox.filter(user_id=user_id)
    return _read(outbox, lambda: store.for_day(clinic_id, day, user_id, limit), limit)


def changes(before: dict, after: dict, prefix: str = "") -> dict:
    """What differs between two dumps of a settings part: {key: new value}.

    Nested parts get dotted keys. A list or a long text is noted as changed,
    without its value.
    """
    found = {}
    for key in after.keys() | before.keys():
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        name = f"{prefix}{key}"
        if isinstance(new, dict) and isinstance(old, dict):
            found |= changes(old, new, f"{name}.")
        elif isinstance(new, (bool, int, float)) or new is None:
            found[name] = new
        elif isinstance(new, str) and len(new) <= 40:
            found[name] = new
        else:
            found[name] = "changed"
    return dict(sorted(found.items()))
