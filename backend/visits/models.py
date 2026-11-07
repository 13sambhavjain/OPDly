import uuid

from django.conf import settings
from django.db import models

from clinics.models import ClinicScoped
from patients.models import Patient
from queues.models import Token


class Visit(ClinicScoped):
    """One patient's consultation on one day, from queue to hand-off."""

    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"

    patient = models.ForeignKey(Patient, on_delete=models.PROTECT, related_name="visits")
    token = models.OneToOneField(
        Token, on_delete=models.PROTECT, null=True, blank=True, related_name="visit"
    )
    # Empty until a doctor works on the visit, when a nurse started it (D-0008).
    doctor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    started_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.IN_PROGRESS)
    # Values of the clinic's visit fields, such as weight and BP (D-0001).
    extra = models.JSONField(default=dict, blank=True)
    # [{"uid", "name", "duration"}], picked from the clinic's symptom list or typed.
    symptoms = models.JSONField(default=list, blank=True)
    # The "analysis and notes" section. Every other section has its own note.
    notes = models.TextField(blank=True)
    symptoms_note = models.TextField(blank=True)
    medicines_note = models.TextField(blank=True)
    precautions_note = models.TextField(blank=True)
    procedures_note = models.TextField(blank=True)
    tests_note = models.TextField(blank=True)
    # Raised by every save. A save made from an older version is refused, so
    # two devices can't silently overwrite each other.
    version = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["patient", "-started_at"])]

    def __str__(self):
        return f"{self.patient} · {self.started_at:%Y-%m-%d}"


class Order(ClinicScoped):
    """A medicine, precaution, procedure or test the doctor adds to a visit (D-0001)."""

    class Kind(models.TextChoices):
        MEDICINE = "medicine", "Medicine"
        PRECAUTION = "precaution", "Precaution"
        PROCEDURE = "procedure", "Procedure"
        TEST = "test", "Test"

    visit = models.ForeignKey(Visit, on_delete=models.CASCADE, related_name="orders")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    # Made by the web app when the row is added, so a save can tell an edited
    # row from a new one.
    uid = models.UUIDField(default=uuid.uuid4)
    position = models.PositiveSmallIntegerField(default=0)
    name = models.CharField(max_length=200)
    # Medicines only: the medicine on the clinic's list it was picked from,
    # or empty for one typed by hand.
    drug = models.ForeignKey(
        "medicines.Drug", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    # Tests only: the test on the clinic's list it was picked from, or empty.
    lab_test = models.ForeignKey(
        "catalogue.LabTest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    # Medicines only. Filled in from the medicine's rules and defaults, and editable.
    dose = models.CharField(max_length=100, blank=True)
    frequency = models.CharField(max_length=100, blank=True)
    timing = models.CharField(max_length=100, blank=True)
    duration = models.CharField(max_length=100, blank=True)
    note = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["kind", "position"]
        constraints = [models.UniqueConstraint(fields=["visit", "uid"], name="unique_order_uid")]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.name}"


class TestResult(ClinicScoped):
    """A test's result, typed in (requirements §5). Scanned reports come with slice 8.

    It is kept apart from what the visit's autosave sends, so it can be added
    after the visit is finished, when the patient comes back with the report.
    Removing the test from the visit removes its result.
    """

    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name="result")
    text = models.TextField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.order}: {self.text[:40]}"
