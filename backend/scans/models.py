from django.conf import settings
from django.db import models

from clinics.models import ClinicScoped
from patients.models import Patient
from visits.models import Order, Visit


class Scan(ClinicScoped):
    """A document the patient brought, photographed or uploaded (requirements §9).

    An old prescription, a lab report, anything on paper. It belongs to the
    patient's record and is marked external: OPDly didn't write it. The file
    is in S3; this row says where, and what the clinic noted about it.
    """

    class Kind(models.TextChoices):
        PRESCRIPTION = "prescription", "Prescription"
        REPORT = "report", "Test report"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        # The row exists and the browser has an upload link, but the file isn't confirmed.
        PENDING = "pending", "Uploading"
        STORED = "stored", "Stored"

    patient = models.ForeignKey(Patient, on_delete=models.PROTECT, related_name="scans")
    # The visit it was added in, if any. Discarding that visit keeps the scan.
    visit = models.ForeignKey(
        Visit, on_delete=models.SET_NULL, null=True, blank=True, related_name="scans"
    )
    # The test whose result this is (requirements §5), if it was attached to one.
    # Removing the test from its visit keeps the scan on the patient's record.
    test = models.ForeignKey(
        Order, on_delete=models.SET_NULL, null=True, blank=True, related_name="scans"
    )
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.OTHER)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    # Whose it is or what it is, e.g. "Dr Sharma, City Hospital".
    title = models.CharField(max_length=120, blank=True)
    # What the clinic writes about it by hand. Always available (principle 2).
    note = models.TextField(blank=True)
    # The date on the document, when known. Records are listed by it.
    document_date = models.DateField(null=True, blank=True)
    # Where the file is in the bucket. Never shown; links are made from it.
    key = models.CharField(max_length=300, unique=True)
    filename = models.CharField(max_length=200)
    content_type = models.CharField(max_length=100)
    size = models.PositiveIntegerField()
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["patient", "-created_at"])]

    def __str__(self):
        return f"{self.patient}: {self.title or self.filename}"


class ScanField(ClinicScoped):
    """One thing read from a scan: a medicine, a test result, the date (D-0017).

    It starts as a suggestion from the extraction service, unverified. A doctor
    confirms it, changing it first if it was misread, or rejects it, which
    deletes it (D-0004).
    """

    scan = models.ForeignKey(Scan, on_delete=models.CASCADE, related_name="fields")
    position = models.PositiveSmallIntegerField(default=0)
    # One of assist.suggestions.SECTIONS, with that section's values.
    section = models.CharField(max_length=16)
    values = models.JSONField(default=dict)
    # The piece of the document it was read from, to compare against.
    source = models.CharField(max_length=300, blank=True)
    # Empty until a doctor confirms it.
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    # The doctor changed what was read before confirming it.
    edited = models.BooleanField(default=False)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return f"{self.scan}: {self.section}"
