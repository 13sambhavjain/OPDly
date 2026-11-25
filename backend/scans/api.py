import uuid
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from django.conf import settings
from django.db.models import Prefetch
from django.http import HttpRequest, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Field, Router, Schema, Status
from ninja.errors import HttpError

from accounts.models import Role, User
from accounts.permissions import can
from accounts.security import doctor_auth, nurse_auth
from activity.log import record
from assist import services as assist
from assist.models import Job
from assist.suggestions import Section, clean_values, in_order
from live import events
from patients.models import Patient
from visits.models import Order, Visit
from visits.schemas import Line

from . import storage
from .models import Scan, ScanField

router = Router(tags=["scans"], auth=nurse_auth)

KindName = Literal["prescription", "report", "other"]
# What can be added, and the ending its file gets in the bucket.
FILE_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "application/pdf": "pdf",
}


class ScanIn(Schema):
    patient_id: int
    # The visit it is added in, if any.
    visit_id: int | None = None
    # A test in that visit: the scan is its result (requirements §5).
    test_uid: UUID | None = None
    kind: KindName = "other"
    title: Line = Field(default="", max_length=120)
    # The date on the document, if known.
    document_date: date | None = None
    filename: str = Field(min_length=1, max_length=200)
    content_type: str = Field(max_length=100)
    size: int = Field(gt=0)


class ScanDetailsIn(Schema):
    kind: KindName
    title: Line = Field(default="", max_length=120)
    note: str = Field(default="", max_length=5000)
    document_date: date | None = None


class FieldIn(Schema):
    # Left out: confirmed as it was read. Given: what the doctor corrected it to.
    values: dict[str, str] | None = None


class ScanFieldOut(Schema):
    id: int
    section: Section
    values: dict[str, str]
    # The piece of the document it was read from.
    source: str
    # False: a suggestion nobody has checked yet (D-0004).
    verified: bool
    verified_by: str
    verified_at: datetime | None
    # The doctor changed what was read before confirming it.
    edited: bool


class ReadingOut(Schema):
    """How the automatic reading of a scan went."""

    # queued, running, done or failed.
    status: str
    error: str
    provider: str


class ScanTestOut(Schema):
    visit_id: int
    uid: UUID
    name: str


class ScanOut(Schema):
    id: int
    patient_id: int
    visit_id: int | None
    # The test whose result this is, if it was attached to one.
    test: ScanTestOut | None
    kind: KindName
    title: str
    note: str
    document_date: date | None
    filename: str
    content_type: str
    size: int
    uploaded_by: str
    uploaded_at: datetime
    # None: it was never sent for reading.
    reading: ReadingOut | None
    fields: list[ScanFieldOut]
    can_delete: bool


class UploadOut(Schema):
    scan: ScanOut
    # PUT the file here, with these headers, then call …/uploaded.
    upload_url: str
    upload_headers: dict[str, str]


def _can_delete(scan: Scan, user: User, fields: list[ScanField]) -> bool:
    """A doctor deletes any scan. Whoever may add scans deletes one in which
    nothing was confirmed, such as one added to the wrong patient."""
    if user.has_role(Role.DOCTOR):
        return True
    return can(user, "add_scans") and not any(f.verified_at for f in fields)


def scan_out(scan: Scan, user: User) -> ScanOut:
    fields = list(scan.fields.all())
    jobs = sorted(scan.jobs.all(), key=lambda j: j.pk)
    job = assist.settle(jobs[-1]) if jobs else None
    test = scan.test
    return ScanOut(
        id=scan.pk,
        patient_id=scan.patient_id,
        visit_id=scan.visit_id,
        test=ScanTestOut(visit_id=test.visit_id, uid=test.uid, name=test.name) if test else None,
        kind=scan.kind,
        title=scan.title,
        note=scan.note,
        document_date=scan.document_date,
        filename=scan.filename,
        content_type=scan.content_type,
        size=scan.size,
        uploaded_by=scan.uploaded_by.display_name,
        uploaded_at=scan.created_at,
        reading=ReadingOut(status=job.status, error=job.error, provider=job.provider)
        if job
        else None,
        fields=[
            ScanFieldOut(
                id=f.pk,
                section=f.section,
                values=in_order(f.section, f.values),
                source=f.source,
                verified=f.verified_at is not None,
                verified_by=f.verified_by.display_name if f.verified_by else "",
                verified_at=f.verified_at,
                edited=f.edited,
            )
            for f in fields
        ],
        can_delete=_can_delete(scan, user, fields),
    )


def _scans(request: HttpRequest):
    return (
        Scan.objects.filter(clinic=request.auth.clinic)
        .select_related("uploaded_by", "test", "patient")
        .prefetch_related(
            Prefetch("fields", queryset=ScanField.objects.select_related("verified_by")),
            Prefetch("jobs", queryset=Job.objects.order_by("pk")),
        )
    )


