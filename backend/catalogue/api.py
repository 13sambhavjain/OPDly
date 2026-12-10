from decimal import Decimal

from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Field, Router, Schema
from ninja.errors import HttpError

from accounts.permissions import can_see_cost
from accounts.security import doctor_auth, nurse_auth
from activity.log import changes, record
from live import events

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
    """The clinic's tests. Visits offer the active ones."""
    return _items(request, LabTest.objects.filter(clinic=request.auth.clinic), include_inactive)


@router.get("/procedures", response=list[ProcedureOut])
def list_procedures(request: HttpRequest, include_inactive: bool = False):
    """The clinic's procedures. Visits offer the active ones."""
    return _items(request, Procedure.objects.filter(clinic=request.auth.clinic), include_inactive)


# Editing the lists and prices (slice 10). Doctors only. ----------------------


class CatalogueItemIn(Schema):
    name: str = Field(min_length=1, max_length=200)
    # Copied into the row's note in a visit.
    instructions: str = Field(default="", max_length=300)
    # Empty: the clinic doesn't charge for it.
    price: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    # Turned off rather than deleted, so old visits keep it.
    is_active: bool = True


KINDS = {"test": (LabTest, "test"), "procedure": (Procedure, "procedure")}


def _values(item) -> dict:
    return {
        "name": item.name,
        "instructions": item.instructions,
        # 350 and 350.00 are the same price.
        "price": None if item.price is None else format(Decimal(item.price).normalize(), "f"),
        "is_active": item.is_active,
    }


def _save_item(request: HttpRequest, item, kind: str, data: CatalogueItemIn):
    model, word = KINDS[kind]
    clinic = request.auth.clinic
    name = data.name.strip()
    if model.objects.filter(clinic=clinic, name__iexact=name).exclude(pk=item.pk).exists():
        raise HttpError(409, f"There is already a {word} called {name}.")
    new = item.pk is None
    before = {} if new else _values(item)
    item.name, item.instructions = name, data.instructions.strip()
    item.price, item.is_active = data.price, data.is_active
    item.save()
    changed = changes(before, _values(item)) if not new else {}
    if new or changed:
        record(request, "item_saved", kind=kind, name=item.name, new=new, changed=changed)
    events.settings_changed(clinic.pk)
    return _items(request, model.objects.filter(pk=item.pk), include_inactive=True)[0]


@router.post("/tests", response=LabTestOut, auth=doctor_auth)
def add_test(request: HttpRequest, data: CatalogueItemIn):
    """Add a test to the clinic's list."""
    return _save_item(request, LabTest(clinic=request.auth.clinic), "test", data)


@router.put("/tests/{item_id}", response=LabTestOut, auth=doctor_auth)
def change_test(request: HttpRequest, item_id: int, data: CatalogueItemIn):
    """Change a test, its price, or turn it off. Visits keep what they ordered."""
    item = get_object_or_404(LabTest, pk=item_id, clinic=request.auth.clinic)
    return _save_item(request, item, "test", data)


@router.post("/procedures", response=ProcedureOut, auth=doctor_auth)
def add_procedure(request: HttpRequest, data: CatalogueItemIn):
    """Add a procedure to the clinic's list."""
    return _save_item(request, Procedure(clinic=request.auth.clinic), "procedure", data)


@router.put("/procedures/{item_id}", response=ProcedureOut, auth=doctor_auth)
def change_procedure(request: HttpRequest, item_id: int, data: CatalogueItemIn):
    """Change a procedure, its price, or turn it off. Visits keep what they ordered."""
    item = get_object_or_404(Procedure, pk=item_id, clinic=request.auth.clinic)
    return _save_item(request, item, "procedure", data)
