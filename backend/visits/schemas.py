from datetime import datetime
from typing import Annotated
from uuid import UUID

from ninja import Field, Schema
from pydantic import BeforeValidator

from accounts.permissions import AllowedOut
from clinics.fields import FieldValue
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


class OrderItem(Schema):
    """A precaution, procedure or test."""

    # Made by the web app when the row is added; it stays the same across saves.
    uid: UUID
    name: Line = Field(min_length=1, max_length=200)
    note: Line = Field(default="", max_length=300)


class MedicineItem(OrderItem):
    # The medicine on the clinic's list, or None for one typed by hand.
    drug_id: int | None = None
    dose: Line = Field(default="", max_length=100)
    frequency: Line = Field(default="", max_length=100)
    timing: Line = Field(default="", max_length=100)
    duration: Line = Field(default="", max_length=100)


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
    procedures: list[OrderItem] = Field(default_factory=list, max_length=50)
    procedures_note: str = Field(default="", max_length=NOTE_MAX)
    tests: list[OrderItem] = Field(default_factory=list, max_length=50)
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


class PastVisitOut(Schema):
    id: int
    started_at: datetime
    status: str
    doctor_name: str
    content: VisitContent
    # The patient's history as it stood on the visit's date (D-0011).
    conditions: list[ConditionOut]
    family_history: list[FamilyHistoryOut]


class VisitOut(Schema):
    id: int
    status: str
    started_at: datetime
    completed_at: datetime | None
    version: int
    # What the logged-in user may do here (D-0010).
    allowed: AllowedOut
    token_number: int | None
    patient: PatientRecordOut
    content: VisitContent
    past_visits: list[PastVisitOut]
