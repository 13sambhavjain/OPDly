from django.conf import settings
from django.db import models

from clinics.models import ClinicScoped


class Bill(ClinicScoped):
    """What a visit costs, and whether it was paid (requirements §7).

    The lines are worked out from the visit's medicines, procedures and tests
    each time (billing.services), so a visit without a row here simply has the
    calculated total. A row appears once someone changes, locks or collects it,
    or when the visit is finished.
    """

    visit = models.OneToOneField("visits.Visit", on_delete=models.CASCADE, related_name="bill")
    # The total in place of the calculated one. Empty: the total follows the
    # lines. It is also filled when the total is locked or the cash collected,
    # so the amount agreed on doesn't move when a row changes afterwards.
    amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # Who typed the total. Empty when nobody did (it follows the lines, or was
    # only fixed by locking or collecting).
    amount_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    # A locked total can be changed only by a doctor.
    locked_at = models.DateTimeField(null=True, blank=True)
    locked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    collected_at = models.DateTimeField(null=True, blank=True)
    collected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    # Set when the visit is first finished, together with the consultation fee
    # as it was then. Row prices are copied onto the visit's orders at the same time.
    prices_fixed_at = models.DateTimeField(null=True, blank=True)
    consultation_fee = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Bill for {self.visit}"
