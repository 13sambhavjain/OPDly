from datetime import date, datetime
from typing import Literal

from django.utils import timezone
from ninja import Field, Schema
from pydantic import field_validator, model_validator

from clinics.fields import FieldValue, pregnancy_from_lmp
from clinics.models import Clinic

from .models import FamilyHistory, Patient, PatientCondition
from .services import age_display, normalize_phone

GenderName = Literal["male", "female", "other"]
RelationName = Literal[
    "mother", "father", "sister", "brother", "daughter", "son", "grandparent", "other"
]


class PatientDetailsIn(Schema):
    """A patient's own details, as typed on the QR form or corrected by staff."""

    name: str = Field(min_length=1, max_length=200)
    date_of_birth: date
    dob_approximate: bool = False
    gender: GenderName
    place: str = Field(default="", max_length=200)
    phone: str = Field(default="", max_length=20)

    @field_validator("name", "place")
    @classmethod
    def strip(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, value: str) -> str:
        digits = normalize_phone(value)
        if digits and len(digits) != 10:
            raise ValueError("Enter a 10-digit mobile number.")
        return digits

    @model_validator(mode="after")
    def plausible_birth_date(self):
        today = timezone.localdate()
        if self.date_of_birth > today:
            raise ValueError("Date of birth can't be in the future.")
        if today.year - self.date_of_birth.year > 120:
            raise ValueError("Check the date of birth.")
        if not self.name:
            raise ValueError("Name is required.")
        return self


class PatientOut(Schema):
    id: int
    clinic_patient_id: str
    name: str
    date_of_birth: date
    dob_approximate: bool
    age: str
    gender: str
    place: str
    phone: str


def patient_out(patient: Patient, today: date) -> PatientOut:
    return PatientOut(
        id=patient.pk,
        clinic_patient_id=patient.clinic_patient_id,
        name=patient.name,
        date_of_birth=patient.date_of_birth,
        dob_approximate=patient.dob_approximate,
        age=age_display(patient.date_of_birth, today, patient.dob_approximate),
        gender=patient.gender,
        place=patient.place,
        phone=patient.phone,
    )


class PregnancyOut(Schema):
    lmp: date
    weeks: int
    days: int
    due_date: date
    # Empty, or a reason to check the LMP.
    warning: str


class ConditionOut(Schema):
    id: int
    key: str
    label: str
    values: dict[str, FieldValue]
    note: str
    ended_on: date | None
    highlight: bool
    recorded_at: datetime
    recorded_by: str
    # Set while a condition with a pregnancy calculation is ongoing and has an LMP.
    pregnancy: PregnancyOut | None


class FamilyHistoryOut(Schema):
    id: int
    condition: str
    relation: RelationName
    relation_label: str
    note: str
    recorded_at: datetime
    recorded_by: str


class PatientRecordOut(PatientOut):
    """A patient as the visit screen shows them: details, fields and history."""

    extra: dict[str, FieldValue]
    # Ongoing conditions first, then ended ones.
    conditions: list[ConditionOut]
    family_history: list[FamilyHistoryOut]


class PatientExtraIn(Schema):
    extra: dict[str, FieldValue]


class ConditionIn(Schema):
    # A key from the clinic's list, or empty with a label for a condition typed by hand.
    key: str = Field(default="", max_length=40)
    label: str = Field(default="", max_length=100)
    values: dict[str, FieldValue] = Field(default_factory=dict)
    note: str = Field(default="", max_length=300)


class ConditionUpdateIn(Schema):
    values: dict[str, FieldValue] = Field(default_factory=dict)
    note: str = Field(default="", max_length=300)
    ended_on: date | None = None


class FamilyHistoryIn(Schema):
    condition: str = Field(min_length=1, max_length=100)
    relation: RelationName
    note: str = Field(default="", max_length=300)


def condition_out(entry: PatientCondition, clinic: Clinic, on: date) -> ConditionOut:
    """A condition as it stood on the date `on`: today, or a past visit's date.

    A condition that ended after that date was still ongoing then, so it has
    no end date there, and its pregnancy weeks are counted to that date.
    """
    ended_on = entry.ended_on if entry.ended_on and entry.ended_on <= on else None
    definition = clinic.get_settings().lists.condition(entry.key)
    pregnancy = None
    if definition and ended_on is None:
        field = next((f for f in definition.fields if f.calculation == "pregnancy"), None)
        lmp = entry.values.get(field.key) if field else None
        if lmp:
            found = pregnancy_from_lmp(date.fromisoformat(lmp), on)
            pregnancy = PregnancyOut(**vars(found))
    return ConditionOut(
        id=entry.pk,
        key=entry.key,
        # A condition from the list shows the list's current name (D-0009).
        label=definition.label if definition else entry.label,
        values=entry.values,
        note=entry.note,
        ended_on=ended_on,
        highlight=bool(definition and definition.highlight),
        recorded_at=entry.recorded_at,
        recorded_by=entry.recorded_by.display_name,
        pregnancy=pregnancy,
    )


def family_history_out(entry: FamilyHistory) -> FamilyHistoryOut:
    return FamilyHistoryOut(
        id=entry.pk,
        condition=entry.condition,
        relation=entry.relation,
        relation_label=entry.get_relation_display(),
        note=entry.note,
        recorded_at=entry.recorded_at,
        recorded_by=entry.recorded_by.display_name,
    )


def _ongoing_first(conditions: list[ConditionOut]) -> list[ConditionOut]:
    """Ongoing conditions in the order recorded, then ended ones, latest ended first."""
    ongoing = [c for c in conditions if c.ended_on is None]
    ended = sorted((c for c in conditions if c.ended_on), key=lambda c: c.ended_on, reverse=True)
    return ongoing + ended


class PatientHistory:
    """A patient's special conditions and family history, loaded once.

    The history is stored only on the patient. `on(date)` gives it as it stood
    on that date, which is how a past visit shows it (D-0011).
    """

    def __init__(self, patient: Patient, clinic: Clinic):
        self.clinic = clinic
        self.conditions = list(
            PatientCondition.objects.filter(clinic=clinic, patient=patient)
            .select_related("recorded_by")
            .order_by("recorded_at")
        )
        self.family = list(
            FamilyHistory.objects.filter(clinic=clinic, patient=patient)
            .select_related("recorded_by")
            .order_by("recorded_at")
        )

    def _recorded_by(self, entry, on: date) -> bool:
        return self.clinic.local_date(entry.recorded_at) <= on

    def on(self, on: date) -> tuple[list[ConditionOut], list[FamilyHistoryOut]]:
        """Conditions recorded by that date and not ended before it, and family history
        recorded by that date."""
        conditions = [
            condition_out(c, self.clinic, on)
            for c in self.conditions
            if self._recorded_by(c, on) and not (c.ended_on and c.ended_on < on)
        ]
        family = [family_history_out(f) for f in self.family if self._recorded_by(f, on)]
        return _ongoing_first(conditions), family


def patient_record_out(patient: Patient, clinic: Clinic) -> PatientRecordOut:
    """The patient's current record: everything in their history, ended conditions included."""
    today = clinic.local_now().date()
    history = PatientHistory(patient, clinic)
    conditions = [condition_out(c, clinic, today) for c in history.conditions]
    return PatientRecordOut(
        **patient_out(patient, today).model_dump(),
        extra=patient.extra,
        conditions=_ongoing_first(conditions),
        family_history=[family_history_out(f) for f in history.family],
    )
