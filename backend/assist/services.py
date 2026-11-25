"""Jobs for the extraction service, and what becomes of its answers (D-0017)."""

import logging
from datetime import timedelta
from functools import partial

from django.db import transaction
from django.utils import timezone

from accounts.models import User
from catalogue.models import LabTest, Procedure
from config import aws
from live import events
from medicines.models import Drug
from scans import storage
from scans.models import Scan, ScanField
from visits.models import Visit

from . import queue
from .models import Job
from .suggestions import VISIT_SECTIONS, Suggestion

logger = logging.getLogger(__name__)

# A job nobody answered in this long has failed: the service is away, or it crashed.
STALE_AFTER = timedelta(seconds=180)
UNREACHABLE = "The reading service can't be reached right now. Try again in a while."
NO_ANSWER = "The reading service didn't answer. Try again."

OPEN = (Job.Status.QUEUED, Job.Status.RUNNING)
# The clinic's lists a suggested name is looked up on, by section.
LISTS = {"medicines": Drug, "tests": LabTest, "procedures": Procedure}


class AssistError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        self.message = message


def _announce(job: Job) -> None:
    events.job_changed(job.clinic_id, job.pk)
    if job.scan_id:
        events.scans_changed(job.clinic_id, job.scan.patient_id)


def _send(job_id: int) -> None:
    """Put the job on the queue. If that fails, the job has failed, and says so."""
    try:
        queue.send(job_id)
    except aws.AwsError as exc:
        logger.warning("Job %s not queued: %s", job_id, exc)
        if Job.objects.filter(pk=job_id, status=Job.Status.QUEUED).update(
            status=Job.Status.FAILED, error=UNREACHABLE, finished_at=timezone.now()
        ):
            _announce(Job.objects.select_related("scan").get(pk=job_id))


def _start(job: Job) -> Job:
    # Queued once the request has committed: the service may ask for the job at
    # once, and must find it.
    transaction.on_commit(partial(_send, job.pk))
    return job


def fill_from_text(visit: Visit, text: str, user: User) -> Job:
    if not queue.available():
        raise AssistError(503, "Fill from text isn't set up on this server.")
    return _start(
        Job.objects.create(
            clinic_id=visit.clinic_id, kind=Job.Kind.TEXT, visit=visit, text=text, requested_by=user
        )
    )


def read_scan(scan: Scan, user: User) -> Job | None:
    """Ask for a scan to be read. None when no extraction service is set up."""
    if not queue.available():
        return None
    # An earlier reading still waiting is over: its answer would be out of date.
    scan.jobs.filter(status__in=OPEN).update(
        status=Job.Status.FAILED, error="Replaced by a newer reading.", finished_at=timezone.now()
    )
    return _start(
        Job.objects.create(
            clinic_id=scan.clinic_id, kind=Job.Kind.SCAN, scan=scan, requested_by=user
        )
    )


def settle(job: Job) -> Job:
    """A job that has waited too long is marked failed, so every screen gets an end."""
    if job.status in OPEN and job.created_at < timezone.now() - STALE_AFTER:
        Job.objects.filter(pk=job.pk, status__in=OPEN).update(
            status=Job.Status.FAILED, error=NO_ANSWER, finished_at=timezone.now()
        )
        job.refresh_from_db()
    return job


def hints(clinic) -> dict[str, list[str]]:
    """Names from the clinic's lists, so a provider can spell what it reads the
    clinic's way. Nothing about any patient."""

    def names(model):
        return list(
            model.objects.filter(clinic=clinic, is_active=True).values_list("name", flat=True)
        )

    return {
        "symptoms": clinic.get_settings().lists.symptoms,
        "medicines": names(Drug),
        "tests": names(LabTest),
        "procedures": names(Procedure),
    }


def job_input(job: Job) -> dict:
    """What the extraction service is given to read."""
    scan = job.scan
    return {
        "id": job.pk,
        "kind": job.kind,
        "text": job.text,
        "file": (
            {
                "url": storage.view_link(
                    scan.key, scan.filename, scan.content_type, for_browser=False
                ),
                "content_type": scan.content_type,
                "kind": scan.kind,
            }
            if scan
            else None
        ),
        "hints": hints(job.scan.patient.clinic if scan else job.visit.patient.clinic),
    }


def take(job: Job) -> None:
    """The service has the job. Raises AssistError when it is already over."""
    if job.status not in OPEN:
        raise AssistError(409, "This job is already finished.")
    if job.status == Job.Status.QUEUED:
        job.status = Job.Status.RUNNING
        job.save(update_fields=["status"])
        _announce(job)


def finish(job: Job, provider: str, suggestions: list[Suggestion], error: str) -> None:
    """Record the service's answer. A scan's suggestions become its unverified fields."""
    if job.status not in OPEN:
        raise AssistError(409, "This job is already finished.")
    if job.kind == Job.Kind.TEXT:
        # Fill from text suggests parts of a visit only.
        suggestions = [s for s in suggestions if s.section in VISIT_SECTIONS]
    job.provider = provider[:60]
    job.finished_at = timezone.now()
    if error:
        job.status, job.error = Job.Status.FAILED, error[:300]
    else:
        job.status = Job.Status.DONE
        job.suggestions = [s.model_dump() for s in suggestions]
        if job.scan_id:
            _fields_from(job.scan, suggestions)
    job.save()
    _announce(job)


def _fields_from(scan: Scan, suggestions: list[Suggestion]) -> None:
    """Replace the scan's unverified fields with a new reading. What a doctor
    confirmed stays, and isn't suggested again."""
    scan.fields.filter(verified_at=None).delete()
    kept = list(scan.fields.all())
    confirmed = {(f.section, tuple(sorted(f.values.items()))) for f in kept}
    position = max((f.position for f in kept), default=-1) + 1
    for suggestion in suggestions:
        if (suggestion.section, tuple(sorted(suggestion.values.items()))) in confirmed:
            continue
        ScanField.objects.create(
            clinic_id=scan.clinic_id,
            scan=scan,
            position=position,
            section=suggestion.section,
            values=suggestion.values,
            source=suggestion.source,
        )
        position += 1


def list_ids(clinic, suggestions: list[dict]) -> list[int | None]:
    """For each suggestion, the item on the clinic's list with that exact name, if any.

    Worked out here, never taken from the service: the web app links a row to
    the list only when the clinic's own list has that name.
    """
    wanted: dict[str, set[str]] = {section: set() for section in LISTS}
    for s in suggestions:
        if s["section"] in LISTS:
            wanted[s["section"]].add(s["values"]["name"].lower())
    found: dict[str, dict[str, int]] = {}
    for section, model in LISTS.items():
        found[section] = {}
        if wanted[section]:
            for pk, name in model.objects.filter(clinic=clinic, is_active=True).values_list(
                "pk", "name"
            ):
                if name.lower() in wanted[section]:
                    found[section][name.lower()] = pk
    return [
        found.get(s["section"], {}).get(s["values"].get("name", "").lower()) for s in suggestions
    ]
