"""The shape of clinic settings, with OPDly's defaults.

A clinic stores only the values it changes (Clinic.settings). Anything it
leaves out falls back to the defaults below, so new settings can be added
without a data migration.
"""

from datetime import time
from typing import Literal

from pydantic import BaseModel, Field, model_validator

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


class OpdWindow(BaseModel):
    start: time
    end: time

    @model_validator(mode="after")
    def end_after_start(self):
        if self.end <= self.start:
            raise ValueError("an OPD window must end after it starts")
        return self


def _default_opd_hours() -> dict[str, list[OpdWindow]]:
    morning = OpdWindow(start=time(9, 0), end=time(13, 0))
    evening = OpdWindow(start=time(17, 0), end=time(20, 0))
    hours = {day: [morning, evening] for day in WEEKDAYS[:6]}
    hours["sun"] = []
    return hours


class QueueSettings(BaseModel):
    opd_hours: dict[str, list[OpdWindow]] = Field(default_factory=_default_opd_hours)
    # Token numbers restart at midnight, and also at each of these times.
    reset_times: list[time] = Field(default_factory=list)
    # Patients can only join through the QR form during OPD hours. Staff can
    # always add walk-ins unless this is turned on.
    walk_ins_only_in_opd_hours: bool = False
    # Patients get a live status page after joining.
    patient_status_page: bool = True

    @model_validator(mode="after")
    def known_weekdays(self):
        unknown = set(self.opd_hours) - set(WEEKDAYS)
        if unknown:
            raise ValueError(f"unknown weekdays in opd_hours: {sorted(unknown)}")
        return self


class PatientFormSettings(BaseModel):
    phone_required: bool = False


RoleName = Literal["nurse", "doctor"]


class PermissionSettings(BaseModel):
    """The lowest role allowed to do each action (D-0008, D-0010). Higher roles always can.

    Each description is the label the settings screen shows.
    """

    call_patient: RoleName = Field(default="doctor", description="Call a patient")
    start_visit: RoleName = Field(default="doctor", description="Start a visit")
    open_close_joining: RoleName = Field(
        default="nurse", description="Open or close QR joining for the day"
    )
    write_visit: RoleName = Field(
        default="doctor", description="Write in a visit: its sections and visit fields"
    )
    write_history: RoleName = Field(
        default="doctor", description="Change special conditions and family history"
    )
    edit_patient: RoleName = Field(
        default="nurse",
        description="Correct a patient's details (name, date of birth, phone…) and patient fields",
    )


FieldType = Literal["number", "text", "date", "choice", "yes_no"]


class FieldDef(BaseModel):
    """A clinic-defined field (D-0001).

    Values are stored under the key, so a key never changes once values exist.
    To retire a field, remove it: values already stored are kept.
    """

    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=40)
    label: str = Field(min_length=1, max_length=60)
    type: FieldType = "text"
    unit: str = Field(default="", max_length=20)
    options: list[str] = Field(default_factory=list)
    # Must be filled in before the visit is finished.
    required: bool = False
    min_value: float | None = None
    max_value: float | None = None
    # A built-in calculation shown with a date. New calculations need a code change.
    calculation: Literal["pregnancy"] | None = None

    @model_validator(mode="after")
    def consistent(self):
        if self.type == "choice" and not self.options:
            raise ValueError(f"field {self.key!r}: a choice field needs options")
        if self.type != "number" and (self.min_value is not None or self.max_value is not None):
            raise ValueError(f"field {self.key!r}: only number fields have a range")
        if (
            self.min_value is not None
            and self.max_value is not None
            and self.min_value > self.max_value
        ):
            raise ValueError(f"field {self.key!r}: min_value is above max_value")
        if self.calculation and self.type != "date":
            raise ValueError(f"field {self.key!r}: the pregnancy calculation needs a date field")
        return self


def _unique_keys(items: list, what: str):
    keys = [item.key for item in items]
    duplicates = sorted({key for key in keys if keys.count(key) > 1})
    if duplicates:
        raise ValueError(f"duplicate {what} keys: {duplicates}")


def _no_calculations(fields: list[FieldDef], where: str):
    if any(f.calculation for f in fields):
        raise ValueError(f"{where}: calculations belong on a condition's fields")


def _default_patient_fields() -> list[FieldDef]:
    groups = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
    return [FieldDef(key="blood_group", label="Blood group", type="choice", options=groups)]


