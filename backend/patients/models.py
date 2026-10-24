from django.contrib.postgres.indexes import GinIndex, OpClass
from django.db import models
from django.db.models.functions import Lower

from clinics.models import Clinic, ClinicScoped


class Gender(models.TextChoices):
    MALE = "male", "Male"
    FEMALE = "female", "Female"
    OTHER = "other", "Other"


class Patient(ClinicScoped):
    """One person known to the clinic. Records are never merged automatically (D-0002)."""

    # The clinic's own ID, printed on prescriptions. Never an Aadhaar number.
    clinic_patient_id = models.CharField(max_length=20)
    name = models.CharField(max_length=200)
    date_of_birth = models.DateField()
    dob_approximate = models.BooleanField(default=False)
    gender = models.CharField(max_length=10, choices=Gender.choices)
    place = models.CharField(max_length=200, blank=True)
    # Digits only: the last 10 digits of an Indian mobile number.
    phone = models.CharField(max_length=15, blank=True)
    abha_number = models.CharField("ABHA number", max_length=20, blank=True)
    # Values of clinic-defined fields (D-0001).
    extra = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["clinic", "clinic_patient_id"], name="unique_clinic_patient_id"
            ),
        ]
        indexes = [
            models.Index(fields=["clinic", "phone"]),
            GinIndex(OpClass(Lower("name"), name="gin_trgm_ops"), name="patient_name_trgm"),
        ]

    def __str__(self):
        return f"{self.name} ({self.clinic_patient_id})"


class PatientIdCounter(models.Model):
    """The last patient number given out in a clinic."""

    clinic = models.OneToOneField(Clinic, on_delete=models.CASCADE, primary_key=True)
    last_number = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.clinic}: {self.last_number}"
