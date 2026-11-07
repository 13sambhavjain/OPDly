from django.db import models
from django.db.models.functions import Lower

from clinics.models import ClinicScoped


class LabTest(ClinicScoped):
    """A test on the clinic's list (requirements §5), such as a CBC or an X-ray.

    Named LabTest because pytest treats classes named Test… as tests.
    """

    name = models.CharField(max_length=200)
    # Copied into the test's note in the visit, e.g. "Fasting for 8–10 hours".
    instructions = models.CharField(max_length=300, blank=True)
    # What the clinic charges, for the bill (roadmap slice 5). Empty if it doesn't charge.
    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # A test no longer offered is turned off rather than deleted, so old visits keep it.
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint("clinic", Lower("name"), name="unique_lab_test_name_per_clinic")
        ]

    def __str__(self):
        return self.name
