from django.http import HttpRequest
from ninja import Router, Schema

from accounts.security import nurse_auth
from patients.models import Relation
from patients.schemas import RelationName

from .settings_schema import ConditionDef, FieldDef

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
