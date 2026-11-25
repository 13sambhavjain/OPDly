from decimal import Decimal

from django.conf import settings as django_settings
from django.http import HttpRequest
from ninja import Field, Router, Schema
from ninja.errors import HttpError
from pydantic import ValidationError

from accounts.models import Role, User
from accounts.permissions import ACTIONS, Action, can_see_cost
from accounts.security import doctor_auth, nurse_auth
from activity.log import changes, record
from billing.schemas import money
from live import events
from patients.models import Relation
from patients.schemas import RelationName

from .settings_schema import (
    ASSIST_SWITCHES,
    COPY_PARTS,
    AssistSettings,
    AssistSwitch,
    ConditionDef,
    CopyPart,
    FieldDef,
    PatientCopySettings,
    PermissionSettings,
    RoleName,
)

router = Router(tags=["clinic"], auth=nurse_auth)


def _part(clinic, part: str) -> dict:
    return getattr(clinic.get_settings(), part).model_dump(mode="json")


def _log_change(request: HttpRequest, part: str, before: dict) -> None:
    """A settings part in the activity log: which settings changed, to what (D-0018)."""
    changed = changes(before, _part(request.auth.clinic, part))
    if changed:
        record(request, "settings_changed", part=part, changed=changed)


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
    # Whether the visit screen offers "fill from text" (D-0017).
    fill_from_text: bool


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
        fill_from_text=settings.assist.fill_from_text and bool(django_settings.EXTRACTION_QUEUE),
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
    before = _part(clinic, "permissions")
    settings["permissions"] = {**settings.get("permissions", {}), **data.permissions}
    try:
        clinic.settings = settings
        clinic.get_settings()
    except ValidationError as exc:
        raise HttpError(422, str(exc)) from exc
    clinic.save(update_fields=["settings"])
    _log_change(request, "permissions", before)
    events.settings_changed(clinic.pk)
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
    before = _part(clinic, "billing")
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
    _log_change(request, "billing", before)
    events.settings_changed(clinic.pk)
    return _billing(request)


class CopyPartOut(Schema):
    part: CopyPart
    label: str
    # On the patient's copy.
    shown: bool
    default: bool


class PrintSettingsOut(Schema):
    header_lines: list[str]
    footer: str
    patient_copy: list[CopyPartOut]


class PrintSettingsIn(Schema):
    # Under the clinic's name, e.g. the address and phone. Empty lines are dropped.
    header_lines: list[str] = Field(default_factory=list, max_length=4)
    footer: str = Field(default="", max_length=300)
    # Only the parts to change; the others keep their current setting.
    patient_copy: dict[CopyPart, bool] = Field(default_factory=dict)


def _printing(clinic) -> PrintSettingsOut:
    current = clinic.get_settings().printing
    fields = PatientCopySettings.model_fields
    return PrintSettingsOut(
        header_lines=current.header_lines,
        footer=current.footer,
        patient_copy=[
            CopyPartOut(
                part=part,
                label=fields[part].description or part,
                shown=getattr(current.patient_copy, part),
                default=fields[part].default,
            )
            for part in COPY_PARTS
        ],
    )


@router.get("/printing", response=PrintSettingsOut)
def printing_settings(request: HttpRequest):
    """The letterhead, the footer, and what the patient's copy shows (requirements §8)."""
    return _printing(request.auth.clinic)


@router.put("/printing", response=PrintSettingsOut, auth=doctor_auth)
def set_printing_settings(request: HttpRequest, data: PrintSettingsIn):
    clinic = request.auth.clinic
    settings = dict(clinic.settings)
    before = _part(clinic, "printing")
    current = settings.get("printing", {})
    settings["printing"] = {
        **current,
        "header_lines": data.header_lines,
        "footer": data.footer,
        "patient_copy": {**current.get("patient_copy", {}), **data.patient_copy},
    }
    try:
        clinic.settings = settings
        tidy = clinic.get_settings().printing
    except ValidationError as exc:
        raise HttpError(422, str(exc)) from exc
    # Stored as tidied: blank lines dropped, spaces trimmed.
    settings["printing"]["header_lines"] = tidy.header_lines
    settings["printing"]["footer"] = tidy.footer
    clinic.save(update_fields=["settings"])
    _log_change(request, "printing", before)
    events.settings_changed(clinic.pk)
    return _printing(clinic)


class AssistSwitchOut(Schema):
    switch: AssistSwitch
    label: str
    on: bool
    default: bool


class AssistSettingsIn(Schema):
    # Only the switches to change; the others keep their current setting.
    switches: dict[AssistSwitch, bool]


def _assist(clinic) -> list[AssistSwitchOut]:
    current = clinic.get_settings().assist
    fields = AssistSettings.model_fields
    return [
        AssistSwitchOut(
            switch=switch,
            label=fields[switch].description or switch,
            on=getattr(current, switch),
            default=fields[switch].default,
        )
        for switch in ASSIST_SWITCHES
    ]


@router.get("/assist", response=list[AssistSwitchOut])
def assist_settings(request: HttpRequest):
    """The clinic's automatic help, each kind on or off (principle 2, D-0017)."""
    return _assist(request.auth.clinic)


@router.put("/assist", response=list[AssistSwitchOut], auth=doctor_auth)
def set_assist_settings(request: HttpRequest, data: AssistSettingsIn):
    clinic = request.auth.clinic
    settings = dict(clinic.settings)
    before = _part(clinic, "assist")
    settings["assist"] = {**settings.get("assist", {}), **data.switches}
    try:
        clinic.settings = settings
        clinic.get_settings()
    except ValidationError as exc:
        raise HttpError(422, str(exc)) from exc
    clinic.save(update_fields=["settings"])
    _log_change(request, "assist", before)
    events.settings_changed(clinic.pk)
    return _assist(clinic)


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
