from django.conf import settings
from django.db import models

from clinics.models import ClinicScoped


class Handoff(ClinicScoped):
    """A patient, or one section of their visit, passed to staff for attention (D-0014).

    The doctor makes one on finishing a visit when the patient goes to the
    nurses (requirements §6). Anyone on staff can make one at any time, for
    example a doctor asking a nurse to do a dressing, or a nurse asking the
    doctor to look at a BP. It shows on the recipient's Tasks screen until
    marked done. It gives no extra permission: who may write in the visit is
    still the clinic's setting (D-0010).
    """

    class Section(models.TextChoices):
        PATIENT = "patient", "The patient"
        DETAILS = "details", "Visit details"
        SYMPTOMS = "symptoms", "Symptoms"
        NOTES = "notes", "Analysis and notes"
        MEDICINES = "medicines", "Medicines"
        PRECAUTIONS = "precautions", "Precautions"
        PROCEDURES = "procedures", "Procedures"
        TESTS = "tests", "Tests"

    visit = models.ForeignKey("visits.Visit", on_delete=models.CASCADE, related_name="handoffs")
    section = models.CharField(max_length=16, choices=Section.choices, default=Section.PATIENT)
    # One staff member, or empty for every nurse.
    to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    message = models.CharField(max_length=300, blank=True)
    # Made by finishing the visit, when the doctor sent the patient to the nurses.
    at_finish = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    done_at = models.DateTimeField(null=True, blank=True)
    done_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["clinic", "done_at"])]

    def __str__(self):
        return f"{self.get_section_display()} of {self.visit}"
