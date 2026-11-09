"""What goes on a printed visit: the patient's copy, the full record, a receipt (requirements §8).

Parts the clinic hides from the patient's copy are left out here, so they never
reach the page. The template only lays out what it is given.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

import segno

from accounts.models import User
from accounts.permissions import can_see_cost
from billing.services import bill_out
from clinics.models import Clinic
from clinics.settings_schema import COPY_PARTS, FieldDef, PatientCopySettings
from patients.models import Patient
from patients.schemas import ConditionOut, PatientHistory
from patients.services import age_display
from visits.models import Order, Visit

# The patient's copy leaves out what the clinic hides from it; the full record has it all.
Kind = Literal["patient_copy", "full_record"]
Earlier = Literal["none", "last", "last_3", "all"]

# How many earlier visits each choice prints. None: all of them.
EARLIER_COUNT: dict[str, int | None] = {"none": 0, "last": 1, "last_3": 3, "all": None}


class PrintError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass
class Options:
    kind: Kind = "patient_copy"
    earlier: Earlier = "none"
    prescription: bool = True
    receipt: bool = False


@dataclass
class Item:
    label: str
    value: str


@dataclass
class Row:
    name: str
    note: str = ""
    # Tests: the typed result.
    result: str = ""


@dataclass
class MedicineRow:
    name: str
    # The generic names with strengths, when the name doesn't already say them
    # (IMC Regulations 2002, 1.5).
    generic: str
    dose: str
    frequency: str
    timing: str
    duration: str
    note: str


@dataclass
class VisitPage:
    """One visit's sections, with hidden parts already left out."""

    on: date
    doctor_name: str
    finished: bool
    fields: list[Item] = field(default_factory=list)
    symptoms: list[str] = field(default_factory=list)
    symptoms_note: str = ""
    notes: str = ""
    medicines: list[MedicineRow] = field(default_factory=list)
    medicines_note: str = ""
    precautions: list[Row] = field(default_factory=list)
    precautions_note: str = ""
    procedures: list[Row] = field(default_factory=list)
    procedures_note: str = ""
    tests: list[Row] = field(default_factory=list)
    tests_note: str = ""

    @property
    def lists(self) -> list[tuple[str, list[Row], str]]:
        """The sections laid out as lists: (title, rows, note)."""
        return [
            ("Precautions", self.precautions, self.precautions_note),
            ("Procedures", self.procedures, self.procedures_note),
            ("Tests", self.tests, self.tests_note),
        ]

    @property
    def empty(self) -> bool:
        return not any(
            (
                self.fields,
                self.symptoms,
                self.symptoms_note,
                self.notes,
                self.medicines,
                self.medicines_note,
                self.precautions,
                self.precautions_note,
                self.procedures,
                self.procedures_note,
                self.tests,
                self.tests_note,
            )
        )


@dataclass
class Doctor:
    name: str
    qualifications: str
    # Empty when the doctor chose not to print it, or hasn't filled it in.
    registration: str


@dataclass
class ReceiptLine:
    name: str
    price: str


@dataclass
class Receipt:
    lines: list[ReceiptLine]
    # The difference when someone changed the total, e.g. "−₹70".
    adjustment: str
    total: str
    paid_on: str


@dataclass
class Document:
    title: str
    kind: Kind
    clinic_name: str
    header_lines: list[str]
    footer: str
    doctor: Doctor | None
    patient_name: str
    patient_age: str
    patient_gender: str
    patient_id: str
    patient_place: str
    qr: str
    printed_at: str
    visit: VisitPage | None
    conditions: list[str]
    family_history: list[str]
    patient_fields: list[Item]
    earlier: list[VisitPage]
    receipt: Receipt | None


# Text formats.


def date_text(value: date | datetime) -> str:
    """'8 Nov 2026'."""
    return f"{value.day} {value:%b %Y}"


def money_text(amount: Decimal) -> str:
    """Rupees in Indian grouping: '₹1,20,500', or '₹45.50' with paise."""
    sign = "−" if amount < 0 else ""
    amount = abs(Decimal(amount)).quantize(Decimal("0.01"))
    rupees, paise = divmod(amount, 1)
    digits = str(int(rupees))
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        digits = ",".join([head, *groups, tail]) if head else ",".join([*groups, tail])
    cents = f".{int(paise * 100):02d}" if paise else ""
    return f"{sign}₹{digits}{cents}"


def _number(value) -> str:
    return f"{value:g}" if isinstance(value, float) else str(value)


