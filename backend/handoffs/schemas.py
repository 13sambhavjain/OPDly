from datetime import datetime
from typing import Literal
from uuid import UUID

from ninja import Field, Schema

from billing.schemas import BillOut

SectionName = Literal[
    "patient", "details", "symptoms", "notes", "medicines", "precautions", "procedures", "tests"
]


class TaskOut(Schema):
    """A medicine to give, a procedure to do or a precaution to explain (requirements §6)."""

    # The row in the visit.
    uid: UUID
    kind: Literal["medicine", "procedure", "precaution"]
    name: str
    # Medicines: dose · how often · when · for how long.
    how: str
    note: str
    done: bool
    done_by: str
    done_at: datetime | None
    # It was marked done, then its row changed (e.g. a new dose), so it is to do again.
    changed_after_done: bool


class HandoffOut(Schema):
    id: int
    visit_id: int
    section: SectionName
    section_label: str
    # None: every nurse.
    to_user_id: int | None
    to_name: str
    message: str
    at_finish: bool
    created_by: str
    created_at: datetime
    done: bool
    done_by: str
    done_at: datetime | None
    # The rows of its section that are tasks. A whole patient has them all.
    tasks: list[TaskOut]


class HandoffListItem(HandoffOut):
    """A hand-off on the Tasks screen, with who the patient is."""

    visit_status: str
    token_number: int | None
    patient_name: str
    patient_age: str
    patient_gender: str
    clinic_patient_id: str
    # Addressed to the logged-in user by name (not to every nurse).
    for_me: bool
    # When the doctor sent the patient to the nurses: the bill, if the user may see costs.
    bill: BillOut | None
    # The doctor's choice of a printed copy for the patient, or empty (visits.schemas.CopyChoice).
    patient_copy: str


class HandoffIn(Schema):
    visit_id: int
    section: SectionName = "patient"
    # One staff member, or None for every nurse.
    to_user_id: int | None = None
    message: str = Field(default="", max_length=300)


class DoneIn(Schema):
    done: bool