def _scan(request: HttpRequest, scan_id: int, stored: bool = True) -> Scan:
    scans = _scans(request)
    if stored:
        scans = scans.filter(status=Scan.Status.STORED)
    return get_object_or_404(scans, pk=scan_id)


def _fresh(request: HttpRequest, scan_id: int) -> ScanOut:
    """The scan as it is after a change."""
    return scan_out(_scan(request, scan_id), request.auth)


def _require_add(request: HttpRequest):
    if not can(request.auth, "add_scans"):
        raise HttpError(403, "You don't have permission to add or change scans.")


def _check_date(clinic, document_date: date | None):
    if document_date and document_date > clinic.local_now().date():
        raise HttpError(422, "The document's date can't be in the future.")


@router.get("", response=list[ScanOut])
def list_scans(request: HttpRequest, patient_id: int):
    """A patient's scans, the newest document first (requirements §9)."""
    clinic = request.auth.clinic
    scans = list(_scans(request).filter(patient_id=patient_id, status=Scan.Status.STORED))
    scans.sort(
        key=lambda s: (s.document_date or clinic.local_date(s.created_at), s.pk), reverse=True
    )
    return [scan_out(s, request.auth) for s in scans]


@router.post("", response={201: UploadOut})
def add_scan(request: HttpRequest, data: ScanIn):
    """Announce a file, and get a link to upload it to.

    The browser then sends the file straight to the bucket, and calls
    `…/uploaded`. Until then the scan isn't on the patient's record.
    """
    _require_add(request)
    clinic = request.auth.clinic
    if not storage.available():
        raise HttpError(503, "Scans aren't set up on this server.")
    if data.content_type not in FILE_TYPES:
        raise HttpError(422, "Only photos (JPEG, PNG or WebP) and PDFs can be added.")
    if data.size > settings.SCAN_MAX_BYTES:
        limit = settings.SCAN_MAX_BYTES // (1024 * 1024)
        raise HttpError(422, f"The file is larger than {limit} MB.")
    _check_date(clinic, data.document_date)
    patient = get_object_or_404(Patient, pk=data.patient_id, clinic=clinic)
    visit, test = None, None
    if data.visit_id is not None:
        visit = get_object_or_404(Visit, pk=data.visit_id, clinic=clinic, patient=patient)
    if data.test_uid is not None:
        if visit is None:
            raise HttpError(422, "A test's result needs its visit.")
        test = Order.objects.filter(visit=visit, uid=data.test_uid, kind=Order.Kind.TEST).first()
        if test is None:
            raise HttpError(404, "This test isn't saved in the visit yet.")
    scan = Scan.objects.create(
        clinic=clinic,
        patient=patient,
        visit=visit,
        test=test,
        kind=data.kind,
        title=data.title,
        document_date=data.document_date,
        key=f"clinics/{clinic.pk}/patients/{patient.pk}/{uuid.uuid4().hex}."
        f"{FILE_TYPES[data.content_type]}",
        filename=data.filename.strip() or "scan",
        content_type=data.content_type,
        size=data.size,
        uploaded_by=request.auth,
    )
    return Status(
        201,
        UploadOut(
            scan=scan_out(_scan(request, scan.pk, stored=False), request.auth),
            upload_url=storage.upload_link(scan.key, scan.content_type, scan.size),
            upload_headers={"Content-Type": scan.content_type},
        ),
    )


@router.post("/{scan_id}/uploaded", response=ScanOut)
def scan_uploaded(request: HttpRequest, scan_id: int):
    """The file is in the bucket: put the scan on the patient's record.

    It is sent for reading when the clinic has that switched on. Whatever the
    reading comes to, the scan is saved.
    """
    _require_add(request)
    scan = get_object_or_404(
        Scan.objects.select_for_update(of=("self",)), pk=scan_id, clinic=request.auth.clinic
    )
    if scan.status == Scan.Status.PENDING:
        try:
            size = storage.stored_size(scan.key)
        except storage.StorageError as exc:
            raise HttpError(503, "The scan can't be checked right now. Try again.") from exc
        if size is None:
            raise HttpError(409, "The file didn't arrive. Try adding it again.")
        if size != scan.size:
            raise HttpError(409, "The file that arrived isn't the one that was announced.")
        scan.status = Scan.Status.STORED
        scan.save(update_fields=["status"])
        # Now it is on the record. A pending upload never was, so it isn't logged.
        record(request, "scan_added", visit=scan.visit_id, patient=scan.patient_id, scan=scan.pk)
        if request.auth.clinic.get_settings().assist.read_scans:
            assist.read_scan(scan, request.auth)
        events.scans_changed(scan.clinic_id, scan.patient_id)
    return _fresh(request, scan_id)


@router.get("/{scan_id}/file", response={302: None})
def scan_file(request: HttpRequest, scan_id: int):
    """Send the browser to the file, by a link that works for a few minutes."""
    scan = _scan(request, scan_id)
    return HttpResponseRedirect(storage.view_link(scan.key, scan.filename, scan.content_type))


