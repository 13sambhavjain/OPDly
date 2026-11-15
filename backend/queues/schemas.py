from datetime import date, datetime, time
from typing import Literal

from ninja import Field, Schema
from pydantic import field_validator, model_validator

from accounts.permissions import AllowedOut
from patients.schemas import PatientDetailsIn, PatientOut

TokenStatus = Literal[
    "waiting", "called", "in_visit", "done", "skipped", "missed", "cancelled", "expired"
]
TokenAction = Literal["call", "skip", "miss", "requeue", "cancel"]


class IntakeIn(PatientDetailsIn):
    """The patient details form, used by the QR form and for walk-ins."""

    visited_before: bool | None = None
    patient_id: str = Field(default="", max_length=20)

    @field_validator("patient_id")
    @classmethod
    def strip_id(cls, value: str) -> str:
        return " ".join(value.split())

    def to_intake(self, language: str = "") -> dict:
        data = self.model_dump(mode="json", include=set(IntakeIn.model_fields))
        if language:
            data["language"] = language
        return data


class JoinIn(IntakeIn):
    code: str = Field(min_length=1, max_length=8)
    device_key: str = Field(default="", max_length=64)
    language: Literal["en", "hi"] = "en"


class JoinOut(Schema):
    status_key: str
    number: int
    already_joined: bool


class OpdWindowOut(Schema):
    start: time
    end: time


class PublicClinicOut(Schema):
    name: str
    is_open: bool
    hours_today: list[OpdWindowOut]
    phone_required: bool


class PublicTokenOut(Schema):
    clinic_name: str
    clinic_slug: str
    number: int
    status: TokenStatus
    date: date
    ahead: int
    now_serving: list[int]
    # The doctor is done and sent the patient to the nurses, who haven't finished yet.
    go_to_nurse: bool


class TokenOut(Schema):
    id: int
    number: int
    status: TokenStatus
    source: Literal["qr", "staff"]
    match: Literal["pending", "linked", "new"]
    name: str
    age: str
    gender: str
    place: str
    visited_before: bool | None
    patient: PatientOut | None
    visit_id: int | None
    # Where the doctor sent the patient on finishing: "nurses", "patient", or empty.
    handoff: str
    created_at: datetime
    called_at: datetime | None


class QueueOut(Schema):
    id: int
    name: str


JoiningMode = Literal["auto", "open", "closed"]


class QueueTodayOut(Schema):
    queue: QueueOut
    date: date
    session_start: datetime
    join_code: str
    # Whether the QR form takes patients now, and why: the day's manual
    # setting, or (in auto) whether it is within OPD hours.
    is_open: bool
    joining: JoiningMode
    within_hours: bool
    allowed: AllowedOut
    tokens: list[TokenOut]


class JoiningIn(Schema):
    mode: JoiningMode


class CandidateOut(Schema):
    patient: PatientOut
    score: float
    reasons: list[str]


class TokenDetailOut(Schema):
    token: TokenOut
    intake: dict
    candidates: list[CandidateOut]


class WalkInIn(Schema):
    """Either an existing patient, or new details that staff then match."""

    patient_id: int | None = None
    intake: IntakeIn | None = None

    @model_validator(mode="after")
    def one_of(self):
        if (self.patient_id is None) == (self.intake is None):
            raise ValueError("Send either patient_id or intake.")
        return self


class LinkIn(Schema):
    patient_id: int


class DisplayOut(Schema):
    clinic_name: str
    clinic_slug: str
    queue_id: int
    join_code: str
    date: date
    is_open: bool
    now_calling: list[int]
    waiting: int
