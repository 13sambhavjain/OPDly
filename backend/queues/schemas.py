from datetime import date, datetime, time
from typing import Literal

from django.utils import timezone
from ninja import Field, Schema
from pydantic import field_validator, model_validator

from patients.schemas import PatientOut
from patients.services import normalize_phone

GenderName = Literal["male", "female", "other"]
TokenStatus = Literal[
    "waiting", "called", "in_visit", "done", "skipped", "missed", "cancelled", "expired"
]
TokenAction = Literal["call", "skip", "miss", "requeue", "cancel"]


class IntakeIn(Schema):
    """The patient details form, used by the QR form and for walk-ins."""

    name: str = Field(min_length=1, max_length=200)
    date_of_birth: date
    dob_approximate: bool = False
    gender: GenderName
    place: str = Field(default="", max_length=200)
    phone: str = Field(default="", max_length=20)
    visited_before: bool | None = None
    patient_id: str = Field(default="", max_length=20)

    @field_validator("name", "place", "patient_id")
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
    created_at: datetime
    called_at: datetime | None


class QueueOut(Schema):
    id: int
    name: str


JoiningMode = Literal["auto", "open", "closed"]


class AllowedOut(Schema):
    """What the logged-in user may do here, given the clinic's permission settings."""

    call_patient: bool
    start_visit: bool
    open_close_joining: bool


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
