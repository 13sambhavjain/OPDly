from decimal import Decimal

from django.http import HttpRequest
from ninja import Router, Schema

from accounts.permissions import can_see_cost
from accounts.security import nurse_auth

from .models import LabTest, Procedure

router = Router(tags=["catalogue"], auth=nurse_auth)


class CatalogueItemOut(Schema):
    id: int
    name: str
    instructions: str
    # Empty when the clinic doesn't charge for it, or when the user may not see costs.
    price: Decimal | None
    is_active: bool


def _items(request: HttpRequest, items, include_inactive: bool) -> list[CatalogueItemOut]:
    if not include_inactive:
        items = items.filter(is_active=True)
    prices = can_see_cost(request.auth)
    return [
        CatalogueItemOut(
            id=i.pk,
            name=i.name,
            instructions=i.instructions,
            price=i.price if prices else None,
            is_active=i.is_active,
        )
        for i in items
    ]


class LabTestOut(CatalogueItemOut):
    pass


class ProcedureOut(CatalogueItemOut):
    pass


@router.get("/tests", response=list[LabTestOut])
def list_tests(request: HttpRequest, include_inactive: bool = False):
    """The clinic's tests. Visits offer the active ones. Kept in the admin panel for now."""
    return _items(request, LabTest.objects.filter(clinic=request.auth.clinic), include_inactive)


@router.get("/procedures", response=list[ProcedureOut])
def list_procedures(request: HttpRequest, include_inactive: bool = False):
    """The clinic's procedures. Visits offer the active ones. Kept in the admin panel for now."""
    return _items(request, Procedure.objects.filter(clinic=request.auth.clinic), include_inactive)
