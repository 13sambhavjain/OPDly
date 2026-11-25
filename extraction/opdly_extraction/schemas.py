"""What passes between this service and the main backend."""

from typing import Literal

from pydantic import BaseModel, Field


class Hints(BaseModel):
    """Names on the clinic's lists, so what is read can be spelled the clinic's way."""

    symptoms: list[str] = Field(default_factory=list)
    medicines: list[str] = Field(default_factory=list)
    tests: list[str] = Field(default_factory=list)
    procedures: list[str] = Field(default_factory=list)


class JobFile(BaseModel):
    # A link to the file that works for a few minutes.
    url: str
    content_type: str
    # prescription, report or other: what the clinic said the document is.
    kind: str = "other"


class JobInput(BaseModel):
    id: int
    kind: Literal["text", "scan"]
    text: str = ""
    file: JobFile | None = None
    hints: Hints = Field(default_factory=Hints)


class Suggestion(BaseModel):
    """One suggested field. The backend checks every one again on arrival.

    Sections and their values:
    symptoms {name, duration} · notes {text} · medicines {name, dose, frequency,
    timing, duration, note} · precautions {name} · procedures {name, note} ·
    tests {name, note} · date {date: YYYY-MM-DD} · results {name, text}
    """

    section: str
    values: dict[str, str]
    # The piece of text or of the document it was read from.
    source: str = ""
