"""Dose rules: what they can check, and working out a medicine's dose (D-0001, D-0012).

A rule's conditions are checked against the facts about one patient at one
visit. A fact that isn't recorded (say, the weight) makes a condition
*unknown*, not false: the rules stop there and ask for it, instead of moving
on to a later rule that may be meant for someone else, such as an adult.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from clinics.fields import FieldError, clean_value, number_in
from clinics.settings_schema import ClinicSettings, FieldDef
from clinics.units import convertible
from patients.services import age_parts

# The visit field a per-kg dose reads, in kg.
WEIGHT_FIELD = "weight"

NumberOp = Literal["<", "<=", ">", ">=", "=", "!="]
Op = NumberOp | Literal["is", "is_not", "has", "has_not"]

NUMBER_OPS = {
    "<": (lambda a, b: a < b, "under"),
    "<=": (lambda a, b: a <= b, "at most"),
    ">": (lambda a, b: a > b, "over"),
    ">=": (lambda a, b: a >= b, "at least"),
    "=": (lambda a, b: a == b, "exactly"),
    "!=": (lambda a, b: a != b, "not"),
}


class Ingredient(BaseModel):
    """A generic name and its strength in the medicine, e.g. Paracetamol, 250 mg/5 ml."""

    name: str = Field(min_length=1, max_length=100)
    strength: str = Field(default="", max_length=50)


IngredientList = TypeAdapter(Annotated[list[Ingredient], Field(min_length=1, max_length=10)])


class RuleCondition(BaseModel):
    """One condition of a rule.

    `field` is one of:
    - "age_years" or "age_months": the patient's completed age on the visit's date
    - "gender": "male", "female" or "other"
    - "condition": an ongoing special condition, by its key on the clinic's list
    - "visit.<key>" or "patient.<key>": one of the clinic's fields. A number
      with units is compared in the condition's `unit`, after converting.
    """

    field: str = Field(min_length=1, max_length=60)
    op: Op
    value: bool | int | float | str
    unit: str = Field(default="", max_length=20)


ConditionList = TypeAdapter(list[RuleCondition])


class Truth(Enum):
    YES = "yes"
    NO = "no"
    UNKNOWN = "unknown"


@dataclass
class Facts:
    """What a rule can check about one patient at one visit."""

    age_years: int
    age_months: int
    gender: str
    # Values of the clinic's visit and patient fields, as stored.
    visit: dict
    patient: dict
    # Keys of the patient's ongoing special conditions.
    conditions: set[str]

    @classmethod
    def for_patient(cls, patient, on: date, visit_values: dict, conditions: Iterable[str]):
        years, months, _ = age_parts(patient.date_of_birth, on)
        return cls(
            age_years=years,
            age_months=years * 12 + months,
            gender=patient.gender,
            visit=visit_values,
            patient=patient.extra,
            conditions=set(conditions),
        )

    @classmethod
    def for_sample(cls, sample):
        weight = {"value": sample.weight_kg, "unit": "kg"} if sample.weight_kg else None
        return cls(
            age_years=sample.age_years,
            age_months=sample.age_years * 12 + sample.age_months,
            gender=sample.gender,
            visit={WEIGHT_FIELD: weight} if weight else {},
            patient={},
            conditions=set(sample.conditions),
        )


def clean_visit_values(fields: list[FieldDef], values: dict) -> dict:
    """The values that fit the clinic's visit fields. Others count as not recorded."""
    by_key = {f.key: f for f in fields}
    cleaned = {}
    for key, value in values.items():
        if key not in by_key:
            continue
        try:
            cleaned[key] = clean_value(by_key[key], value)
        except FieldError:
            pass
    return {key: value for key, value in cleaned.items() if value is not None}


# Checking a rule when it is saved -------------------------------------------


def _clinic_field(name: str, settings: ClinicSettings) -> FieldDef | None:
    where, _, key = name.partition(".")
    fields = {"visit": settings.extra_fields.visit, "patient": settings.extra_fields.patient}
    return next((f for f in fields.get(where, []) if f.key == key), None)


def check_condition(condition: RuleCondition, settings: ClinicSettings):
    """Raises ValueError, with a message for the doctor, if the condition can't work."""
    name, op, value = condition.field, condition.op, condition.value
    if name in ("age_years", "age_months"):
        if op not in NUMBER_OPS or isinstance(value, bool | str):
            raise ValueError(f"{name}: compare it with a number, using < <= > >= = or !=.")
        return
    if name == "gender":
        if op not in ("is", "is_not") or value not in ("male", "female", "other"):
            raise ValueError("gender: use is or is_not with male, female or other.")
        return
    if name == "condition":
        if op not in ("has", "has_not") or settings.lists.condition(str(value)) is None:
            raise ValueError("condition: use has or has_not with a key on the conditions list.")
        return
    definition = _clinic_field(name, settings)
    if definition is None:
        raise ValueError(f"{name}: there is no such field. Use visit.<key> or patient.<key>.")
    if definition.type == "number":
        if op not in NUMBER_OPS or isinstance(value, bool | str):
            raise ValueError(f"{name}: compare it with a number, using < <= > >= = or !=.")
        units = [u.unit for u in definition.units]
        if units and not any(convertible(condition.unit, u) for u in units):
            raise ValueError(f"{name}: give the unit, one of {', '.join(units)}.")
        return
    if definition.type == "date":
        raise ValueError(f"{name}: rules can't use date fields.")
    if op not in ("is", "is_not"):
        raise ValueError(f"{name}: use is or is_not.")
    if definition.type == "yes_no" and not isinstance(value, bool):
        raise ValueError(f"{name}: the value is true or false.")
    if definition.type == "choice" and value not in definition.options:
        raise ValueError(f"{name}: the value is one of {', '.join(definition.options)}.")


