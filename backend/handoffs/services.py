"""Hand-offs and the nurse task list (requirements §6, D-0014)."""

from accounts.models import Role, User
from queues.models import Token
from visits.models import Order, Visit

from .models import Handoff
from .schemas import HandoffOut, TaskOut

S = Handoff.Section
# The kinds of rows that are tasks, for each section passed on.
SECTION_TASKS = {
    S.PATIENT: Order.TASK_KINDS,
    S.MEDICINES: (Order.Kind.MEDICINE,),
    S.PROCEDURES: (Order.Kind.PROCEDURE,),
    S.PRECAUTIONS: (Order.Kind.PRECAUTION,),
}
# Tasks are listed in this order: what to give, what to do, what to explain.
TASK_ORDER = (Order.Kind.MEDICINE, Order.Kind.PROCEDURE, Order.Kind.PRECAUTION)
MEDICINE_FIELDS = ("dose", "frequency", "timing", "duration")


class HandoffError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def task_out(order: Order) -> TaskOut:
    how = " · ".join(v for v in (getattr(order, f) for f in MEDICINE_FIELDS) if v)
    return TaskOut(
        uid=order.uid,
        kind=order.kind,
        name=order.name,
        how=how if order.kind == Order.Kind.MEDICINE else "",
        note=order.note,
        done=order.done_at is not None,
        changed_after_done=order.changed_after_done,
        done_by=order.done_by.display_name if order.done_by else "",
        done_at=order.done_at,
    )


def tasks_for(section: str, orders: list[Order]) -> list[TaskOut]:
    kinds = SECTION_TASKS.get(section, ())
    return [task_out(o) for kind in TASK_ORDER if kind in kinds for o in orders if o.kind == kind]


def handoff_out(handoff: Handoff, orders: list[Order]) -> HandoffOut:
    """`orders` are the visit's orders, loaded with select_related("done_by")."""
    person = lambda user: user.display_name if user else ""  # noqa: E731
    return HandoffOut(
        id=handoff.pk,
        visit_id=handoff.visit_id,
        section=handoff.section,
        section_label=handoff.get_section_display(),
        to_user_id=handoff.to_user_id,
        to_name=person(handoff.to_user) or "The nurses",
        message=handoff.message,
        at_finish=handoff.at_finish,
        created_by=person(handoff.created_by),
        created_at=handoff.created_at,
        done=handoff.done_at is not None,
        done_by=person(handoff.done_by),
        done_at=handoff.done_at,
        tasks=tasks_for(handoff.section, orders),
    )


def with_people(handoffs):
    return handoffs.select_related("to_user", "created_by", "done_by")


def visit_handoffs(visit: Visit, orders: list[Order]) -> list[HandoffOut]:
    return [handoff_out(h, orders) for h in with_people(visit.handoffs.all())]


def reopen_handoffs(visit: Visit, kinds: set[str]) -> None:
    """Hand-offs marked done that carry a task of these kinds go back on the Tasks screen,
    because one of their tasks changed and has to be done again."""
    sections = [s for s, carried in SECTION_TASKS.items() if kinds & set(carried)]
    visit.handoffs.filter(section__in=sections).exclude(done_at=None).update(
        done_at=None, done_by=None
    )


def with_the_nurses(token: Token) -> bool:
    """The doctor sent this patient to the nurses on finishing, and they aren't done yet."""
    return Handoff.objects.filter(visit__token=token, at_finish=True, done_at=None).exists()


def recipient(clinic_id: int, user_id: int | None) -> User | None:
    """The staff member to pass to, or None for every nurse. Raises HandoffError."""
    if user_id is None:
        return None
    found = User.objects.filter(
        pk=user_id, clinic_id=clinic_id, is_active=True, role__gte=Role.NURSE
    ).first()
    if found is None:
        raise HandoffError(422, "That person isn't on the clinic's staff.")
    return found


def hand_off_at_finish(visit: Visit, user: User, to_user: User | None, message: str) -> None:
    """The doctor sends the patient to the nurses on finishing.

    After a visit is reopened and finished again, the hand-off still open is
    updated rather than a second one made.
    """
    open_one = visit.handoffs.filter(at_finish=True, done_at=None).first()
    if open_one is None:
        Handoff.objects.create(
            clinic_id=visit.clinic_id,
            visit=visit,
            section=S.PATIENT,
            to_user=to_user,
            message=message,
            at_finish=True,
            created_by=user,
        )
    else:
        open_one.to_user, open_one.message = to_user, message
        open_one.save(update_fields=["to_user", "message", "updated_at"])
