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
    "add_scans",
]
ACTIONS: tuple[Action, ...] = (
    "call_patient",
    "start_visit",
    "open_close_joining",
    "write_visit",
    "write_history",
    "edit_patient",
    "add_scans",
)


class AllowedOut(Schema):
    """What the logged-in user may do, given the clinic's permission settings."""

    call_patient: bool
    start_visit: bool
    open_close_joining: bool
    write_visit: bool
    write_history: bool
    edit_patient: bool
    add_scans: bool


def lowest_role(user: User, action: Action) -> Role:
    name = getattr(user.clinic.get_settings().permissions, action)
    return Role[name.upper()]


def can(user: User, action: Action) -> bool:
    return user.clinic_id is not None and user.has_role(lowest_role(user, action))


def allowed_out(user: User) -> AllowedOut:
    return AllowedOut(**{action: can(user, action) for action in ACTIONS})


def can_see_cost(user: User) -> bool:
    """Doctors always see what a visit costs; nurses when the clinic says so (requirements §7)."""
    if user.clinic_id is None:
        return False
    return user.has_role(Role.DOCTOR) or (
        user.has_role(Role.NURSE) and user.clinic.get_settings().billing.nurses_see_cost
    )