def check_rule(rule, settings: ClinicSettings):
    """Raises ValueError, with a message for the doctor, if the rule can't work."""
    try:
        conditions = ConditionList.validate_python(rule.conditions)
    except ValidationError as exc:
        raise ValueError(f"The conditions aren't in the expected shape: {exc}") from None
    for condition in conditions:
        check_condition(condition, settings)
    if rule.dose_text and rule.mg_per_kg is not None:
        raise ValueError("Give either a fixed dose or a dose per kg, not both.")
    if rule.max_mg is not None and rule.mg_per_kg is None:
        raise ValueError("A maximum only applies to a dose per kg.")
    if rule.mg_per_kg is not None:
        if rule.mg_per_kg <= 0 or (rule.max_mg is not None and rule.max_mg <= 0):
            raise ValueError("A dose per kg and its maximum must be more than 0.")
        if not rule.drug.mg_per_unit:
            raise ValueError("A dose per kg needs the medicine's mg per dose unit.")
        weight = _clinic_field(f"visit.{WEIGHT_FIELD}", settings)
        if weight is None or not any(convertible(u.unit, "kg") for u in weight.units):
            raise ValueError("A dose per kg needs a visit field 'weight' recorded in kg.")
    if not (rule.dose_text or rule.mg_per_kg or rule.warning or rule.frequency or rule.duration):
        raise ValueError("The rule doesn't do anything: give a dose or a warning.")


# Describing a rule in words -----------------------------------------------


def fmt(number) -> str:
    """12.50 -> "12.5", 500.000 -> "500"."""
    return format(Decimal(str(number)).normalize(), "f")


def describe_condition(condition: RuleCondition, settings: ClinicSettings) -> str:
    name, op, value = condition.field, condition.op, condition.value
    if name in ("age_years", "age_months"):
        unit = "years" if name == "age_years" else "months"
        return f"age {NUMBER_OPS[op][1]} {fmt(value)} {unit}"
    if name == "gender":
        return str(value) if op == "is" else f"not {value}"
    if name == "condition":
        definition = settings.lists.condition(str(value))
        label = definition.label if definition else str(value)
        return f"has {label}" if op == "has" else f"doesn't have {label}"
    definition = _clinic_field(name, settings)
    label = definition.label if definition else name
    if op in NUMBER_OPS:
        unit = f" {condition.unit}" if condition.unit else ""
        return f"{label} {NUMBER_OPS[op][1]} {fmt(value)}{unit}"
    shown = ("yes" if value else "no") if isinstance(value, bool) else value
    return f"{label} is {shown}" if op == "is" else f"{label} is not {shown}"


def describe_rule(rule, settings: ClinicSettings) -> tuple[str, str]:
    """('If age under 12 years and has Pregnancy', '15 mg/kg, at most 500 mg. Warning: …')."""
    try:
        conditions = ConditionList.validate_python(rule.conditions)
        when = " and ".join(describe_condition(c, settings) for c in conditions)
    except ValidationError, KeyError:
        conditions, when = [None], "conditions that can't be read"
    parts = []
    if rule.mg_per_kg is not None:
        maximum = f", at most {fmt(rule.max_mg)} mg" if rule.max_mg is not None else ""
        parts.append(f"{fmt(rule.mg_per_kg)} mg/kg{maximum}")
    elif rule.dose_text:
        parts.append(rule.dose_text)
    else:
        parts.append("no dose")
    if rule.frequency:
        parts.append(f"how often: {rule.frequency}")
    if rule.duration:
        parts.append(f"for {rule.duration}")
    outcome = ", ".join(parts)
    if rule.warning:
        outcome += f". Warning: {rule.warning}"
    return (f"If {when}" if conditions else "Everyone else"), outcome


# Checking a rule against one patient --------------------------------------


def _field_label(name: str, settings: ClinicSettings) -> str:
    definition = _clinic_field(name, settings)
    return definition.label if definition else name


