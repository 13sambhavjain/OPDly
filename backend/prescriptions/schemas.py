from datetime import datetime

from ninja import Field, Schema
from pydantic import field_validator

from visits.schemas import Line, MedicineRow, OrderRow, ProcedureRow, TestRow

from .models import PrescriptionSet


class SetIn(Schema):
    name: Line = Field(min_length=1, max_length=100)
    tags: list[Line] = Field(default_factory=list, max_length=20)
    medicines: list[MedicineRow] = Field(default_factory=list, max_length=50)
    precautions: list[OrderRow] = Field(default_factory=list, max_length=50)
    procedures: list[ProcedureRow] = Field(default_factory=list, max_length=50)
    tests: list[TestRow] = Field(default_factory=list, max_length=50)

    @field_validator("tags")
    @classmethod
    def distinct_tags(cls, tags: list[str]) -> list[str]:
        """Without empty tags, and each tag once whatever its case."""
        seen, kept = set(), []
        for tag in tags:
            if tag and tag.lower() not in seen:
                seen.add(tag.lower())
                kept.append(tag[:100])
        return kept


class SetOut(SetIn):
    id: int
    created_by: str
    updated_at: datetime


def set_out(found: PrescriptionSet) -> SetOut:
    return SetOut(
        id=found.pk,
        name=found.name,
        tags=found.tags,
        medicines=found.medicines,
        precautions=found.precautions,
        procedures=found.procedures,
        tests=found.tests,
        created_by=found.created_by.display_name if found.created_by else "",
        updated_at=found.updated_at,
    )
