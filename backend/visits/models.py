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
    # Free-text note for the whole visit. The structured sections arrive with
    # the visit screen.
    notes = models.TextField(blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["patient", "-started_at"])]

    def __str__(self):
        return f"{self.patient} · {self.started_at:%Y-%m-%d}"