@router.put("/{scan_id}", response=ScanOut)
def update_scan(request: HttpRequest, scan_id: int, data: ScanDetailsIn):
    """What kind of document it is, whose, its date, and the clinic's own note on it."""
    _require_add(request)
    _check_date(request.auth.clinic, data.document_date)
    scan = _scan(request, scan_id)
    before = (scan.kind, scan.title, scan.note, scan.document_date)
    scan.kind = data.kind
    scan.title = data.title
    scan.note = data.note.strip()
    scan.document_date = data.document_date
    scan.save(update_fields=["kind", "title", "note", "document_date"])
    if before != (scan.kind, scan.title, scan.note, scan.document_date):
        record(request, "scan_changed", visit=scan.visit_id, patient=scan.patient_id, scan=scan.pk)
    events.scans_changed(scan.clinic_id, scan.patient_id)
    return _fresh(request, scan_id)


@router.delete("/{scan_id}", response={204: None})
def delete_scan(request: HttpRequest, scan_id: int):
    """Delete a scan for good, with its file and everything read from it.

    For one added by mistake, say to the wrong patient. It can't be undone.
    """
    scan = _scan(request, scan_id)
    if not _can_delete(scan, request.auth, list(scan.fields.all())):
        raise HttpError(403, "Only a doctor can delete a scan with confirmed fields.")
    # The file first: if it can't be deleted, the scan stays, and nothing is orphaned.
    try:
        storage.delete(scan.key)
    except storage.StorageError as exc:
        raise HttpError(503, "The scan can't be deleted right now. Try again.") from exc
    clinic_id, patient_id = scan.clinic_id, scan.patient_id
    # That a scan was deleted, not what it was (D-0011).
    record(request, "scan_deleted", visit=scan.visit_id, patient=patient_id, scan=scan.pk)
    scan.delete()
    events.scans_changed(clinic_id, patient_id)
    return Status(204, None)


@router.post("/{scan_id}/read", response=ScanOut)
def read_scan(request: HttpRequest, scan_id: int):
    """Send the scan for reading again. Suggestions nobody confirmed are replaced."""
    _require_add(request)
    if not request.auth.clinic.get_settings().assist.read_scans:
        raise HttpError(409, "Reading scans is switched off for this clinic (Settings).")
    scan = _scan(request, scan_id)
    if assist.read_scan(scan, request.auth) is None:
        raise HttpError(503, "Reading scans isn't set up on this server.")
    record(request, "scan_read", visit=scan.visit_id, patient=scan.patient_id, scan=scan.pk)
    events.scans_changed(scan.clinic_id, scan.patient_id)
    return _fresh(request, scan_id)


def _field(request: HttpRequest, scan_id: int, field_id: int) -> ScanField:
    return get_object_or_404(
        ScanField.objects.select_related("scan"),
        pk=field_id,
        scan_id=scan_id,
        scan__status=Scan.Status.STORED,
        clinic=request.auth.clinic,
    )


@router.put("/{scan_id}/fields/{field_id}", response=ScanOut, auth=doctor_auth)
def confirm_field(request: HttpRequest, scan_id: int, field_id: int, data: FieldIn):
    """A doctor confirms what was read, after correcting it if need be (D-0004).

    A confirmed date becomes the document's date.
    """
    field = _field(request, scan_id, field_id)
    values = field.values
    if data.values is not None:
        try:
            values = clean_values(field.section, data.values)
        except ValueError as exc:
            raise HttpError(422, str(exc).capitalize() + ".") from exc
    document_date = None
    if field.section == "date":
        document_date = date.fromisoformat(values["date"])
        _check_date(request.auth.clinic, document_date)
    changed = values != field.values
    field.edited = field.edited or changed
    record(
        request,
        "scan_field",
        visit=field.scan.visit_id,
        patient=field.scan.patient_id,
        scan=field.scan_id,
        field=field.pk,
        section=field.section,
        outcome="corrected" if changed else "confirmed",
    )
    field.values = values
    field.verified_by = request.auth
    field.verified_at = timezone.now()
    field.save()
    scan = field.scan
    if document_date:
        scan.document_date = document_date
        scan.save(update_fields=["document_date"])
    events.scans_changed(scan.clinic_id, scan.patient_id)
    return _fresh(request, scan_id)


@router.delete("/{scan_id}/fields/{field_id}", response=ScanOut, auth=doctor_auth)
def reject_field(request: HttpRequest, scan_id: int, field_id: int):
    """A doctor rejects what was read, or removes something confirmed by mistake.

    It is deleted. The scan itself still shows what the document says.
    """
    field = _field(request, scan_id, field_id)
    scan = field.scan
    record(
        request,
        "scan_field",
        visit=scan.visit_id,
        patient=scan.patient_id,
        scan=scan.pk,
        field=field.pk,
        section=field.section,
        outcome="rejected",
    )
    field.delete()
    events.scans_changed(scan.clinic_id, scan.patient_id)
    return _fresh(request, scan_id)
