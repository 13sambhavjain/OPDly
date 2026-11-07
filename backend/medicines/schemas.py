from datetime import datetime
from decimal import Decimal

from ninja import Field, Schema

from clinics.settings_schema import ClinicSettings, SamplePatient

from .models import DoseRule, Drug
from .rules import Ingredient, Suggestion, check_rule, describe_rule
from .services import banned_warning


class DrugOut(Schema):
    id: int
    name: str
    form: str
    form_label: str
    ingredients: list[Ingredient]
    dose_unit: str
    mg_per_unit: float | None
    round_to: float
    dose: str
    frequency: str
    timing: str
    duration: str
    precautions: str
    # Empty when the clinic doesn't charge for it, or when the user may not see costs.
    price: Decimal | None
    is_active: bool
    # Empty, or why the medicine may be a banned fixed-dose combination.
    banned_warning: str
    live_rules: int
    draft_rules: int


def drug_out(drug: Drug, rules: list[DoseRule], banned=None, show_price=False) -> DrugOut:
    return DrugOut(
        id=drug.pk,
        name=drug.name,
        form=drug.form,
        form_label=drug.get_form_display(),
        ingredients=drug.ingredients,
        dose_unit=drug.dose_unit,
        mg_per_unit=drug.mg_per_unit,
        round_to=drug.round_to,
        dose=drug.dose,
        frequency=drug.frequency,
        timing=drug.timing,
        duration=drug.duration,
        precautions=drug.precautions,
        price=drug.price if show_price else None,
        is_active=drug.is_active,
        banned_warning=banned_warning(banned),
        live_rules=sum(1 for r in rules if r.status == DoseRule.Status.LIVE),
        draft_rules=sum(1 for r in rules if r.status == DoseRule.Status.DRAFT),
    )


class RuleOut(Schema):
    id: int
    position: int
    status: str
    # As stored; see medicines.rules.RuleCondition.
    conditions: list[dict]
    # The rule in words: "If age under 12 years", "15 mg/kg, at most 500 mg".
    when: str
    then: str
    note: str
    updated_at: datetime
    # Set when the rule no longer fits the clinic's fields or the medicine,
    # e.g. a field it checks was removed.
    problem: str


def rule_out(rule: DoseRule, settings: ClinicSettings) -> RuleOut:
    when, then = describe_rule(rule, settings)
    try:
        check_rule(rule, settings)
        problem = ""
    except ValueError as exc:
        problem = str(exc)
    return RuleOut(
        id=rule.pk,
        position=rule.position,
        status=rule.status,
        conditions=rule.conditions,
        when=when,
        then=then,
        note=rule.note,
        updated_at=rule.updated_at,
        problem=problem,
    )


class DrugDetailOut(DrugOut):
    rules: list[RuleOut]


class SuggestionOut(Schema):
    dose: str
    frequency: str
    timing: str
    duration: str
    note: str
    explanation: str
    warning: str
    message: str
    missing: list[str]
    rule_id: int | None
    rule_position: int | None
    rule_status: str


def suggestion_out(suggestion: Suggestion) -> SuggestionOut:
    return SuggestionOut(**vars(suggestion))


class TryIn(Schema):
    # Patients to try the rules on. Left out, the clinic's sample patients.
    samples: list[SamplePatient] | None = Field(default=None, max_length=20)


class TryOut(Schema):
    sample: SamplePatient
    suggestion: SuggestionOut


class RuleStatusIn(Schema):
    status: DoseRule.Status
