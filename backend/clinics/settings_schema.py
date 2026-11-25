"""The shape of clinic settings, with OPDly's defaults.

A clinic stores only the values it changes (Clinic.settings). Anything it
leaves out falls back to the defaults below, so new settings can be added
without a data migration.
"""

from datetime import time
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from .units import convertible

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
    add_scans: RoleName = Field(
        default="nurse", description="Add scans to a patient's record, and change their details"
    )


FieldType = Literal["number", "text", "date", "choice", "yes_no"]


def _check_range(low: float | None, high: float | None, where: str):
    if low is not None and high is not None and low > high:
        raise ValueError(f"{where}: min_value is above max_value")


class UnitDef(BaseModel):
    """A unit a number can be recorded in, with the range allowed in that unit."""

    unit: str = Field(min_length=1, max_length=20)
    min_value: float | None = None
    max_value: float | None = None

    @model_validator(mode="after")
    def valid(self):
        _check_range(self.min_value, self.max_value, f"unit {self.unit!r}")
        return self


class FieldDef(BaseModel):
    """A clinic-defined field (D-0001).

    Values are stored under the key, so a key never changes once values exist.
    To retire a field, remove it: values already stored are kept.
    """

    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=40)
    label: str = Field(min_length=1, max_length=60)
    type: FieldType = "text"
    # A number field: the units a value can be recorded in, each with its own
    # range. The first is the default. A value is stored with its unit, so
    # changing the default later doesn't change old values (D-0009).
    # Any other field: at most one, shown beside the box (e.g. mmHg for BP).
    units: list[UnitDef] = Field(default_factory=list)
    options: list[str] = Field(default_factory=list)
    # Must be filled in before the visit is finished.
    required: bool = False
    # The range of a number field without units.
    min_value: float | None = None
    max_value: float | None = None
    # A built-in calculation shown with a date. New calculations need a code change.
    calculation: Literal["pregnancy"] | None = None
    # Printed on the patient's copy (requirements §8). The full record prints every field.
    on_patient_copy: bool = True

    @model_validator(mode="after")
    def consistent(self):
        where = f"field {self.key!r}"
        if self.type == "choice" and not self.options:
            raise ValueError(f"{where}: a choice field needs options")
        has_range = self.min_value is not None or self.max_value is not None
        if self.type != "number":
            if has_range or any(
                u.min_value is not None or u.max_value is not None for u in self.units
            ):
                raise ValueError(f"{where}: only number fields have a range")
            if len(self.units) > 1:
                raise ValueError(f"{where}: only number fields can have several units")
        elif self.units:
            if has_range:
                raise ValueError(f"{where}: put the range on each unit")
            names = [u.unit for u in self.units]
            if len(names) != len(set(names)):
                raise ValueError(f"{where}: a unit is listed twice")
            if not all(convertible(names[0], name) for name in names):
                raise ValueError(f"{where}: OPDly can't convert between {', '.join(names)}")
        _check_range(self.min_value, self.max_value, where)
        if self.calculation and self.type != "date":
            raise ValueError(f"{where}: the pregnancy calculation needs a date field")
        return self

    def unit_def(self, unit: str) -> UnitDef | None:
        return next((u for u in self.units if u.unit == unit), None)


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
            key="weight",
            label="Weight",
            type="number",
            units=[UnitDef(unit="kg", min_value=0.3, max_value=300)],
        ),
        FieldDef(
            key="temperature",
            label="Temperature",
            type="number",
            units=[
                UnitDef(unit="°C", min_value=32, max_value=43),
                UnitDef(unit="°F", min_value=90, max_value=110),
            ],
        ),
        FieldDef(
            key="pulse",
            label="Pulse",
            type="number",
            units=[UnitDef(unit="/min", min_value=20, max_value=250)],
        ),
        FieldDef(key="bp", label="BP", type="text", units=[UnitDef(unit="mmHg")]),
        FieldDef(
            key="spo2",
            label="SpO2",
            type="number",
            units=[UnitDef(unit="%", min_value=50, max_value=100)],
        ),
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
    """A special condition on the clinic's list, with any fields of its own.

    Patients' conditions point at it by key and show its current label, so
    renaming the label is only for fixing its wording. A new meaning needs a
    new key (D-0009).
    """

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


class SamplePatient(BaseModel):
    """A made-up patient that dose rules are tried on before they go live (D-0001)."""

    label: str = Field(min_length=1, max_length=60)
    age_years: int = Field(ge=0, le=120)
    # Months on top of the years, for babies.
    age_months: int = Field(default=0, ge=0, le=11)
    gender: Literal["male", "female", "other"]
    # Left out to show what a rule does when the weight isn't recorded.
    weight_kg: float | None = Field(default=None, gt=0, le=300)
    # Keys of special conditions on the clinic's list, e.g. pregnancy.
    conditions: list[str] = Field(default_factory=list)


