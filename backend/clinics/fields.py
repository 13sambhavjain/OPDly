"""Values of clinic-defined fields: checking them, and the built-in calculations.

Values are stored as JSON by field key: numbers as numbers, or as
{"value": 37.8, "unit": "°C"} when the field has units (D-0009); dates as
yyyy-mm-dd strings, yes/no as true/false, text and choices as strings.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from .settings_schema import FieldDef
from .units import convert

MAX_TEXT = 500


class Measurement(BaseModel):
    """A number recorded in one of its field's units."""

    model_config = ConfigDict(strict=True, extra="forbid")

    value: int | float
    unit: str


# How a value travels in the API. Pydantic keeps each JSON type as it is.
type FieldValue = bool | int | float | str | Measurement


class FieldError(ValueError):
    """A value that doesn't fit its field. The message is shown to staff as it is."""


def _range_text(low: float | None, high: float | None, unit: str) -> str:
    """'between 0.3 and 300 kg', 'at least 1', 'at most 100 %'."""
    unit = f" {unit}" if unit else ""
    if low is not None and high is not None:
        return f"between {low:g} and {high:g}{unit}"
    if low is not None:
        return f"at least {low:g}{unit}"
    return f"at most {high:g}{unit}"


def _check_number(label: str, value: Any, low: float | None, high: float | None, unit: str = ""):
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise FieldError(f"{label} must be a number.")
    if (low is not None and value < low) or (high is not None and value > high):
        raise FieldError(f"{label} must be {_range_text(low, high, unit)}.")


def _clean_measurement(field: FieldDef, value: Any) -> dict:
    if isinstance(value, dict):
        try:
            value = Measurement.model_validate(value)
        except ValidationError:
            raise FieldError(f"{field.label} must be a number with its unit.") from None
    if not isinstance(value, Measurement):
        raise FieldError(f"{field.label} needs a unit.")
    unit = field.unit_def(value.unit)
    if unit is None:
        units = ", ".join(u.unit for u in field.units)
        raise FieldError(f"{field.label} must be in {units}.")
    _check_number(field.label, value.value, unit.min_value, unit.max_value, unit.unit)
    return value.model_dump()


def clean_value(field: FieldDef, value: Any) -> Any:
    """The value to store, or None when it is empty. Raises FieldError."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    label = field.label
    match field.type:
        case "number" if field.units:
            return _clean_measurement(field, value)
        case "number":
            _check_number(label, value, field.min_value, field.max_value)
            return value
        case "yes_no":
            if not isinstance(value, bool):
                raise FieldError(f"{label} must be yes or no.")
            return value
        case "date":
            try:
                return date.fromisoformat(str(value)).isoformat()
            except ValueError:
                raise FieldError(f"{label} must be a date.") from None
        case "choice":
            if value not in field.options:
                raise FieldError(f"{label} must be one of: {', '.join(field.options)}.")
            return value
        case _:
            if not isinstance(value, str):
                raise FieldError(f"{label} must be text.")
            text = value.strip()
            if len(text) > MAX_TEXT:
                raise FieldError(f"{label} is too long.")
            return text


def merge_values(fields: list[FieldDef], stored: dict, incoming: dict) -> dict:
    """Apply incoming values for the clinic's current fields.

    A field missing from `incoming`, or sent empty, is cleared. Values stored
    for fields the clinic has since removed are kept as they are.
    """
    by_key = {f.key: f for f in fields}
    unknown = sorted(set(incoming) - set(by_key))
    if unknown:
        raise FieldError(f"Unknown field: {', '.join(unknown)}.")
    merged = {key: value for key, value in stored.items() if key not in by_key}
    for key, field in by_key.items():
        value = clean_value(field, incoming.get(key))
        if value is not None:
            merged[key] = value
    return merged


def number_in(stored: Any, unit: str) -> float | None:
    """A stored number in the given unit, or None when there is none or it doesn't convert.

    A number stored without a unit is returned as it is.
    """
    if isinstance(stored, dict):
        try:
            return convert(stored["value"], stored["unit"], unit)
        except KeyError, ValueError:
            return None
    if isinstance(stored, bool) or not isinstance(stored, int | float):
        return None
    return stored


def missing_required(fields: list[FieldDef], values: dict) -> list[str]:
    """Labels of required fields that have no value."""
    return [f.label for f in fields if f.required and values.get(f.key) is None]


# Naegele's rule: the due date is 280 days after the first day of the last period.
PREGNANCY_DAYS = 280
OVERDUE_WEEKS = 42


@dataclass
class Pregnancy:
    lmp: date
    weeks: int
    days: int
    due_date: date
    warning: str


def pregnancy_from_lmp(lmp: date, today: date) -> Pregnancy:
    """Weeks and days of pregnancy, and the due date, counted from the LMP."""
    elapsed = (today - lmp).days
    warning = ""
    if elapsed < 0:
        warning = "The LMP date is in the future."
    elif elapsed > OVERDUE_WEEKS * 7:
        warning = f"Over {OVERDUE_WEEKS} weeks: check the LMP, or mark the pregnancy ended."
    weeks, days = divmod(max(elapsed, 0), 7)
    return Pregnancy(
        lmp=lmp,
        weeks=weeks,
        days=days,
        due_date=lmp + timedelta(days=PREGNANCY_DAYS),
        warning=warning,
    )
