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


class PermissionSettings(BaseModel):
    """The lowest role allowed to do each action (D-0008). Higher roles always can."""

    call_patient: Literal["nurse", "doctor"] = "doctor"
    start_visit: Literal["nurse", "doctor"] = "doctor"
    open_close_joining: Literal["nurse", "doctor"] = "nurse"


class ClinicSettings(BaseModel):
    queue: QueueSettings = Field(default_factory=QueueSettings)
    patient_form: PatientFormSettings = Field(default_factory=PatientFormSettings)
    permissions: PermissionSettings = Field(default_factory=PermissionSettings)
    patient_id_prefix: str = Field(default="P", max_length=6)
