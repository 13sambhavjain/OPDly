from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils.crypto import salted_hmac

from clinics.models import Clinic


class Role(models.IntegerChoices):
    """patient < nurse < doctor: a higher role can do everything a lower one can."""

    PATIENT = 1, "Patient"
    NURSE = 2, "Nurse"
    DOCTOR = 3, "Doctor"


class User(AbstractUser):
    """A staff login. Patients don't have logins in version 1 (D-0003).

    A shared device uses one common nurse account.
    """

    clinic = models.ForeignKey(
        Clinic,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
        help_text="Empty only for system administrators who don't work in a clinic.",
    )
    role = models.PositiveSmallIntegerField(choices=Role.choices, default=Role.NURSE)
    # A doctor's details on prescriptions and receipts (requirements §8). The
    # doctor fills them in on the Settings screen.
    print_name = models.CharField(
        max_length=100,
        blank=True,
        help_text='As printed, e.g. "Dr. R. K. Jain". Empty: "Dr." and the name.',
    )
    qualifications = models.CharField(
        max_length=150, blank=True, help_text='e.g. "MBBS, MD (Medicine)"'
    )
    registration_number = models.CharField(
        max_length=60,
        blank=True,
        help_text='The council and number, e.g. "RMC 12345". Required on prescriptions by law.',
    )
    # The doctor chooses whether it is printed. The law requires it, so it is by default.
    print_registration = models.BooleanField(default=True)
    # Raised by "log out other devices": every session made before the change
    # stops matching the user's session hash and is logged out.
    session_epoch = models.PositiveIntegerField(default=0, editable=False)

    @property
    def display_name(self) -> str:
        return self.get_full_name() or self.username

    @property
    def name_on_prints(self) -> str:
        return self.print_name or f"Dr. {self.display_name}"

    def has_role(self, role: Role) -> bool:
        return self.is_active and self.role >= role

    def _session_hash(self, secret=None) -> str:
        return salted_hmac(
            "accounts.User.session_hash",
            f"{self.password}:{self.session_epoch}",
            secret=secret,
            algorithm="sha256",
        ).hexdigest()

    def get_session_auth_hash(self):
        return self._session_hash()

    def get_session_auth_fallback_hash(self):
        from django.conf import settings

        for fallback_secret in settings.SECRET_KEY_FALLBACKS:
            yield self._session_hash(secret=fallback_secret)