def holds(condition: RuleCondition, facts: Facts, settings: ClinicSettings) -> Truth:
    name, op, value = condition.field, condition.op, condition.value
    if name in ("age_years", "age_months"):
        actual = facts.age_years if name == "age_years" else facts.age_months
        return Truth.YES if NUMBER_OPS[op][0](actual, value) else Truth.NO
    if name == "gender":
        return Truth.YES if (facts.gender == value) == (op == "is") else Truth.NO
    if name == "condition":
        return Truth.YES if (value in facts.conditions) == (op == "has") else Truth.NO
    where, _, key = name.partition(".")
    stored = (facts.visit if where == "visit" else facts.patient).get(key)
    if stored is None:
        return Truth.UNKNOWN
    if op in NUMBER_OPS:
        actual = number_in(stored, condition.unit)
        if actual is None:
            return Truth.UNKNOWN
        return Truth.YES if NUMBER_OPS[op][0](actual, value) else Truth.NO
    return Truth.YES if (stored == value) == (op == "is") else Truth.NO


@dataclass
class Suggestion:
    """What a medicine's rules (or its defaults) fill in for one patient."""

    dose: str = ""
    frequency: str = ""
    timing: str = ""
    duration: str = ""
    # The medicine's precautions, for the medicine's note.
    note: str = ""
    # How the dose was worked out, e.g. "15 mg/kg × 12 kg = 180 mg → 3.5 ml".
    explanation: str = ""
    warning: str = ""
    # Why there is no dose, e.g. "Record the weight to get a dose."
    message: str = ""
    # Labels of fields to record before a dose can be worked out.
    missing: list[str] = field(default_factory=list)
    rule_id: int | None = None
    rule_position: int | None = None
    rule_status: str = ""


def _weight_kg(facts: Facts) -> Decimal | None:
    weight = number_in(facts.visit.get(WEIGHT_FIELD), "kg")
    return Decimal(str(weight)) if weight else None


def _per_kg(drug, rule, weight: Decimal) -> tuple[str, str, str]:
    """(dose, explanation, message) for a dose per kg of weight."""
    mg = weight * rule.mg_per_kg
    worked = (
        f"{fmt(rule.mg_per_kg)} mg/kg × {fmt(weight)} kg = {fmt(mg.quantize(Decimal('0.1')))} mg"
    )
    if rule.max_mg is not None and mg > rule.max_mg:
        mg = rule.max_mg
        worked += f", at most {fmt(rule.max_mg)} mg"
    step = drug.round_to
    units = (mg / drug.mg_per_unit / step).to_integral_value(ROUND_HALF_UP) * step
    if rule.max_mg is not None and units * drug.mg_per_unit > rule.max_mg:
        units -= step
    unit = drug.dose_unit or "unit"
    if units <= 0:
        return "", worked, f"The dose is less than {fmt(step)} {unit}: work it out by hand."
    dose = f"{fmt(units)} {drug.dose_unit}".strip()
    return dose, f"{worked} → {dose} ({fmt(drug.mg_per_unit)} mg per {unit})", ""


def suggest(drug, rules: list, facts: Facts, settings: ClinicSettings) -> Suggestion:
    """The dose and the rest for one medicine, from the first rule that holds.

    Rules are exceptions to the medicine's usual dose: when none is about
    this patient, the usual dose applies. A rule that can't be checked
    because something isn't recorded stops here instead.

    `rules` are the rules to use, in order: the live ones in a visit, and
    drafts too when trying them on sample patients.
    """
    result = Suggestion(
        frequency=drug.frequency,
        timing=drug.timing,
        duration=drug.duration,
        note=drug.precautions,
    )
    for rule in rules:
        try:
            conditions = ConditionList.validate_python(rule.conditions)
            truths = [holds(c, facts, settings) for c in conditions]
        except ValidationError, KeyError, TypeError:
            result.message = f"Rule {rule.position} can't be read. Fix it on the medicines screen."
            return result
        if Truth.NO in truths:
            continue
        unknown = [c for c, t in zip(conditions, truths, strict=True) if t is Truth.UNKNOWN]
        if unknown:
            result.missing = sorted({_field_label(c.field, settings) for c in unknown})
            result.message = f"Record {', '.join(result.missing)} to get a dose."
            return result
        result.rule_id, result.rule_position, result.rule_status = (
            rule.pk,
            rule.position,
            rule.status,
        )
        result.warning = rule.warning
        result.frequency = rule.frequency or drug.frequency
        result.duration = rule.duration or drug.duration
        if rule.dose_text:
            result.dose = rule.dose_text
        elif rule.mg_per_kg is not None:
            weight = _weight_kg(facts)
            if weight is None:
                result.missing = [_field_label(f"visit.{WEIGHT_FIELD}", settings)]
                result.message = f"Record {result.missing[0]} to get a dose."
                return result
            result.dose, result.explanation, result.message = _per_kg(drug, rule, weight)
        return result
    # No rule is about this patient, so the medicine's usual dose applies.
    result.dose = drug.dose
    if drug.dose:
        result.explanation = "The medicine's usual dose."
    elif rules:
        result.message = "No rule fits this patient, and the medicine has no usual dose."
    return result


# Banned combinations -------------------------------------------------------


def ingredient_key(names: Iterable[str]) -> tuple[str, ...]:
    """Ingredient names compared without case or extra spaces, in a fixed order."""
    return tuple(sorted({" ".join(name.lower().split()) for name in names}))
