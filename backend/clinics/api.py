from decimal import Decimal

from django.http import HttpRequest
from ninja import Field, Router, Schema
from ninja.errors import HttpError
from pydantic import ValidationError

from accounts.models import Role, User
from accounts.permissions import ACTIONS, Action, can_see_cost
from accounts.security import doctor_auth, nurse_auth
from billing.schemas import money
from patients.models import Relation
from patients.schemas import RelationName

from .settings_schema import ConditionDef, FieldDef, PermissionSettings, RoleName

router = Router(tags=["clinic"], auth=nurse_auth)


class RelationOut(Schema):
    value: RelationName
    label: str


class VisitFormOut(Schema):
    """What the visit screen needs from the clinic's settings."""

    patient_fields: list[FieldDef]
    visit_fields: list[FieldDef]
    conditions: list[ConditionDef]
    symptoms: list[str]
    family_conditions: list[str]
    relations: list[RelationOut]


@router.get("/visit-form", response=VisitFormOut)
def visit_form(request: HttpRequest):
    settings = request.auth.clinic.get_settings()
    return VisitFormOut(
        patient_fields=settings.extra_fields.patient,
        visit_fields=settings.extra_fields.visit,
        conditions=settings.lists.conditions,
        symptoms=settings.lists.symptoms,
        family_conditions=settings.lists.family_conditions,
        relations=[RelationOut(value=value, label=label) for value, label in Relation.choices],
    )


class PermissionOut(Schema):
    action: Action
    label: str
    lowest_role: RoleName
    default: RoleName


class PermissionsIn(Schema):
    # Only the actions to change; the others keep their current setting.
    permissions: dict[Action, RoleName]


def _permissions(clinic) -> list[PermissionOut]:
    current = clinic.get_settings().permissions
    fields = PermissionSettings.model_fields
    return [
        PermissionOut(
            action=action,
            label=fields[action].description or action,
            lowest_role=getattr(current, action),
            default=fields[action].default,
        )
        for action in ACTIONS
    ]


@router.get("/permissions", response=list[PermissionOut])
def permissions(request: HttpRequest):
    """The lowest role allowed to do each action (D-0008, D-0010)."""
    return _permissions(request.auth.clinic)


@router.put("/permissions", response=list[PermissionOut], auth=doctor_auth)
def set_permissions(request: HttpRequest, data: PermissionsIn):
    """A doctor changes who may do what. The admin panel can change them too."""
    clinic = request.auth.clinic
    settings = dict(clinic.settings)
    settings["permissions"] = {**settings.get("permissions", {}), **data.permissions}
    try:
        clinic.settings = settings
        clinic.get_settings()
    except ValidationError as exc:
        raise HttpError(422, str(exc)) from exc
    clinic.save(update_fields=["settings"])
    return _permissions(clinic)


class BillingSettingsOut(Schema):
    nurses_see_cost: bool
    # None: no consultation fee, or the user may not see costs (see fee_hidden).
    consultation_fee: Decimal | None
    fee_hidden: bool


class BillingSettingsIn(Schema):
    nurses_see_cost: bool
    # None: no consultation fee.
    consultation_fee: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)


def _billing(request: HttpRequest) -> BillingSettingsOut:
    current = request.auth.clinic.get_settings().billing
    fee = current.consultation_fee
    hidden = not can_see_cost(request.auth)
    return BillingSettingsOut(
        nurses_see_cost=current.nurses_see_cost,
        consultation_fee=None if hidden or fee is None else money(fee),
        fee_hidden=hidden,
    )


@router.get("/billing", response=BillingSettingsOut)
def billing_settings(request: HttpRequest):
    """Whether nurses see the cost, and the consultation fee (requirements §7)."""
    return _billing(request)


@router.put("/billing", response=BillingSettingsOut, auth=doctor_auth)
def set_billing_settings(request: HttpRequest, data: BillingSettingsIn):
    clinic = request.auth.clinic
    settings = dict(clinic.settings)
    fee = data.consultation_fee
    settings["billing"] = {
        **settings.get("billing", {}),
        "nurses_see_cost": data.nurses_see_cost,
        "consultation_fee": str(fee) if fee is not None else None,
    }
    try:
        clinic.settings = settings
        clinic.get_settings()
    except ValidationError as exc:
        raise HttpError(422, str(exc)) from exc
    clinic.save(update_fields=["settings"])
    return _billing(request)


class StaffOut(Schema):
    id: int
    name: str
    role: str


@router.get("/staff", response=list[StaffOut])
def staff(request: HttpRequest):
    """The clinic's staff, to pass a patient or a section to (D-0014)."""
    people = User.objects.filter(
        clinic=request.auth.clinic, is_active=True, role__gte=Role.NURSE
    ).order_by("-role", "first_name", "username")
    return [StaffOut(id=u.pk, name=u.display_name, role=Role(u.role).label.lower()) for u in people]
