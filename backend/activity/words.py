"""Activity log entries in words, for the screens (D-0018).

An entry holds IDs, not what was written, so the rows, conditions and scans it
names are looked up now, in the clinic's current record. One that has since been
deleted is named as such: the log keeps that it happened, not what it said.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from uuid import UUID

from clinics.settings_schema import AssistSettings, PatientCopySettings, PermissionSettings
from handoffs.models import Handoff
from patients.models import FamilyHistory, Patient, PatientCondition, Relation
from scans.models import Scan
from visits.models import Order, Visit

SECTIONS = dict(Handoff.Section.choices)
SCAN_SECTIONS = {
    "symptoms": "Symptoms",
    "notes": "Notes",
    "medicines": "Medicines",
    "precautions": "Precautions",
    "procedures": "Procedures",
    "tests": "Tests",
    "date": "The document's date",
    "results": "A test result",
}
COPIES = {
    "this": "this visit",
    "last": "with the last visit",
    "last_3": "with the last 3 visits",
    "all": "with every earlier visit",
}
DONE_WORDS = {"medicine": "given", "procedure": "done", "precaution": "explained"}
PATIENT_DETAILS = {
    "name": "name",
    "date_of_birth": "date of birth",
    "dob_approximate": "date of birth",
    "gender": "gender",
    "place": "place",
    "phone": "phone",
}
SETTINGS_PARTS = {
    "permissions": "who may do what",
    "billing": "billing",
    "printing": "printing",
    "assist": "automatic help",
    "queue": "the queue",
    "patient_form": "the patient form",
    "extra_fields": "fields",
    "lists": "lists",
    "medicines": "medicines",
}
SETTINGS_LABELS = {
    "nurses_see_cost": "Nurses see the cost",
    "consultation_fee": "Consultation fee",
    "header_lines": "Lines under the clinic's name",
    "footer": "Footer",
    "reset_times": "Token numbers restart",
    "walk_ins_only_in_opd_hours": "Walk-ins only in OPD hours",
    "patient_status_page": "Patients' status page",
    "phone_required": "Phone number required",
    "patient": "Patient fields",
    "visit": "Visit fields",
    "conditions": "Special conditions",
    "symptoms": "Symptoms",
    "family_conditions": "Family history conditions",
    "banned_combination_warning": "Banned combination warning",
    "mg_per_unit": "mg per dose unit",
    "sample_patients": "Sample patients",
    "price": "Price",
    "is_active": "In use",
    "instructions": "Instructions",
    "name": "Name",
}
DAYS = {
    "mon": "Monday",
    "tue": "Tuesday",
    "wed": "Wednesday",
    "thu": "Thursday",
    "fri": "Friday",
    "sat": "Saturday",
    "sun": "Sunday",
}
for model in (PermissionSettings, AssistSettings):
    SETTINGS_LABELS |= {k: f.description or k for k, f in model.model_fields.items()}
COPY_PARTS = {
    k: f.description or k.replace("_", " ") for k, f in PatientCopySettings.model_fields.items()
}
PRINT_DETAILS = {
    "print_name": "name",
    "qualifications": "qualifications",
    "registration_number": "registration number",
    "print_registration": "whether the registration number is printed",
}


def money(amount) -> str:
    if amount is None:
        return "the total"
    value = Decimal(str(amount))
    return f"₹{value:,.0f}" if value == value.to_integral() else f"₹{value:,.2f}"


def _names(values) -> str:
    values = list(values)
    if len(values) <= 1:
        return "".join(values)
    return f"{', '.join(values[:-1])} and {values[-1]}"


@dataclass
class Lookups:
    """What the entries point at, as the clinic's record has it now."""

    orders: dict[tuple[int, str], Order] = field(default_factory=dict)
    conditions: dict[int, PatientCondition] = field(default_factory=dict)
    family: dict[int, FamilyHistory] = field(default_factory=dict)
    scans: dict[int, Scan] = field(default_factory=dict)
    patients: dict[int, Patient] = field(default_factory=dict)
    visits: set[int] = field(default_factory=set)
    patient_fields: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, clinic, entries: list[dict]) -> Lookups:
        found = cls()

        def ids(key: str, actions: tuple[str, ...]) -> set[int]:
            return {e["details"][key] for e in entries if e["action"] in actions}

        uids = {(e["visit"], e["details"]["uid"]) for e in entries if "uid" in e["details"]}
        if uids:
            orders = Order.objects.filter(
                clinic=clinic,
                visit_id__in={visit for visit, _ in uids},
                uid__in={UUID(uid) for _, uid in uids},
            ).only("visit_id", "uid", "name", "kind")
            found.orders = {(o.visit_id, str(o.uid)): o for o in orders}
        found.conditions = PatientCondition.objects.filter(
            clinic=clinic,
            pk__in=ids("condition", ("condition_added", "condition_changed")),
        ).in_bulk()
        found.family = FamilyHistory.objects.filter(
            clinic=clinic, pk__in=ids("entry", ("family_added",))
        ).in_bulk()
        found.scans = Scan.objects.filter(
            clinic=clinic,
            pk__in=ids("scan", ("scan_added", "scan_changed", "scan_field", "scan_read")),
        ).in_bulk()
        found.patients = Patient.objects.filter(
            clinic=clinic, pk__in={e["patient"] for e in entries if e.get("patient")}
        ).in_bulk()
        found.visits = set(
            Visit.objects.filter(
                clinic=clinic, pk__in={e["visit"] for e in entries if e.get("visit")}
            ).values_list("pk", flat=True)
        )
        found.patient_fields = {f.key: f.label for f in clinic.get_settings().extra_fields.patient}
        return found

    def row(self, entry: dict) -> str:
        order = self.orders.get((entry["visit"], entry["details"]["uid"]))
        return order.name if order else "a row since removed from the visit"

    def condition(self, condition_id: int) -> str | None:
        found = self.conditions.get(condition_id)
        return found.label if found else None

    def scan(self, scan_id: int) -> str | None:
        found = self.scans.get(scan_id)
        if found is None:
            return None
        return f"{found.get_kind_display()}{f' from {found.title}' if found.title else ''}"


