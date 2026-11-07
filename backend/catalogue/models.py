from django.db import models
from django.db.models.functions import Lower

from clinics.models import ClinicScoped


class CatalogueItem(ClinicScoped):
    """Something on one of the clinic's lists that a visit picks and the bill charges for."""

    name = models.CharField(max_length=200)
    # Copied into the row's note in the visit, e.g. "Fasting for 8–10 hours".
    instructions = models.CharField(max_length=300, blank=True)
    # What the clinic charges, for the bill (requirements §7). Empty if it doesn't charge.
    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # An item no longer offered is turned off rather than deleted, so old visits keep it.
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ["name"]

    def __str__(self):
        return self.name


class LabTest(CatalogueItem):
    """A test on the clinic's list (requirements §5), such as a CBC or an X-ray.

    Named LabTest because pytest treats classes named Test… as tests.
    """

    class Meta(CatalogueItem.Meta):
        constraints = [
            models.UniqueConstraint("clinic", Lower("name"), name="unique_lab_test_name_per_clinic")
        ]


class Procedure(CatalogueItem):
    """A procedure on the clinic's list, such as a dressing or an injection (requirements §3, §7).

    Its instructions are for whoever does it, e.g. "Keep the dressing dry for 2 days".
    """

    class Meta(CatalogueItem.Meta):
        constraints = [
            models.UniqueConstraint(
                "clinic", Lower("name"), name="unique_procedure_name_per_clinic"
            )
        ]
