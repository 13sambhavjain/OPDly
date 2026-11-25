"""What a suggestion looks like, whoever made it (D-0017).

The extraction service is a separate program, and its providers will change. So
everything it sends is checked here against a fixed shape: a section, that
section's values as short text, and the piece of text it was read from. Nothing
else gets through.
"""

from datetime import date
from typing import Literal

from ninja import Schema
from pydantic import Field, model_validator

Section = Literal[
    "symptoms", "notes", "medicines", "precautions", "procedures", "tests", "date", "results"
]

# Each section's values, with the longest text each may hold. The first is the
# one a suggestion can't be without. They match the visit's rows (visits.schemas),
# so a suggestion can become a row.
SECTIONS: dict[str, dict[str, int]] = {
    "symptoms": {"name": 100, "duration": 50},
    "notes": {"text": 2000},
    "medicines": {
        "name": 200,
        "dose": 100,
        "frequency": 100,
        "timing": 100,
        "duration": 100,
        "note": 300,
    },
    "precautions": {"name": 200},
    "procedures": {"name": 200, "note": 300},
    "tests": {"name": 200, "note": 300},
    # Scans only: the date on the document (YYYY-MM-DD), and a test's result.
    "date": {"date": 10},
    "results": {"name": 200, "text": 2000},
}
# What fill from text may suggest: the parts of a visit.
VISIT_SECTIONS = ("symptoms", "notes", "medicines", "precautions", "procedures", "tests")
# Values that keep their line breaks.
MULTILINE = ("text",)
SOURCE_MAX = 300
MAX_SUGGESTIONS = 100


def in_order(section: str, values: dict) -> dict[str, str]:
    """The values in their section's order (name first). PostgreSQL keeps JSON
    keys in an order of its own, and screens show them in this one."""
    return {key: values.get(key, "") for key in SECTIONS[section]}


def clean_values(section: str, values: dict) -> dict[str, str]:
    """Only this section's values, as tidy text of an allowed length. Raises ValueError."""
    cleaned = {}
    for key, limit in SECTIONS[section].items():
        value = values.get(key, "")
        if not isinstance(value, str):
            raise ValueError(f"{section}.{key} must be text")
        if key in MULTILINE:
            value = "\n".join(" ".join(line.split()) for line in value.strip().splitlines())
        else:
            value = " ".join(value.split())
        cleaned[key] = value[:limit].strip()
    main = next(iter(SECTIONS[section]))
    if not cleaned[main]:
        raise ValueError(f"a {section} suggestion needs its {main}")
    if section == "date":
        try:
            date.fromisoformat(cleaned["date"])
        except ValueError:
            raise ValueError("a date must be written YYYY-MM-DD") from None
    return cleaned


class Suggestion(Schema):
    section: Section
    values: dict[str, str]
    # The piece of text or of the document this was read from.
    source: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def tidy(self):
        self.values = clean_values(self.section, self.values)
        self.source = " ".join(self.source.split())[:SOURCE_MAX]
        return self