def value_text(definition: FieldDef | None, value) -> str:
    """A stored value as text: '62.5 kg', '38.2 °C', 'Yes', '18 Jul 2026', '130/85 mmHg'."""
    if value is None or value == "":
        return ""
    if isinstance(value, dict) and "value" in value:
        return f"{_number(value['value'])} {value.get('unit', '')}".strip()
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if definition is not None and definition.type == "date":
        try:
            return date_text(date.fromisoformat(str(value)))
        except ValueError:
            return str(value)
    unit = definition.units[0].unit if definition is not None and definition.units else ""
    return f"{_number(value)} {unit}".strip()


def _items(definitions: list[FieldDef], values: dict, patient_copy: bool) -> list[Item]:
    """The clinic's fields in its order. The full record also shows values of fields the
    clinic has since removed; the patient's copy leaves out fields marked off it."""
    known = {d.key for d in definitions}
    found = [
        Item(d.label, value_text(d, values[d.key]))
        for d in definitions
        if d.key in values and (d.on_patient_copy or not patient_copy)
    ]
    if not patient_copy:
        found += [Item(key, value_text(None, v)) for key, v in values.items() if key not in known]
    return [item for item in found if item.value]


def condition_text(condition: ConditionOut, clinic: Clinic) -> str:
    """'Drug allergy: Penicillin', 'Pregnancy: 14 w 2 d, due 12 May 2027'."""
    if condition.pregnancy:
        p = condition.pregnancy
        details = [f"{p.weeks} w {p.days} d, due {date_text(p.due_date)}"]
    else:
        definition = clinic.get_settings().lists.condition(condition.key)
        fields = definition.fields if definition else []
        details = [
            value_text(f, condition.values[f.key]) for f in fields if f.key in condition.values
        ]
    details = [d for d in details if d]
    text = f"{condition.label}: {', '.join(details)}" if details else condition.label
    if condition.note:
        text += f" ({condition.note})"
    if condition.ended_on:
        text += f", ended {date_text(condition.ended_on)}"
    return text


def _generic(order: Order) -> str:
    """The medicine's generic names and strengths, unless its name already has them."""
    drug = order.drug
    if drug is None or not drug.ingredients:
        return ""
    name = order.name.lower()
    if all(i.get("name", "").lower() in name for i in drug.ingredients):
        return ""
    return " + ".join(
        f"{i['name']} {i.get('strength', '')}".strip() for i in drug.ingredients if i.get("name")
    )


def _parts(clinic: Clinic, kind: Kind) -> PatientCopySettings:
    if kind == "full_record":
        return PatientCopySettings(**dict.fromkeys(COPY_PARTS, True))
    return clinic.get_settings().printing.patient_copy


def visit_page(visit: Visit, parts: PatientCopySettings, patient_copy: bool) -> VisitPage:
    clinic = visit.clinic
    settings = clinic.get_settings()
    orders = list(visit.orders.select_related("drug", "result"))
    by_kind = {kind: [o for o in orders if o.kind == kind] for kind in Order.Kind.values}

    def note(text: str) -> str:
        return text if parts.section_notes else ""

    def rows(kind: str, with_results: bool = False) -> list[Row]:
        return [
            Row(
                name=o.name,
                note=o.note,
                result=(
                    getattr(getattr(o, "result", None), "text", "")
                    if with_results and parts.test_results
                    else ""
                ),
            )
            for o in by_kind[kind]
        ]

    page = VisitPage(
        on=clinic.local_date(visit.started_at),
        doctor_name=visit.doctor.name_on_prints if visit.doctor else "",
        finished=visit.status == Visit.Status.COMPLETED,
    )
    if parts.visit_fields:
        page.fields = _items(settings.extra_fields.visit, visit.extra, patient_copy)
    if parts.symptoms:
        page.symptoms = [
            f"{s['name']} ({s['duration']})" if s.get("duration") else s["name"]
            for s in visit.symptoms
        ]
        page.symptoms_note = note(visit.symptoms_note)
    if parts.notes:
        page.notes = visit.notes
    if parts.medicines:
        page.medicines = [
            MedicineRow(
                name=o.name,
                generic=_generic(o),
                dose=o.dose,
                frequency=o.frequency,
                timing=o.timing,
                duration=o.duration,
                note=o.note,
            )
            for o in by_kind[Order.Kind.MEDICINE]
        ]
        page.medicines_note = note(visit.medicines_note)
    if parts.precautions:
        page.precautions = rows(Order.Kind.PRECAUTION)
        page.precautions_note = note(visit.precautions_note)
    if parts.procedures:
        page.procedures = rows(Order.Kind.PROCEDURE)
        page.procedures_note = note(visit.procedures_note)
    if parts.tests:
        page.tests = rows(Order.Kind.TEST, with_results=True)
        page.tests_note = note(visit.tests_note)
    return page


