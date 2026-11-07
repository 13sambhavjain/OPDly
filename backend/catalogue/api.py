from decimal import Decimal

from django.http import HttpRequest
from ninja import Router, Schema

from accounts.security import nurse_auth

from .models import LabTest

router = Router(tags=["catalogue"], auth=nurse_auth)


class LabTestOut(Schema):
    id: int
    name: str
    instructions: str
    price: Decimal | None
    is_active: bool


@router.get("/tests", response=list[LabTestOut])
def list_tests(request: HttpRequest, include_inactive: bool = False):
    """The clinic's tests. Visits offer the active ones. Kept in the admin panel for now."""
    tests = LabTest.objects.filter(clinic=request.auth.clinic)
    if not include_inactive:
        tests = tests.filter(is_active=True)
    return list(tests)
