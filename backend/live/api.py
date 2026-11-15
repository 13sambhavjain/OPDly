"""Claiming and asking for a visit's sections (D-0016). The rules are in `editing.py`."""

import redis
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Field, Query, Router, Schema
from ninja.errors import HttpError

from accounts.models import User
from accounts.permissions import can
from accounts.security import nurse_auth
from visits.models import Visit

from . import editing, events
from .editing import Claim, Editor, Section

router = Router(tags=["editing"], auth=nurse_auth)


class DeviceIn(Schema):
    # A random ID the web app makes for each open screen.
    device: str = Field(min_length=8, max_length=64)


class AskerOut(Schema):
    name: str
    device: str
    # Seconds until the section can pass to them, if the editor doesn't type.
    passes_in: float


class ClaimOut(Schema):
    section: Section
    name: str
    device: str
    # Seconds until it lapses by itself, if not renewed.
    expires_in: float
    asked_by: AskerOut | None


class EditingOut(Schema):
    # False when Redis is away: nothing is locked, and saving still merges (D-0009).
    available: bool
    claims: list[ClaimOut]


def _claim_out(claim: Claim) -> ClaimOut:
    asked_by = None
    if claim.asker:
        asked_by = AskerOut(
            name=claim.asker.name, device=claim.asker.device, passes_in=claim.passes_in
        )
    return ClaimOut(
        section=claim.section,
        name=claim.name,
        device=claim.device,
        expires_in=round(claim.expires_in, 1),
        asked_by=asked_by,
    )


def _editor(user: User, device: str) -> Editor:
    return Editor(device=device, user_id=user.pk, name=user.display_name)


def _visit(request: HttpRequest, visit_id: int, *, writing: bool) -> Visit:
    visit = get_object_or_404(Visit, pk=visit_id, clinic=request.auth.clinic)
    if writing:
        if not can(request.auth, "write_visit"):
            raise HttpError(403, "You don't have permission to write in a visit.")
        if visit.status != Visit.Status.IN_PROGRESS:
            raise HttpError(409, "This visit is finished.")
    return visit


def _apply(visit: Visit, change) -> EditingOut:
    try:
        claims, changed = change()
    except redis.RedisError:
        return EditingOut(available=False, claims=[])
    if changed:
        events.editing_changed(visit.clinic_id, visit.pk)
    return EditingOut(available=True, claims=[_claim_out(c) for c in claims])


@router.get("/visits/{visit_id}", response=EditingOut)
def who_is_editing(request: HttpRequest, visit_id: int):
    visit = _visit(request, visit_id, writing=False)
    return _apply(visit, lambda: (editing.current(visit.pk), False))


@router.put("/visits/{visit_id}/{section}", response=EditingOut)
def claim(request: HttpRequest, visit_id: int, section: Section, data: DeviceIn):
    """Someone is typing in this section. The answer says who has it: it may be someone else."""
    visit = _visit(request, visit_id, writing=True)
    me = _editor(request.auth, data.device)
    return _apply(visit, lambda: editing.claim(visit.pk, section, me))


@router.post("/visits/{visit_id}/{section}/ask", response=EditingOut)
def ask(request: HttpRequest, visit_id: int, section: Section, data: DeviceIn):
    """Ask for a section someone else is editing."""
    visit = _visit(request, visit_id, writing=True)
    me = _editor(request.auth, data.device)
    return _apply(visit, lambda: editing.ask(visit.pk, section, me))


@router.post("/visits/{visit_id}/{section}/pass", response=EditingOut)
def pass_over(request: HttpRequest, visit_id: int, section: Section, data: DeviceIn):
    """The editor agrees: the section goes to whoever asked."""
    visit = _visit(request, visit_id, writing=True)
    me = _editor(request.auth, data.device)
    return _apply(visit, lambda: editing.answer(visit.pk, section, me, agree=True))


@router.post("/visits/{visit_id}/{section}/keep", response=EditingOut)
def keep(request: HttpRequest, visit_id: int, section: Section, data: DeviceIn):
    """The editor keeps the section for now. Whoever asked can ask again."""
    visit = _visit(request, visit_id, writing=True)
    me = _editor(request.auth, data.device)
    return _apply(visit, lambda: editing.answer(visit.pk, section, me, agree=False))


@router.delete("/visits/{visit_id}", response=EditingOut)
def leave(
    request: HttpRequest, visit_id: int, device: str = Query(..., min_length=8, max_length=64)
):
    """This device left the visit. Anyone may: it only gives things up."""
    visit = _visit(request, visit_id, writing=False)
    me = _editor(request.auth, device)
    return _apply(visit, lambda: editing.release(visit.pk, me))
