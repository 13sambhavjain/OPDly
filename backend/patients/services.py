import re
from dataclasses import dataclass, field
from datetime import date

from django.contrib.postgres.search import TrigramSimilarity
from django.db.models import Q
from django.db.models.functions import Lower

from clinics.models import Clinic

from .models import Patient, PatientIdCounter

NAME_SIMILARITY_MIN = 0.3


def normalize_phone(raw: str) -> str:
    """Keep digits only, and drop a leading 0 or +91 from Indian numbers."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) > 10 and digits.startswith(("91", "0")):
        digits = digits[-10:]
    return digits


def next_clinic_patient_id(clinic: Clinic) -> str:
    """Give out the next patient ID, e.g. P-00042. Must run inside a transaction."""
    PatientIdCounter.objects.get_or_create(clinic=clinic)
    counter = PatientIdCounter.objects.select_for_update().get(clinic=clinic)
    counter.last_number += 1
    counter.save(update_fields=["last_number"])
    prefix = clinic.get_settings().patient_id_prefix
    return f"{prefix}-{counter.last_number:05d}"


def age_parts(dob: date, today: date) -> tuple[int, int, int]:
    """Whole years, months and days between a date of birth and today."""
    years = today.year - dob.year
    months = today.month - dob.month
    days = today.day - dob.day
    if days < 0:
        months -= 1
        prev_month_end = date(today.year, today.month, 1).toordinal() - 1
        days += date.fromordinal(prev_month_end).day
    if months < 0:
        years -= 1
        months += 12
    return years, months, days


def age_display(dob: date, today: date, approximate: bool = False) -> str:
    """'34 y', '1 y 4 m' under five, '8 m' under one, '12 d' under a month."""
    years, months, days = age_parts(dob, today)
    if years >= 5:
        text = f"{years} y"
    elif years >= 1:
        text = f"{years} y {months} m" if months else f"{years} y"
    elif months >= 1:
        text = f"{months} m"
    else:
        text = f"{max(days, 0)} d"
    return f"~{text}" if approximate else text


@dataclass
class MatchQuery:
    name: str
    date_of_birth: date | None = None
    dob_approximate: bool = False
    gender: str = ""
    place: str = ""
    phone: str = ""
    clinic_patient_id: str = ""


@dataclass
class Candidate:
    patient: Patient
    score: float
    reasons: list[str] = field(default_factory=list)


def find_candidates(clinic: Clinic, query: MatchQuery, limit: int = 5) -> list[Candidate]:
    """Possible earlier records for someone joining the queue, best first.

    Only staff see these, and a person always confirms the match (D-0002).
    """
    phone = normalize_phone(query.phone)
    entered_id = query.clinic_patient_id.strip().upper()
    name = query.name.strip().lower()

    matches = Q(similarity__gte=NAME_SIMILARITY_MIN)
    if phone:
        matches |= Q(phone=phone)
    if entered_id:
        matches |= Q(clinic_patient_id__iexact=entered_id)

    rows = (
        Patient.objects.filter(clinic=clinic)
        .annotate(similarity=TrigramSimilarity(Lower("name"), name))
        .filter(matches)
        .order_by("-similarity")[:50]
    )

    candidates = []
    for patient in rows:
        score = 0.0
        reasons = []
        if entered_id and patient.clinic_patient_id.upper() == entered_id:
            score += 3
            reasons.append("Patient ID entered")
        if phone and patient.phone == phone:
            score += 1.5
            reasons.append("Same phone")
        if patient.similarity >= NAME_SIMILARITY_MIN:
            score += patient.similarity * 2
            if patient.similarity >= 0.99:
                reasons.append("Same name")
            else:
                reasons.append(f"Similar name ({round(patient.similarity * 100)}%)")
        if query.date_of_birth:
            year_gap = abs(patient.date_of_birth.year - query.date_of_birth.year)
            either_approximate = query.dob_approximate or patient.dob_approximate
            if patient.date_of_birth == query.date_of_birth:
                score += 1
                reasons.append("Same date of birth")
            elif year_gap <= (3 if either_approximate else 1):
                score += 0.5
                reasons.append("Similar age")
            else:
                score -= 0.5
        if query.gender and patient.gender != query.gender:
            score -= 1
        if query.place and patient.place and query.place.strip().lower() == patient.place.lower():
            score += 0.3
            reasons.append("Same place")
        candidates.append(Candidate(patient=patient, score=round(score, 2), reasons=reasons))

    candidates = [c for c in candidates if c.score >= 1]
    candidates.sort(key=lambda c: c.score, reverse=True)
    return candidates[:limit]


def search_patients(clinic: Clinic, text: str, limit: int = 20):
    """Staff search by name, phone or patient ID."""
    text = text.strip()
    if not text:
        return Patient.objects.none()
    qs = Patient.objects.filter(clinic=clinic)
    if re.fullmatch(r"[\d\s+()-]{4,}", text):
        return qs.filter(phone__contains=normalize_phone(text)).order_by("name")[:limit]
    by_id = qs.filter(clinic_patient_id__iexact=text)
    if by_id.exists():
        return by_id
    return (
        qs.annotate(similarity=TrigramSimilarity(Lower("name"), text.lower()))
        .filter(Q(similarity__gte=0.2) | Q(name__icontains=text))
        .order_by("-similarity", "name")[:limit]
    )