def _default_visit_fields() -> list[FieldDef]:
    return [
        FieldDef(
            key="weight", label="Weight", type="number", unit="kg", min_value=0.3, max_value=300
        ),
        FieldDef(
            key="temperature",
            label="Temperature",
            type="number",
            unit="°F",
            min_value=90,
            max_value=110,
        ),
        FieldDef(
            key="pulse", label="Pulse", type="number", unit="/min", min_value=20, max_value=250
        ),
        FieldDef(key="bp", label="BP", type="text", unit="mmHg"),
        FieldDef(key="spo2", label="SpO2", type="number", unit="%", min_value=50, max_value=100),
    ]


class ExtraFieldSettings(BaseModel):
    """Fields stored on the patient's record, and fields recorded at each visit."""

    patient: list[FieldDef] = Field(default_factory=_default_patient_fields)
    visit: list[FieldDef] = Field(default_factory=_default_visit_fields)

    @model_validator(mode="after")
    def valid(self):
        _unique_keys(self.patient, "patient field")
        _unique_keys(self.visit, "visit field")
        _no_calculations(self.patient, "patient fields")
        _no_calculations(self.visit, "visit fields")
        return self


class ConditionDef(BaseModel):
    """A special condition on the clinic's list, with any fields of its own."""

    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=40)
    label: str = Field(min_length=1, max_length=60)
    fields: list[FieldDef] = Field(default_factory=list)
    # Shown in red next to the patient's name, e.g. allergies.
    highlight: bool = False

    @model_validator(mode="after")
    def valid(self):
        _unique_keys(self.fields, f"{self.key} field")
        if sum(1 for f in self.fields if f.calculation) > 1:
            raise ValueError(f"condition {self.key!r}: only one field can have a calculation")
        return self


def _default_conditions() -> list[ConditionDef]:
    plain = [
        ("diabetes", "Diabetes"),
        ("hypertension", "Hypertension"),
        ("asthma", "Asthma"),
        ("thyroid", "Thyroid disorder"),
        ("heart_disease", "Heart disease"),
        ("kidney_disease", "Kidney disease"),
        ("liver_disease", "Liver disease"),
        ("epilepsy", "Epilepsy"),
    ]
    return [
        ConditionDef(
            key="pregnancy",
            label="Pregnancy",
            highlight=True,
            fields=[
                FieldDef(key="lmp", label="Last period (LMP)", type="date", calculation="pregnancy")
            ],
        ),
        ConditionDef(key="breastfeeding", label="Breastfeeding", highlight=True),
        ConditionDef(
            key="drug_allergy",
            label="Drug allergy",
            highlight=True,
            fields=[FieldDef(key="allergic_to", label="Allergic to", required=True)],
        ),
        *(ConditionDef(key=key, label=label) for key, label in plain),
    ]


def _default_symptoms() -> list[str]:
    return [
        "Fever",
        "Cough",
        "Cold / runny nose",
        "Sore throat",
        "Headache",
        "Body ache",
        "Weakness",
        "Stomach pain",
        "Loose motions",
        "Vomiting",
        "Acidity",
        "Burning urination",
        "Rash / itching",
        "Joint pain",
        "Back pain",
        "Breathlessness",
        "Chest pain",
        "Dizziness",
    ]


def _default_family_conditions() -> list[str]:
    return [
        "Diabetes",
        "Hypertension",
        "Heart disease",
        "Stroke",
        "Asthma",
        "Thyroid disorder",
        "Kidney disease",
        "Cancer",
        "Tuberculosis",
        "Mental illness",
    ]


class ListSettings(BaseModel):
    """Short lists that the visit screen picks from. Typing something else always works."""

    conditions: list[ConditionDef] = Field(default_factory=_default_conditions)
    symptoms: list[str] = Field(default_factory=_default_symptoms)
    family_conditions: list[str] = Field(default_factory=_default_family_conditions)

    @model_validator(mode="after")
    def valid(self):
        _unique_keys(self.conditions, "condition")
        return self

    def condition(self, key: str) -> ConditionDef | None:
        return next((c for c in self.conditions if c.key == key), None) if key else None


class ClinicSettings(BaseModel):
    queue: QueueSettings = Field(default_factory=QueueSettings)
    patient_form: PatientFormSettings = Field(default_factory=PatientFormSettings)
    permissions: PermissionSettings = Field(default_factory=PermissionSettings)
    patient_id_prefix: str = Field(default="P", max_length=6)
    # A list given here replaces the default list as a whole.
    extra_fields: ExtraFieldSettings = Field(default_factory=ExtraFieldSettings)
    lists: ListSettings = Field(default_factory=ListSettings)
