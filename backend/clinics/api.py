from django.http import HttpRequest
from ninja import Router, Schema
from ninja.errors import HttpError
from pydantic import ValidationError

from accounts.permissions import ACTIONS, Action
from accounts.security import doctor_auth, nurse_auth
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
