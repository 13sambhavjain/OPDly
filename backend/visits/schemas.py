from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from ninja import Field, Schema
from pydantic import BeforeValidator

from accounts.permissions import AllowedOut
from billing.schemas import BillOut
from clinics.fields import FieldValue
from handoffs.schemas import HandoffOut
from patients.schemas import ConditionOut, FamilyHistoryOut, PatientRecordOut

NOTE_MAX = 5000


def _squash(value):
    return " ".join(value.split()) if isinstance(value, str) else value


# One line of text with extra spaces removed, before its length is checked.
Line = Annotated[str, BeforeValidator(_squash)]


class SymptomItem(Schema):
    uid: UUID
    name: Line = Field(min_length=1, max_length=100)
    duration: Line = Field(default="", max_length=50)


class OrderRow(Schema):
    """A precaution or procedure, as a prescription set keeps it."""

    name: Line = Field(min_length=1, max_length=200)
    note: Line = Field(default="", max_length=300)


class MedicineRow(OrderRow):
    # The medicine on the clinic's list, or None for one typed by hand.
    drug_id: int | None = None
    dose: Line = Field(default="", max_length=100)
    frequency: Line = Field(default="", max_length=100)
    timing: Line = Field(default="", max_length=100)
    duration: Line = Field(default="", max_length=100)


class TestRow(OrderRow):
    # The test on the clinic's list, or None for one typed by hand.
    lab_test_id: int | None = None


class ProcedureRow(OrderRow):
    # The procedure on the clinic's list, or None for one typed by hand.
    procedure_id: int | None = None


# In a visit, each row also carries an ID made by the web app when the row is
# added. It stays the same across saves (D-0009).
class OrderItem(OrderRow):
    uid: UUID


class MedicineItem(MedicineRow):
    uid: UUID


class TestItem(TestRow):
    uid: UUID


class ProcedureItem(ProcedureRow):
    uid: UUID


class VisitContent(Schema):
    """Everything the doctor writes in a visit, saved as a whole."""

    extra: dict[str, FieldValue] = Field(default_factory=dict)
    symptoms: list[SymptomItem] = Field(default_factory=list, max_length=50)
    symptoms_note: str = Field(default="", max_length=NOTE_MAX)
    # The "analysis and notes" section.
    notes: str = Field(default="", max_length=NOTE_MAX)
    medicines: list[MedicineItem] = Field(default_factory=list, max_length=50)
    medicines_note: str = Field(default="", max_length=NOTE_MAX)
    precautions: list[OrderItem] = Field(default_factory=list, max_length=50)
    precautions_note: str = Field(default="", max_length=NOTE_MAX)
    procedures: list[ProcedureItem] = Field(default_factory=list, max_length=50)
    procedures_note: str = Field(default="", max_length=NOTE_MAX)
    tests: list[TestItem] = Field(default_factory=list, max_length=50)
    tests_note: str = Field(default="", max_length=NOTE_MAX)


class VisitIn(VisitContent):
    # The version this edit started from (see Visit.version).
    version: int


class StartVisitIn(Schema):
    token_id: int


class DoseSuggestionsIn(Schema):
    drug_ids: list[int] = Field(max_length=50)
    # The visit fields as they are on screen, which may not be saved yet.
    extra: dict[str, FieldValue] = Field(default_factory=dict)


class TestResultOut(Schema):
    # The test's row in the visit.
    uid: UUID
    text: str
    recorded_by: str
    recorded_at: datetime


class TestResultIn(Schema):
    # Empty removes the result.
    text: str = Field(default="", max_length=2000)


# Whether the patient gets a printed copy, and which earlier visits go with it
# (requirements §8): none, this visit only, or with the last, the last 3 or every
# earlier visit.
CopyChoice = Literal["none", "this", "last", "last_3", "all"]


class FinishIn(Schema):
    """Where the patient goes next (requirements §6), and whether they get a printed
    copy (§8). The doctor chooses each time."""

    handoff: Literal["nurses", "patient"] = "patient"
    # With "nurses": one staff member, or None for every nurse.
    to_user_id: int | None = None
    message: Line = Field(default="", max_length=300)
    # None: not chosen (a client that doesn't ask).
    patient_copy: CopyChoice | None = None


class TaskIn(Schema):
    done: bool


class PastVisitOut(Schema):
    id: int
    started_at: datetime
    status: str
    doctor_name: str
    content: VisitContent
    test_results: list[TestResultOut]
    # The patient's history as it stood on the visit's date (D-0011).
    conditions: list[ConditionOut]
    family_history: list[FamilyHistoryOut]


class VisitOut(Schema):
    id: int
    status: str
    started_at: datetime
    # When the doctor last finished it. Set on an in-progress visit that was reopened.
    completed_at: datetime | None
    # Where the doctor sent the patient on finishing: "nurses", "patient", or empty.
    handoff: str
    # The doctor's choice on finishing (a CopyChoice), or empty while in progress.
    patient_copy: str
    # A doctor can reopen a visit finished today, e.g. when the patient comes
    # back with a report.
    can_reopen: bool
    version: int
    # What the logged-in user may do here (D-0010).
    allowed: AllowedOut
    token_number: int | None
    patient: PatientRecordOut
    content: VisitContent
    # Results typed in for the visit's tests. They are kept apart from the
    # content, so they can be added after the visit is finished.
    test_results: list[TestResultOut]
    # The bill (requirements §7), or None when the user may not see costs.
    bill: BillOut | None
    # Who the patient, or a section of the visit, was passed to.
    handoffs: list[HandoffOut]
    past_visits: list[PastVisitOut]