def describe(entry: dict, found: Lookups) -> tuple[str, list[str]]:
    """What the entry says, as a phrase that follows the person's name, and any detail lines."""
    d = entry["details"]
    action = entry["action"]
    lines: list[str] = []
    match action:
        # Visits
        case "visit_started":
            text = "Started the visit" + (f" (token {d['token']})" if d.get("token") else "")
        case "visit_finished":
            text = "Finished the visit again" if d.get("again") else "Finished the visit"
            if d.get("handoff") == "nurses":
                text += f" and sent the patient to {d.get('to') or 'the nurses'}"
            elif d.get("handoff") == "patient":
                text += " and sent the patient home"
            if d.get("copy") in COPIES:
                lines.append(f"Patient's copy: {COPIES[d['copy']]}")
            lines += _written(d, "since it was reopened" if d.get("again") else "")
        case "visit_reopened":
            text = "Reopened the visit"
        case "visit_discarded":
            text = "Discarded the visit, before the checkup; the token went back to missed"
            lines += _written(d, "")
        case "result_set":
            verb = {"typed": "Typed", "changed": "Changed", "cleared": "Cleared"}[d["outcome"]]
            text = f"{verb} the result of {found.row(entry)}"
        case "task_done":
            order = found.orders.get((entry["visit"], d["uid"]))
            word = DONE_WORDS.get(order.kind, "done") if order else "done"
            text = f"Marked {found.row(entry)} {word}"
        case "task_undone":
            text = f"Took the done mark off {found.row(entry)}"
        # The bill
        case "bill_total":
            if d.get("calculated"):
                text = f"Put the total back to the calculated {money(d['total'])}"
            else:
                text = f"Changed the total to {money(d['total'])}"
        case "bill_locked":
            locked = f"Locked the total at {money(d['total'])}"
            text = locked if d["locked"] else "Unlocked the total"
        case "bill_collected":
            if d["collected"]:
                text = f"Marked {money(d['total'])} collected"
            else:
                text = "Took off the mark that the cash was collected"
        # Hand-offs and printing
        case "passed_on":
            what = "the patient" if d["section"] == "patient" else SECTIONS.get(d["section"], "")
            text = f"Passed {what} to {d.get('to') or 'all the nurses'}"
        case "handoff_done":
            what = "the patient" if d["section"] == "patient" else SECTIONS.get(d["section"], "")
            text = f"Marked {what} done" if d["done"] else f"Opened {what} again"
            if d.get("to"):
                text += f", passed to {d['to']}"
        case "printed":
            text = _printed(d)
        # The patient's record
        case "details_corrected":
            fields = sorted({PATIENT_DETAILS.get(f, f) for f in d["fields"]})
            text = f"Corrected the patient's {_names(fields)}"
        case "patient_fields":
            labels = [found.patient_fields.get(key, key) for key in d["fields"]]
            text = f"Changed the patient's {_names(labels)}"
        case "condition_added":
            label = found.condition(d["condition"])
            text = (
                f"Added the special condition {label}"
                if label
                else "Added a special condition, since deleted"
            )
        case "condition_changed":
            label = found.condition(d["condition"]) or "a special condition, since deleted"
            if d.get("ended") == "ended":
                text = f"Marked {label} ended"
            elif d.get("ended") == "ongoing":
                text = f"Marked {label} ongoing again"
            else:
                text = f"Changed {label}"
        case "condition_deleted":
            text = "Deleted a special condition"
        case "family_added":
            entry_now = found.family.get(d["entry"])
            text = (
                f"Added family history: {entry_now.condition} "
                f"({Relation(entry_now.relation).label.lower()})"
                if entry_now
                else "Added family history, since deleted"
            )
        case "family_deleted":
            text = "Deleted a family history entry"
        # Scans
        case "scan_added" | "scan_changed":
            verb = "Added a scan" if action == "scan_added" else "Changed the details of a scan"
            scan = found.scan(d["scan"])
            text = f"{verb}: {scan}" if scan else f"{verb}, since deleted"
        case "scan_deleted":
            text = "Deleted a scan"
        case "scan_field":
            verb = {"confirmed": "Confirmed", "corrected": "Corrected", "rejected": "Rejected"}
            section = SCAN_SECTIONS.get(d["section"], d["section"]).lower()
            text = f"{verb[d['outcome']]} {section} read from a scan"
            if (scan := found.scan(d["scan"])) is not None:
                text += f": {scan}"
        case "scan_read":
            text = "Asked for a scan to be read again"
        # The queue
        case "walk_in":
            text = f"Added a walk-in, token {d['token']}"
        case "matched":
            if d.get("new"):
                text = f"Made a new patient record for token {d['token']}"
            else:
                text = f"Matched token {d['token']} to the patient's record"
        case "joining":
            text = {
                "open": "Opened QR joining for the day",
                "closed": "Closed QR joining for the day",
                "auto": "Put QR joining back on the OPD hours",
            }[d["mode"]]
        # Logins and settings
        case "login":
            text = "Logged in"
        case "login_failed":
            text = "Failed to log in: wrong password"
        case "logout":
            text = "Logged out"
        case "logout_others":
            text = "Logged out their other devices"
        case "settings_changed":
            text = f"Changed the settings for {SETTINGS_PARTS.get(d['part'], d['part'])}"
            # Sorted here: PostgreSQL's jsonb doesn't keep the order keys were written in.
            lines += [_setting(key, value) for key, value in sorted(d["changed"].items())]
        case "print_details":
            fields = _names(PRINT_DETAILS[f] for f in d["fields"])
            text = f"Changed their details on prints: {fields}"
        case "rule_status":
            if d["status"] == "live":
                text = f"Made a dose rule of {d['drug']} live"
            else:
                text = f"Put a dose rule of {d['drug']} back to {d['status']}"
        case "drug_saved":
            verb = "Added the medicine" if d.get("new") else "Changed the medicine"
            text = f"{verb} {d['drug']}"
            lines += [_setting(key, value) for key, value in sorted(d.get("changed", {}).items())]
            if d.get("to_draft"):
                lines.append(f"Its strength changed: {_rules(d['to_draft'])} back to draft")
        case "rule_saved":
            if d.get("new"):
                text = f"Added a dose rule to {d['drug']}, as a draft"
            elif d.get("to_draft"):
                text = f"Changed a live dose rule of {d['drug']}: back to draft"
            else:
                text = f"Changed a dose rule of {d['drug']}"
        case "rule_deleted":
            kind = "live dose rule" if d.get("was_live") else "dose rule"
            text = f"Deleted a {kind} of {d['drug']}"
        case "rules_reordered":
            text = f"Put the dose rules of {d['drug']} in a new order"
            if d.get("to_draft"):
                lines.append(f"{_rules(d['to_draft']).capitalize()} back to draft")
        case "item_saved":
            verb = "Added the" if d.get("new") else "Changed the"
            text = f"{verb} {d['kind']} {d['name']}"
            lines += [_setting(key, value) for key, value in sorted(d.get("changed", {}).items())]
        case "set_saved":
            verb = "Made" if d.get("new") else "Changed"
            text = f"{verb} the prescription set {d['name']}"
        case "set_deleted":
            text = f"Deleted the prescription set {d['name']}"
        case _:
            text = action.replace("_", " ").capitalize()
    return text, lines


