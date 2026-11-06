from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from pydantic import ValidationError as PydanticValidationError

from .settings_schema import ClinicSettings


class Clinic(models.Model):
    """The organisation at the top of the place hierarchy, and the owner of every record.

    Every other table carries a clinic ID (D-0005). Version 1 runs one clinic.
    """

    name = models.CharField(max_length=200)
    slug = models.SlugField(
        unique=True, help_text="Used in the public join link, e.g. /join/<slug>"
    )
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")
    settings = models.JSONField(
        default=dict,
        blank=True,
        help_text="Overrides on top of the default clinic settings. Missing keys use the default.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    def local_now(self) -> datetime:
        return timezone.now().astimezone(ZoneInfo(self.timezone))

    def local_date(self, moment: datetime) -> date:
        """The clinic's calendar date at that moment."""
        return moment.astimezone(ZoneInfo(self.timezone)).date()

    def get_settings(self) -> ClinicSettings:
        return ClinicSettings.model_validate(self.settings)

    def clean(self):
        try:
            self.get_settings()
        except PydanticValidationError as exc:
            raise ValidationError({"settings": str(exc)}) from exc


class ClinicScoped(models.Model):
    """Base for every table that holds clinic data."""

    clinic = models.ForeignKey(Clinic, on_delete=models.PROTECT, related_name="+")

    class Meta:
        abstract = True


class Facility(ClinicScoped):
    name = models.CharField(max_length=200)

    class Meta:
        verbose_name_plural = "facilities"

    def __str__(self):
        return self.name


class Department(ClinicScoped):
    facility = models.ForeignKey(Facility, on_delete=models.PROTECT, related_name="departments")
    name = models.CharField(max_length=200)

    def __str__(self):
        return self.name


class Location(ClinicScoped):
    class Kind(models.TextChoices):
        ROOM = "room", "Room"
        NURSING_STATION = "nursing_station", "Nursing station"
        LAB = "lab", "Lab"
        OTHER = "other", "Other"

    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="locations")
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=32, choices=Kind.choices, default=Kind.ROOM)

    def __str__(self):
        return self.name