def _doctor(user: User | None) -> Doctor | None:
    if user is None:
        return None
    number = user.registration_number if user.print_registration else ""
    return Doctor(
        name=user.name_on_prints,
        qualifications=user.qualifications,
        registration=f"Reg. no. {number}" if number else "",
    )


def _receipt(visit: Visit, user: User) -> Receipt:
    bill = bill_out(visit, user)
    assert bill is not None  # The endpoint checks can_see_cost first.
    difference = bill.total - bill.calculated
    return Receipt(
        lines=[ReceiptLine(line.name, money_text(line.price)) for line in bill.lines],
        adjustment=money_text(difference) if difference else "",
        total=money_text(bill.total),
        paid_on=date_text(visit.clinic.local_date(bill.collected_at)) if bill.collected_at else "",
    )


def _qr(patient_id: str) -> str:
    """A QR code holding only the patient ID, so the next visit finds the record quickly
    (requirements §2). Nothing else about the patient is in it."""
    # make_qr: a full QR code. segno.make would pick a Micro QR for short text,
    # which most phone cameras can't read.
    return segno.make_qr(patient_id, error="m").svg_data_uri(scale=4, border=0, dark="#000")


def _earlier_visits(visit: Visit, earlier: Earlier) -> list[Visit]:
    count = EARLIER_COUNT[earlier]
    if count == 0:
        return []
    found = (
        Visit.objects.filter(
            clinic_id=visit.clinic_id,
            patient_id=visit.patient_id,
            status=Visit.Status.COMPLETED,
            started_at__lt=visit.started_at,
        )
        .select_related("doctor", "clinic")
        .order_by("-started_at")
    )
    return list(found if count is None else found[:count])


def document(visit: Visit, user: User, options: Options) -> Document:
    """Everything to print, for this user. Raises PrintError."""
    if not options.prescription and not options.receipt:
        raise PrintError(422, "Choose the prescription, the receipt, or both.")
    if options.receipt and not can_see_cost(user):
        raise PrintError(403, "You don't have permission to see the cost.")
    clinic: Clinic = visit.clinic
    settings = clinic.get_settings()
    patient: Patient = visit.patient
    patient_copy = options.kind == "patient_copy"
    parts = _parts(clinic, options.kind)
    on = clinic.local_date(visit.started_at)

    conditions: list[str] = []
    family: list[str] = []
    patient_fields: list[Item] = []
    page = None
    earlier: list[VisitPage] = []
    if options.prescription:
        history = PatientHistory(patient, clinic)
        found_conditions, found_family = history.on(on)
        if parts.conditions:
            conditions = [
                condition_text(c, clinic)
                for c in found_conditions
                # The patient's copy has the conditions ongoing on the visit's date.
                if not (patient_copy and c.ended_on)
            ]
        if parts.family_history:
            family = [
                f"{f.condition} ({f.relation_label.lower()})" + (f": {f.note}" if f.note else "")
                for f in found_family
            ]
        if parts.patient_fields:
            patient_fields = _items(settings.extra_fields.patient, patient.extra, patient_copy)
        page = visit_page(visit, parts, patient_copy)
        earlier = [
            visit_page(v, parts, patient_copy) for v in _earlier_visits(visit, options.earlier)
        ]

    kind = "Prescription" if options.prescription else "Receipt"
    now = clinic.local_now()
    return Document(
        title=f"{kind} · {patient.clinic_patient_id} · {date_text(on)}",
        kind=options.kind,
        clinic_name=clinic.name,
        header_lines=settings.printing.header_lines,
        footer=settings.printing.footer,
        doctor=_doctor(visit.doctor),
        patient_name=patient.name,
        patient_age=age_display(patient.date_of_birth, on, patient.dob_approximate),
        patient_gender=patient.get_gender_display(),
        patient_id=patient.clinic_patient_id,
        patient_place=patient.place,
        qr=_qr(patient.clinic_patient_id),
        printed_at=f"{date_text(now)}, {now:%H:%M}",
        visit=page,
        conditions=conditions,
        family_history=family,
        patient_fields=patient_fields,
        earlier=earlier,
        receipt=_receipt(visit, user) if options.receipt else None,
    )


def filename(visit: Visit) -> str:
    """'P-00012 2026-11-08.pdf': the patient ID and date, not the name."""
    on = visit.clinic.local_date(visit.started_at)
    return f"{visit.patient.clinic_patient_id} {on.isoformat()}.pdf"
