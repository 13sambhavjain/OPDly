"""Values of clinic-defined fields: checking them, and the built-in calculations.

Values are stored as JSON by field key: numbers as numbers, dates as
yyyy-mm-dd strings, yes/no as true/false, text and choices as strings.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from .settings_schema import FieldDef

MAX_TEXT = 500

# How a value travels in the API. Pydantic keeps each JSON type as it is.
type FieldValue = bool | int | float | str


class FieldError(ValueError):
    """A value that doesn't fit its field. The message is shown to staff as it is."""


def _range_text(field: FieldDef) -> str:
    """'between 0.3 and 300 kg', 'at least 1', 'at most 100 %'."""
    unit = f" {field.unit}" if field.unit else ""
    low, high = field.min_value, field.max_value
    if low is not None and high is not None:
        return f"between {low:g} and {high:g}{unit}"
    if low is not None:
        return f"at least {low:g}{unit}"
    return f"at most {high:g}{unit}"


def clean_value(field: FieldDef, value: Any) -> Any:
    """The value to store, or None when it is empty. Raises FieldError."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    label = field.label
    match field.type:
        case "number":
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise FieldError(f"{label} must be a number.")
            low, high = field.min_value, field.max_value
            if (low is not None and value < low) or (high is not None and value > high):
                raise FieldError(f"{label} must be {_range_text(field)}.")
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
