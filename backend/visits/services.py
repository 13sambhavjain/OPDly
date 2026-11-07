from catalogue.models import LabTest
from clinics.fields import FieldError, merge_values, missing_required
from medicines.models import Drug

from .models import Order, Visit
from .schemas import (
    MedicineItem,
    OrderItem,
    SymptomItem,
    TestItem,
    TestResultOut,
    VisitContent,
    VisitIn,
)

# Each order section of the visit screen and the kind of order it holds.
ORDER_SECTIONS = {
    "medicines": Order.Kind.MEDICINE,
    "precautions": Order.Kind.PRECAUTION,
    "procedures": Order.Kind.PROCEDURE,
    "tests": Order.Kind.TEST,
}
SECTION_NOTES = (
    "notes",
    "symptoms_note",
    "medicines_note",
    "precautions_note",
    "procedures_note",
    "tests_note",
)
MEDICINE_FIELDS = ("dose", "frequency", "timing", "duration")


def check_list_ids(clinic_id: int, medicines, tests):
    """Medicines and tests picked from a list must be on this clinic's list. Raises FieldError."""
    drug_ids = {m.drug_id for m in medicines if m.drug_id is not None}
    if Drug.objects.filter(clinic_id=clinic_id, pk__in=drug_ids).count() != len(drug_ids):
        raise FieldError("A medicine isn't on the clinic's list. Reload the page.")
    test_ids = {t.lab_test_id for t in tests if t.lab_test_id is not None}
    if LabTest.objects.filter(clinic_id=clinic_id, pk__in=test_ids).count() != len(test_ids):
        raise FieldError("A test isn't on the clinic's list. Reload the page.")


def results_out(orders: list[Order]) -> list[TestResultOut]:
    """Results of the tests among these orders. Load them with select_related("result")."""
    found = []
    for order in orders:
        result = getattr(order, "result", None) if order.kind == Order.Kind.TEST else None
        if result is not None:
            found.append(
                TestResultOut(
                    uid=order.uid,
                    text=result.text,
                    recorded_by=result.recorded_by.display_name,
                    recorded_at=result.recorded_at,
                )
            )
    return found


class StaleVersion(Exception):
    """The visit was saved from somewhere else since this edit started."""


def content_out(visit: Visit, orders: list[Order] | None = None) -> VisitContent:
    if orders is None:
        orders = list(visit.orders.all())
    by_kind = {kind: [o for o in orders if o.kind == kind] for kind in Order.Kind.values}
    return VisitContent(
        extra=visit.extra,
        symptoms=[SymptomItem(**s) for s in visit.symptoms],
        medicines=[
            MedicineItem(
                uid=o.uid,
                name=o.name,
                note=o.note,
                drug_id=o.drug_id,
                **{f: getattr(o, f) for f in MEDICINE_FIELDS},
            )
            for o in by_kind[Order.Kind.MEDICINE]
        ],
        tests=[
            TestItem(uid=o.uid, name=o.name, note=o.note, lab_test_id=o.lab_test_id)
            for o in by_kind[Order.Kind.TEST]
        ],
        **{
            section: [OrderItem(uid=o.uid, name=o.name, note=o.note) for o in by_kind[kind]]
            for section, kind in ORDER_SECTIONS.items()
            if kind in (Order.Kind.PRECAUTION, Order.Kind.PROCEDURE)
        },
        **{note: getattr(visit, note) for note in SECTION_NOTES},
    )


def _save_orders(visit: Visit, data: VisitIn):
    """Keep rows that are still there (matched by uid), add new ones, delete the rest."""
    existing = {o.uid: o for o in visit.orders.all()}
    for section, kind in ORDER_SECTIONS.items():
        for position, item in enumerate(getattr(data, section)):
            order = existing.pop(item.uid, None) or Order(
                clinic_id=visit.clinic_id, visit=visit, uid=item.uid
            )
            order.kind = kind
            order.position = position
            order.name = item.name
            order.note = item.note
            for field in MEDICINE_FIELDS:
                setattr(order, field, getattr(item, field, ""))
            order.drug_id = getattr(item, "drug_id", None)
            order.lab_test_id = getattr(item, "lab_test_id", None)
            order.save()
    Order.objects.filter(pk__in=[o.pk for o in existing.values()]).delete()


def save_content(visit: Visit, data: VisitIn, clinic_settings) -> None:
    """Replace what the doctor wrote. Raises StaleVersion or FieldError.

    `visit` must have been loaded with select_for_update, so two saves can't
    both pass the version check.
    """
    if visit.version != data.version:
        raise StaleVersion
    uids = [item.uid for section in ORDER_SECTIONS for item in getattr(data, section)]
    symptom_uids = [s.uid for s in data.symptoms]
    if len(uids) != len(set(uids)) or len(symptom_uids) != len(set(symptom_uids)):
        raise FieldError("Two rows have the same ID. Reload the page.")
    check_list_ids(visit.clinic_id, data.medicines, data.tests)
    visit.extra = merge_values(clinic_settings.extra_fields.visit, visit.extra, data.extra)
    visit.symptoms = [s.model_dump(mode="json") for s in data.symptoms]
    for note in SECTION_NOTES:
        setattr(visit, note, getattr(data, note).strip())
    visit.version += 1
    visit.save()
    _save_orders(visit, data)


def missing_before_finish(visit: Visit, clinic_settings) -> list[str]:
    """Required fields still empty, on the visit and on the patient's record."""
    fields = clinic_settings.extra_fields
    return missing_required(fields.visit, visit.extra) + missing_required(
        fields.patient, visit.patient.extra
    )