def _written(details: dict, since: str) -> list[str]:
    """Who wrote in which section, from the visit's running list (visits.services)."""
    written = details.get("written") or {}
    if not written:
        return []
    head = f"Written in {since}:" if since else "Written in:"
    # In the visit screen's order, whatever order the stored keys came back in.
    return [head] + [
        f"{label}: {_names(written[section])}"
        for section, label in SECTIONS.items()
        if written.get(section)
    ]


def _printed(d: dict) -> str:
    verb = "Downloaded" if d.get("download") else "Printed"
    if d.get("prescription", True):
        what = "the full record" if d.get("kind") == "full_record" else "the patient's copy"
        if d.get("earlier") not in (None, "none"):
            what += " with earlier visits"
        if d.get("receipt"):
            what += " and the receipt"
    else:
        what = "the receipt"
    return f"{verb} {what}"


def _rules(count: int) -> str:
    return "1 live rule" if count == 1 else f"{count} live rules"


def _setting(key: str, value) -> str:
    if key.startswith("patient_copy."):
        part = COPY_PARTS.get(key.removeprefix("patient_copy."), key)
        return f"Patient's copy shows {part}: {'yes' if value else 'no'}"
    if key.startswith("opd_hours."):
        return f"OPD hours on {DAYS.get(key.removeprefix('opd_hours.'), key)}: changed"
    label = SETTINGS_LABELS.get(key, key.replace("_", " ").capitalize())
    if isinstance(value, bool):
        return f"{label}: {'on' if value else 'off'}"
    if value is None:
        return f"{label}: none"
    if key in ("consultation_fee", "price"):
        return f"{label}: {money(value)}"
    return f"{label}: {value}"
