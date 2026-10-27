from django.conf import settings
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


class Relation(models.TextChoices):
    MOTHER = "mother", "Mother"
    FATHER = "father", "Father"
    SISTER = "sister", "Sister"
    BROTHER = "brother", "Brother"
    DAUGHTER = "daughter", "Daughter"
    SON = "son", "Son"
    GRANDPARENT = "grandparent", "Grandparent"
    OTHER = "other", "Other relative"


class HistoryEntry(ClinicScoped):
    """Base for entries in a patient's history.

    An entry made by mistake is marked removed rather than deleted, so the
    record shows what was there.
    """

    patient = models.ForeignKey(Patient, on_delete=models.PROTECT, related_name="+")
    note = models.CharField(max_length=300, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True


class PatientCondition(HistoryEntry):
    """A special condition, such as pregnancy or a drug allergy."""

    # The key on the clinic's condition list, or empty for one typed by hand.
    key = models.CharField(max_length=40, blank=True)
    # Copied from the list when recorded, so the entry keeps its meaning if the
    # clinic renames or removes the condition later.
    label = models.CharField(max_length=100)
    # Values of the condition's own fields, e.g. the LMP for a pregnancy.
    values = models.JSONField(default=dict, blank=True)
    ended_on = models.DateField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["patient", "recorded_at"])]

    def __str__(self):
        return f"{self.patient}: {self.label}"


class FamilyHistory(HistoryEntry):
    """A condition in one of the patient's relatives."""

    condition = models.CharField(max_length=100)
    relation = models.CharField(max_length=20, choices=Relation.choices)

    class Meta:
        verbose_name_plural = "family history"
        indexes = [models.Index(fields=["patient", "recorded_at"])]

    def __str__(self):
        return f"{self.patient}: {self.condition} ({self.get_relation_display()})"
