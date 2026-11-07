from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

from clinics.models import ClinicScoped


class PrescriptionSet(ClinicScoped):
    """A set of medicines, precautions, procedures and tests added to a visit together.

    The doctor's own sets (requirements §3), suggested when a visit's symptoms
    match the set's tags. Applying one adds the rows the visit doesn't have
    yet; everything stays editable (D-0013).
    """

    name = models.CharField(max_length=100)
    # Symptom names, e.g. ["Fever", "Body ache"], compared without case.
    tags = models.JSONField(default=list, blank=True)
    # Rows as a visit keeps them, without their IDs (visits.schemas.MedicineRow,
    # OrderRow, TestRow).
    medicines = models.JSONField(default=list, blank=True)
    precautions = models.JSONField(default=list, blank=True)
    procedures = models.JSONField(default=list, blank=True)
    tests = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint("clinic", Lower("name"), name="unique_set_name_per_clinic")
        ]

    def __str__(self):
        return self.name
