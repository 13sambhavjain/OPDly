"""Actions whose lowest allowed role each clinic chooses (D-0008)."""

from typing import Literal

from .models import Role, User

Action = Literal["call_patient", "start_visit", "open_close_joining"]
ACTIONS: tuple[Action, ...] = ("call_patient", "start_visit", "open_close_joining")


def lowest_role(user: User, action: Action) -> Role:
    name = getattr(user.clinic.get_settings().permissions, action)
    return Role[name.upper()]


def can(user: User, action: Action) -> bool:
    return user.clinic_id is not None and user.has_role(lowest_role(user, action))


def allowed_actions(user: User) -> dict[str, bool]:
    return {action: can(user, action) for action in ACTIONS}