def _default_sample_patients() -> list[SamplePatient]:
    return [
        SamplePatient(label="Baby", age_years=0, age_months=6, gender="female", weight_kg=7),
        SamplePatient(label="Small child", age_years=3, gender="male", weight_kg=14),
        SamplePatient(label="Child", age_years=8, gender="female", weight_kg=25),
        SamplePatient(label="Child, weight not recorded", age_years=5, gender="male"),
        SamplePatient(label="Adult", age_years=35, gender="male", weight_kg=70),
        SamplePatient(
            label="Pregnant woman",
            age_years=27,
            gender="female",
            weight_kg=58,
            conditions=["pregnancy"],
        ),
        SamplePatient(
            label="Older adult with kidney disease",
            age_years=70,
            gender="male",
            weight_kg=60,
            conditions=["kidney_disease"],
        ),
    ]


class MedicineSettings(BaseModel):
    # Warn when a medicine on the clinic's list has the ingredients of a
    # banned fixed-dose combination. The warning never blocks.
    banned_combination_warning: bool = True
    sample_patients: list[SamplePatient] = Field(default_factory=_default_sample_patients)


class BillingSettings(BaseModel):
    """What the bill adds up, and who sees it (requirements §7)."""

    # Nurses see the bill, change a total the doctor hasn't locked, and mark
    # the cash collected. Off: only doctors see what a visit costs.
    nurses_see_cost: bool = True
    # Added to every visit's bill. Empty: the clinic charges no consultation fee.
    consultation_fee: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)


class PatientCopySettings(BaseModel):
    """The parts of a visit printed on the patient's copy (requirements §8).

    The full record, printed for the clinic, has every part. Each description
    is the label the settings screen shows.
    """

    visit_fields: bool = Field(default=True, description="Visit details, such as weight and BP")
    patient_fields: bool = Field(default=True, description="Patient fields, such as blood group")
    conditions: bool = Field(default=True, description="Special conditions, such as allergies")
    family_history: bool = Field(default=False, description="Family history")
    symptoms: bool = Field(default=True, description="Symptoms")
    notes: bool = Field(default=False, description="Analysis and notes")
    medicines: bool = Field(default=True, description="Medicines")
    precautions: bool = Field(default=True, description="Precautions")
    procedures: bool = Field(default=True, description="Procedures")
    tests: bool = Field(default=True, description="Tests")
    test_results: bool = Field(default=True, description="Test results")
    section_notes: bool = Field(default=True, description="The note under each section")


CopyPart = Literal[
    "visit_fields",
    "patient_fields",
    "conditions",
    "family_history",
    "symptoms",
    "notes",
    "medicines",
    "precautions",
    "procedures",
    "tests",
    "test_results",
    "section_notes",
]
COPY_PARTS: tuple[CopyPart, ...] = tuple(PatientCopySettings.model_fields)  # type: ignore[assignment]


class PrintSettings(BaseModel):
    """The clinic's printed prescriptions and receipts (requirements §8)."""

    # Under the clinic's name at the top of each print, e.g. the address and phone.
    header_lines: list[str] = Field(default_factory=list, max_length=4)
    # At the end of each print, e.g. "Bring this slip to your next visit."
    footer: str = Field(default="", max_length=300)
    patient_copy: PatientCopySettings = Field(default_factory=PatientCopySettings)

    @model_validator(mode="after")
    def tidy(self):
        self.header_lines = [line.strip()[:120] for line in self.header_lines if line.strip()]
        self.footer = self.footer.strip()
        return self


class AssistSettings(BaseModel):
    """Automatic help, each kind switched off by itself (principle 2, D-0017).

    What it produces is only ever a suggestion (D-0004). Each description is
    the label the settings screen shows.
    """

    read_scans: bool = Field(
        default=True, description="Read scans automatically and suggest what they say"
    )
    fill_from_text: bool = Field(
        default=True, description="Fill from text: turn dictated or typed text into suggestions"
    )


AssistSwitch = Literal["read_scans", "fill_from_text"]
ASSIST_SWITCHES: tuple[AssistSwitch, ...] = tuple(AssistSettings.model_fields)  # type: ignore[assignment]


class ClinicSettings(BaseModel):
    queue: QueueSettings = Field(default_factory=QueueSettings)
    patient_form: PatientFormSettings = Field(default_factory=PatientFormSettings)
    permissions: PermissionSettings = Field(default_factory=PermissionSettings)
    patient_id_prefix: str = Field(default="P", max_length=6)
    # A list given here replaces the default list as a whole.
    extra_fields: ExtraFieldSettings = Field(default_factory=ExtraFieldSettings)
    lists: ListSettings = Field(default_factory=ListSettings)
    medicines: MedicineSettings = Field(default_factory=MedicineSettings)
    billing: BillingSettings = Field(default_factory=BillingSettings)
    printing: PrintSettings = Field(default_factory=PrintSettings)
    assist: AssistSettings = Field(default_factory=AssistSettings)
