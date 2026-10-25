from django.conf import settings
from django.db import models

from clinics.models import ClinicScoped, Location
from patients.models import Patient


class Queue(ClinicScoped):
    """A queue belongs to a location plus a service (D-0005), e.g. Room 1 + OPD."""

    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="queues")
    service = models.CharField(max_length=100, default="OPD")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["location", "service"], name="unique_queue_per_service")
        ]

    def __str__(self):
        return f"{self.location} · {self.service}"


class QueueDay(ClinicScoped):
    """One calendar day of a queue, with the code patients need to join that day."""

    class Joining(models.TextChoices):
        AUTO = "auto", "Follows OPD hours"
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    queue = models.ForeignKey(Queue, on_delete=models.CASCADE, related_name="days")
    date = models.DateField()
    join_code = models.CharField(max_length=8)
    # Staff can open or close the QR form by hand. It goes back to following
    # the OPD hours the next day, because each day has its own row.
    joining = models.CharField(max_length=8, choices=Joining.choices, default=Joining.AUTO)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["queue", "date"], name="unique_queue_day")]

    def __str__(self):
        return f"{self.queue} · {self.date}"


class Token(ClinicScoped):
    """A patient's place in a queue.

    Numbers restart at midnight and at the clinic's reset times; each such
    period is a session, identified by session_start.
    """

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting"
        CALLED = "called", "Called"
        IN_VISIT = "in_visit", "With the doctor"
        DONE = "done", "Done"
        SKIPPED = "skipped", "Skipped"
        MISSED = "missed", "Missed"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Expired"

    class Source(models.TextChoices):
        QR = "qr", "QR form"
        STAFF = "staff", "Added by staff"

    class Match(models.TextChoices):
        PENDING = "pending", "Needs checking"
        LINKED = "linked", "Linked to an existing patient"
        NEW = "new", "New patient"

    # A token that is still in play for its session.
    ACTIVE = (Status.WAITING, Status.CALLED, Status.IN_VISIT, Status.SKIPPED, Status.MISSED)
    # A token that can still be expired when its session ends.
    EXPIRABLE = (Status.WAITING, Status.CALLED, Status.SKIPPED, Status.MISSED)

    queue = models.ForeignKey(Queue, on_delete=models.PROTECT, related_name="tokens")
    day = models.ForeignKey(QueueDay, on_delete=models.PROTECT, related_name="tokens")
    session_start = models.DateTimeField()
    number = models.PositiveIntegerField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.WAITING)
    source = models.CharField(max_length=8, choices=Source.choices)
    match = models.CharField(max_length=8, choices=Match.choices, default=Match.PENDING)
    patient = models.ForeignKey(
        Patient, on_delete=models.PROTECT, null=True, blank=True, related_name="tokens"
    )
    # What was typed into the join form, kept as entered.
    intake = models.JSONField(default=dict, blank=True)
    # Secret part of the patient's status page link.
    status_key = models.CharField(max_length=32, unique=True)
    # Random ID the patient's browser sends, to catch the same person joining twice.
    device_key = models.CharField(max_length=64, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    called_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["queue", "session_start", "number"], name="unique_token_number"
            )
        ]
        indexes = [models.Index(fields=["queue", "session_start", "status"])]

    def __str__(self):
        return f"#{self.number} ({self.get_status_display()})"

    @property
    def display_name(self) -> str:
        return self.patient.name if self.patient else self.intake.get("name", "")
