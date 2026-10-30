"""Actions whose lowest allowed role each clinic chooses (D-0008, D-0010)."""

from typing import Literal

from ninja import Schema

from .models import Role, User

Action = Literal[
    "call_patient",
    "start_visit",
    "open_close_joining",
    "write_visit",
    "write_history",
    "edit_patient",
]
ACTIONS: tuple[Action, ...] = (
    "call_patient",
    "start_visit",
    "open_close_joining",
    "write_visit",
    "write_history",
    "edit_patient",
)


class AllowedOut(Schema):
    """What the logged-in user may do, given the clinic's permission settings."""

    call_patient: bool
    start_visit: bool
    open_close_joining: bool
    write_visit: bool
    write_history: bool
    edit_patient: bool


def lowest_role(user: User, action: Action) -> Role:
    name = getattr(user.clinic.get_settings().permissions, action)
    return Role[name.upper()]


def can(user: User, action: Action) -> bool:
    return user.clinic_id is not None and user.has_role(lowest_role(user, action))


def allowed_out(user: User) -> AllowedOut:
    return AllowedOut(**{action: can(user, action) for action in ACTIONS})
