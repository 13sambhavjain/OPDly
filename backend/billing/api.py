from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Router
from ninja.errors import HttpError

from accounts.security import doctor_auth, nurse_auth
from activity.log import record
from live import events
from visits.models import Visit

from . import services
from .schemas import BillOut, CollectedIn, LockIn, TotalIn

router = Router(tags=["billing"], auth=nurse_auth)


def _visit(request: HttpRequest, visit_id: int) -> Visit:
    return get_object_or_404(
        Visit.objects.select_related("clinic"), pk=visit_id, clinic=request.auth.clinic
    )


def _out(request: HttpRequest, visit: Visit, action: str, **details) -> BillOut:
    """The bill after a change, which goes in the activity log with the total it left.

    A bill shows on the visit and on the Tasks screen.
    """
    bill = services.bill_out(visit, request.auth)
    total = bill.total if bill else None
    record(request, action, visit=visit, total=total, **details)
    events.visit_changed(visit.clinic_id, visit.pk)
    events.handoffs_changed(visit.clinic_id)
    return bill


@router.put("/visits/{visit_id}/total", response=BillOut)
def change_total(request: HttpRequest, visit_id: int, data: TotalIn):
    """Change what the patient pays, or go back to the calculated total.

    Nurses can when they may see costs and the doctor hasn't locked it. Nobody
    can while the cash is marked collected.
    """
    visit = _visit(request, visit_id)
    try:
        services.change_total(visit, request.auth, data.amount)
    except services.BillError as exc:
        raise HttpError(exc.status, exc.message) from exc
    return _out(request, visit, "bill_total", calculated=data.amount is None)


@router.put("/visits/{visit_id}/lock", response=BillOut, auth=doctor_auth)
def lock(request: HttpRequest, visit_id: int, data: LockIn):
    """A doctor locks the total, so nurses can't change it, or unlocks it."""
    visit = _visit(request, visit_id)
    services.set_locked(visit, request.auth, data.locked)
    return _out(request, visit, "bill_locked", locked=data.locked)


@router.put("/visits/{visit_id}/collected", response=BillOut)
def collected(request: HttpRequest, visit_id: int, data: CollectedIn):
    """Mark the cash collected, or undo that. It fixes the total until undone."""
    visit = _visit(request, visit_id)
    try:
        services.set_collected(visit, request.auth, data.collected)
    except services.BillError as exc:
        raise HttpError(exc.status, exc.message) from exc
    return _out(request, visit, "bill_collected", collected=data.collected)
