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

    class Handoff(models.TextChoices):
        NONE = "", "Not yet"
        NURSES = "nurses", "To the nurses"
        PATIENT = "patient", "Straight to the patient"

    class Copy(models.TextChoices):
        NOT_CHOSEN = "", "Not chosen yet"
        NONE = "none", "No copy"
        THIS = "this", "This visit"
        LAST = "last", "With the last visit"
        LAST_3 = "last_3", "With the last 3 visits"
        ALL = "all", "With every earlier visit"

    status = models.CharField(max_length=16, choices=Status.choices, default=Status.IN_PROGRESS)
    # Where the doctor sent the patient on finishing (requirements §6). Empty
    # while the visit is in progress, also after it is reopened.
    handoff = models.CharField(max_length=8, choices=Handoff.choices, blank=True, default="")
    # The doctor's choice on finishing: whether the patient gets a printed copy,
    # and which earlier visits go with it (requirements §8). Empty while the
    # visit is in progress, also after it is reopened.
    patient_copy = models.CharField(max_length=8, choices=Copy.choices, blank=True, default="")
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
    # When the doctor last finished the visit. It stays set when the visit is
    # reopened, so a visit that was ever finished can't be discarded.
    completed_at = models.DateTimeField(null=True, blank=True)
    # Who wrote in which section since the visit was started or last reopened:
    # {"medicines": [user IDs]}. Finishing writes it to the activity log as one
    # entry and starts it again, so the log has who changed what without an
    # entry for every save (D-0018).
    written_by = models.JSONField(default=dict, blank=True)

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
    # Procedures only: the procedure on the clinic's list it was picked from, or empty.
    procedure = models.ForeignKey(
        "catalogue.Procedure", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    # The list's price, copied when the visit is finished, so a later change to
    # the list doesn't change this bill. Empty before then: the bill uses the
    # list's current price (billing.services).
    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # Medicines only. Filled in from the medicine's rules and defaults, and editable.
    dose = models.CharField(max_length=100, blank=True)
    frequency = models.CharField(max_length=100, blank=True)
    timing = models.CharField(max_length=100, blank=True)
    duration = models.CharField(max_length=100, blank=True)
    note = models.CharField(max_length=300, blank=True)
    # A medicine given, a procedure done or a precaution explained, marked by
    # whoever did it (the nurse task list, requirements §6). Kept apart from
    # what the visit's autosave sends, like a test's result.
    done_at = models.DateTimeField(null=True, blank=True)
    done_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    # Set when the row was changed after it was marked done, e.g. a new dose
    # after the visit was reopened. The mark is taken off, so the task is done
    # again; ticking it clears this.
    changed_after_done = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # The kinds that become a nurse's tasks. Tests are done outside the clinic's OPD.
    TASK_KINDS = (Kind.MEDICINE, Kind.PROCEDURE, Kind.PRECAUTION)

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
