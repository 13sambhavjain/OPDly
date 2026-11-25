from catalogue.models import LabTest, Procedure
from clinics.fields import FieldError, merge_values, missing_required
from handoffs.services import reopen_handoffs
from medicines.models import Drug

from .models import Order, Visit
from .schemas import (
    MedicineItem,
    OrderItem,
    ProcedureItem,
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


def check_list_ids(clinic_id: int, medicines, tests, procedures=()):
    """Rows picked from a list must be on this clinic's list. Raises FieldError."""
    for rows, key, model, what in (
        (medicines, "drug_id", Drug, "A medicine"),
        (tests, "lab_test_id", LabTest, "A test"),
        (procedures, "procedure_id", Procedure, "A procedure"),
    ):
        ids = {getattr(r, key) for r in rows if getattr(r, key) is not None}
        if model.objects.filter(clinic_id=clinic_id, pk__in=ids).count() != len(ids):
            raise FieldError(f"{what} isn't on the clinic's list. Reload the page.")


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
        procedures=[
            ProcedureItem(uid=o.uid, name=o.name, note=o.note, procedure_id=o.procedure_id)
            for o in by_kind[Order.Kind.PROCEDURE]
        ],
        precautions=[
            OrderItem(uid=o.uid, name=o.name, note=o.note) for o in by_kind[Order.Kind.PRECAUTION]
        ],
        **{note: getattr(visit, note) for note in SECTION_NOTES},
    )


LIST_LINKS = ("drug_id", "lab_test_id", "procedure_id")
# What a save writes on a row it keeps. A task's done mark and the price
# copied at finishing aren't part of what the web app sends.
SAVED_FIELDS = ["kind", "position", "name", "note", *MEDICINE_FIELDS, *LIST_LINKS, "price"]
# What a task is about. Changing any of these on a row marked done takes the mark off.
TASK_FIELDS = ("name", "note", *MEDICINE_FIELDS)
DONE_FIELDS = ["done_at", "done_by", "changed_after_done"]


def _save_orders(visit: Visit, data: VisitIn):
    """Keep rows that are still there (matched by uid), add new ones, delete the rest.

    A task marked done whose row changes is no longer done, and is flagged as
    changed, so the nurse does it again (D-0014).
    """
    existing = {o.uid: o for o in visit.orders.all()}
    undone_kinds = set()
    for section, kind in ORDER_SECTIONS.items():
        for position, item in enumerate(getattr(data, section)):
            order = existing.pop(item.uid, None)
            is_new = order is None
            if is_new:
                order = Order(clinic_id=visit.clinic_id, visit=visit, uid=item.uid)
            links = tuple(getattr(order, key) for key in LIST_LINKS)
            before = tuple(getattr(order, field) for field in TASK_FIELDS)
            order.kind = kind
            order.position = position
            order.name = item.name
            order.note = item.note
            for field in MEDICINE_FIELDS:
                setattr(order, field, getattr(item, field, ""))
            for key in LIST_LINKS:
                setattr(order, key, getattr(item, key, None))
            # A row now pointing at another list item loses the price copied for the old one.
            if links != tuple(getattr(order, key) for key in LIST_LINKS):
                order.price = None
            fields = [*SAVED_FIELDS, "updated_at"]
            if order.done_at and before != tuple(getattr(order, f) for f in TASK_FIELDS):
                order.done_at, order.done_by, order.changed_after_done = None, None, True
                fields += DONE_FIELDS
                undone_kinds.add(kind)
            if is_new:
                order.save()
            else:
                order.save(update_fields=fields)
    Order.objects.filter(pk__in=[o.pk for o in existing.values()]).delete()
    if undone_kinds:
        reopen_handoffs(visit, undone_kinds)


def by_section(content: VisitContent) -> dict[str, object]:
    """A visit's content cut into the sections of the visit screen (live.editing.Section)."""
    c = content.model_dump(mode="json")
    return {
        "details": c["extra"],
        "symptoms": [c["symptoms"], c["symptoms_note"]],
        "notes": c["notes"],
        **{section: [c[section], c[f"{section}_note"]] for section in ORDER_SECTIONS},
    }


def save_content(visit: Visit, data: VisitIn, clinic_settings, user) -> None:
    """Replace what the doctor wrote. Raises StaleVersion or FieldError.

    `visit` must have been loaded with select_for_update, so two saves can't
    both pass the version check. The sections `user` changed join the visit's
    `written_by`.
    """
    if visit.version != data.version:
        raise StaleVersion
    uids = [item.uid for section in ORDER_SECTIONS for item in getattr(data, section)]
    symptom_uids = [s.uid for s in data.symptoms]
    if len(uids) != len(set(uids)) or len(symptom_uids) != len(set(symptom_uids)):
        raise FieldError("Two rows have the same ID. Reload the page.")
    check_list_ids(visit.clinic_id, data.medicines, data.tests, data.procedures)
    before = by_section(content_out(visit))
    visit.extra = merge_values(clinic_settings.extra_fields.visit, visit.extra, data.extra)
    visit.symptoms = [s.model_dump(mode="json") for s in data.symptoms]
    for note in SECTION_NOTES:
        setattr(visit, note, getattr(data, note).strip())
    visit.version += 1
    visit.save()
    _save_orders(visit, data)
    after = by_section(content_out(visit))
    changed = [section for section in after if after[section] != before[section]]
    if changed:
        written = dict(visit.written_by)
        for section in changed:
            if user.pk not in written.get(section, []):
                written[section] = [*written.get(section, []), user.pk]
        visit.written_by = written
        visit.save(update_fields=["written_by"])


def missing_before_finish(visit: Visit, clinic_settings) -> list[str]:
    """Required fields still empty, on the visit and on the patient's record."""
    fields = clinic_settings.extra_fields
    return missing_required(fields.visit, visit.extra) + missing_required(
        fields.patient, visit.patient.extra
    )
