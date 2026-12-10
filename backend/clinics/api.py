from datetime import time
from decimal import Decimal

from django.conf import settings as django_settings
from django.http import HttpRequest
from ninja import Field, Router, Schema
from ninja.errors import HttpError
from pydantic import ValidationError

from accounts.models import Role, User
from accounts.permissions import ACTIONS, Action, can_see_cost
from accounts.security import doctor_auth, nurse_auth
from activity.log import changes, record
from billing.schemas import money
from live import events
from patients.models import Relation
from patients.schemas import RelationName

from .settings_schema import (
    ASSIST_SWITCHES,
    COPY_PARTS,
    WEEKDAYS,
    AssistSettings,
    AssistSwitch,
    ClinicSettings,
    ConditionDef,
    CopyPart,
    ExtraFieldSettings,
    FieldDef,
    ListSettings,
    MedicineSettings,
    OpdWindow,
    PatientCopySettings,
    PermissionSettings,
    RoleName,
    SamplePatient,
)

router = Router(tags=["clinic"], auth=nurse_auth)


def _part(clinic, part: str) -> dict:
    return getattr(clinic.get_settings(), part).model_dump(mode="json")


def _log_change(request: HttpRequest, part: str, before: dict) -> None:
    """A settings part in the activity log: which settings changed, to what (D-0018)."""
    changed = changes(before, _part(request.auth.clinic, part))
    if changed:
        record(request, "settings_changed", part=part, changed=changed)


class RelationOut(Schema):
    value: RelationName
    label: str


class VisitFormOut(Schema):
    """What the visit screen needs from the clinic's settings."""

    patient_fields: list[FieldDef]
    visit_fields: list[FieldDef]
    conditions: list[ConditionDef]
    symptoms: list[str]
    family_conditions: list[str]
    relations: list[RelationOut]
    # Whether the visit screen offers "fill from text" (D-0017).
    fill_from_text: bool


@router.get("/visit-form", response=VisitFormOut)
def visit_form(request: HttpRequest):
    settings = request.auth.clinic.get_settings()
    return VisitFormOut(
        patient_fields=settings.extra_fields.patient,
        visit_fields=settings.extra_fields.visit,
        conditions=settings.lists.conditions,
        symptoms=settings.lists.symptoms,
        family_conditions=settings.lists.family_conditions,
        relations=[RelationOut(value=value, label=label) for value, label in Relation.choices],
        fill_from_text=settings.assist.fill_from_text and bool(django_settings.EXTRACTION_QUEUE),
    )


class PermissionOut(Schema):
    action: Action
    label: str
    lowest_role: RoleName
    default: RoleName


class PermissionsIn(Schema):
    # Only the actions to change; the others keep their current setting.
    permissions: dict[Action, RoleName]


def _permissions(clinic) -> list[PermissionOut]:
    current = clinic.get_settings().permissions
    fields = PermissionSettings.model_fields
    return [
        PermissionOut(
            action=action,
            label=fields[action].description or action,
            lowest_role=getattr(current, action),
            default=fields[action].default,
        )
        for action in ACTIONS
    ]


@router.get("/permissions", response=list[PermissionOut])
def permissions(request: HttpRequest):
    """The lowest role allowed to do each action (D-0008, D-0010)."""
    return _permissions(request.auth.clinic)


@router.put("/permissions", response=list[PermissionOut], auth=doctor_auth)
def set_permissions(request: HttpRequest, data: PermissionsIn):
    """A doctor changes who may do what. The admin panel can change them too."""
    clinic = request.auth.clinic
    settings = dict(clinic.settings)
    before = _part(clinic, "permissions")
    settings["permissions"] = {**settings.get("permissions", {}), **data.permissions}
    try:
        clinic.settings = settings
        clinic.get_settings()
    except ValidationError as exc:
        raise HttpError(422, str(exc)) from exc
    clinic.save(update_fields=["settings"])
    _log_change(request, "permissions", before)
    events.settings_changed(clinic.pk)
    return _permissions(clinic)


class BillingSettingsOut(Schema):
    nurses_see_cost: bool
    # None: no consultation fee, or the user may not see costs (see fee_hidden).
    consultation_fee: Decimal | None
    fee_hidden: bool


class BillingSettingsIn(Schema):
    nurses_see_cost: bool
    # None: no consultation fee.
    consultation_fee: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)


def _billing(request: HttpRequest) -> BillingSettingsOut:
    current = request.auth.clinic.get_settings().billing
    fee = current.consultation_fee
    hidden = not can_see_cost(request.auth)
    return BillingSettingsOut(
        nurses_see_cost=current.nurses_see_cost,
        consultation_fee=None if hidden or fee is None else money(fee),
        fee_hidden=hidden,
    )


@router.get("/billing", response=BillingSettingsOut)
def billing_settings(request: HttpRequest):
    """Whether nurses see the cost, and the consultation fee (requirements §7)."""
    return _billing(request)


@router.put("/billing", response=BillingSettingsOut, auth=doctor_auth)
def set_billing_settings(request: HttpRequest, data: BillingSettingsIn):
    clinic = request.auth.clinic
    settings = dict(clinic.settings)
    before = _part(clinic, "billing")
    fee = data.consultation_fee
    settings["billing"] = {
        **settings.get("billing", {}),
        "nurses_see_cost": data.nurses_see_cost,
        "consultation_fee": str(fee) if fee is not None else None,
    }
    try:
        clinic.settings = settings
        clinic.get_settings()
    except ValidationError as exc:
        raise HttpError(422, str(exc)) from exc
    clinic.save(update_fields=["settings"])
    _log_change(request, "billing", before)
    events.settings_changed(clinic.pk)
    return _billing(request)


class CopyPartOut(Schema):
    part: CopyPart
    label: str
    # On the patient's copy.
    shown: bool
    default: bool


class PrintSettingsOut(Schema):
    header_lines: list[str]
    footer: str
    patient_copy: list[CopyPartOut]


class PrintSettingsIn(Schema):
    # Under the clinic's name, e.g. the address and phone. Empty lines are dropped.
    header_lines: list[str] = Field(default_factory=list, max_length=4)
    footer: str = Field(default="", max_length=300)
    # Only the parts to change; the others keep their current setting.
    patient_copy: dict[CopyPart, bool] = Field(default_factory=dict)


def _printing(clinic) -> PrintSettingsOut:
    current = clinic.get_settings().printing
    fields = PatientCopySettings.model_fields
    return PrintSettingsOut(
        header_lines=current.header_lines,
        footer=current.footer,
        patient_copy=[
            CopyPartOut(
                part=part,
                label=fields[part].description or part,
                shown=getattr(current.patient_copy, part),
                default=fields[part].default,
            )
            for part in COPY_PARTS
        ],
    )


@router.get("/printing", response=PrintSettingsOut)
def printing_settings(request: HttpRequest):
    """The letterhead, the footer, and what the patient's copy shows (requirements §8)."""
    return _printing(request.auth.clinic)


@router.put("/printing", response=PrintSettingsOut, auth=doctor_auth)
def set_printing_settings(request: HttpRequest, data: PrintSettingsIn):
    clinic = request.auth.clinic
    settings = dict(clinic.settings)
    before = _part(clinic, "printing")
    current = settings.get("printing", {})
    settings["printing"] = {
        **current,
        "header_lines": data.header_lines,
        "footer": data.footer,
        "patient_copy": {**current.get("patient_copy", {}), **data.patient_copy},
    }
    try:
        clinic.settings = settings
        tidy = clinic.get_settings().printing
    except ValidationError as exc:
        raise HttpError(422, str(exc)) from exc
    # Stored as tidied: blank lines dropped, spaces trimmed.
    settings["printing"]["header_lines"] = tidy.header_lines
    settings["printing"]["footer"] = tidy.footer
    clinic.save(update_fields=["settings"])
    _log_change(request, "printing", before)
    events.settings_changed(clinic.pk)
    return _printing(clinic)


class AssistSwitchOut(Schema):
    switch: AssistSwitch
    label: str
    on: bool
    default: bool


class AssistSettingsIn(Schema):
    # Only the switches to change; the others keep their current setting.
    switches: dict[AssistSwitch, bool]


def _assist(clinic) -> list[AssistSwitchOut]:
    current = clinic.get_settings().assist
    fields = AssistSettings.model_fields
    return [
        AssistSwitchOut(
            switch=switch,
            label=fields[switch].description or switch,
            on=getattr(current, switch),
            default=fields[switch].default,
        )
        for switch in ASSIST_SWITCHES
    ]


@router.get("/assist", response=list[AssistSwitchOut])
def assist_settings(request: HttpRequest):
    """The clinic's automatic help, each kind on or off (principle 2, D-0017)."""
    return _assist(request.auth.clinic)


@router.put("/assist", response=list[AssistSwitchOut], auth=doctor_auth)
def set_assist_settings(request: HttpRequest, data: AssistSettingsIn):
    clinic = request.auth.clinic
    settings = dict(clinic.settings)
    before = _part(clinic, "assist")
    settings["assist"] = {**settings.get("assist", {}), **data.switches}
    try:
        clinic.settings = settings
        clinic.get_settings()
    except ValidationError as exc:
        raise HttpError(422, str(exc)) from exc
    clinic.save(update_fields=["settings"])
    _log_change(request, "assist", before)
    events.settings_changed(clinic.pk)
    return _assist(clinic)


class StaffOut(Schema):
    id: int
    name: str
    role: str


@router.get("/staff", response=list[StaffOut])
def staff(request: HttpRequest):
    """The clinic's staff, to pass a patient or a section to (D-0014)."""
    people = User.objects.filter(
        clinic=request.auth.clinic, is_active=True, role__gte=Role.NURSE
    ).order_by("-role", "first_name", "username")
    return [StaffOut(id=u.pk, name=u.display_name, role=Role(u.role).label.lower()) for u in people]


# The rest of the clinic's settings (slice 10): the queue, fields, lists and
# medicine settings. A doctor changes each part as a whole on the Settings
# screen, and every change is checked before anything is saved.


def _problem(exc: ValidationError) -> str:
    """A settings error in a line the doctor can read."""
    found = []
    for error in exc.errors():
        where = " ".join(str(part) for part in error["loc"] if not isinstance(part, int))
        message = error["msg"].removeprefix("Value error, ")
        found.append(f"{where}: {message}" if where else message)
    return "; ".join(found)


def _save_parts(request: HttpRequest, parts: dict[str, dict], check=None) -> ClinicSettings:
    """Replace whole parts of the clinic's settings, after every check passes.

    `check(before, after)` raises HttpError for what the settings shape can't see
    by itself, such as a condition patients still have. A change that would stop
    a live dose rule working is refused, naming the rules (D-0012).
    """
    from medicines.services import broken_live_rules

    clinic = request.auth.clinic
    before = clinic.get_settings()
    stored = {**clinic.settings, **parts}
    try:
        after = ClinicSettings.model_validate(stored)
    except ValidationError as exc:
        raise HttpError(422, _problem(exc)) from None
    if check:
        check(before, after)
    broken = broken_live_rules(clinic, after)
    if broken:
        raise HttpError(
            409,
            "This would stop live dose rules working: "
            + "; ".join(broken)
            + ". Put them back to draft or change them first.",
        )
    clinic.settings = stored
    clinic.save(update_fields=["settings"])
    for part in parts:
        _log_change(request, part, getattr(before, part).model_dump(mode="json"))
    events.settings_changed(clinic.pk)
    return after


# The queue and joining -------------------------------------------------------


class QueueSettingsIO(Schema):
    """OPD hours, token resets and the patient form (requirements §1)."""

    # Each weekday's OPD windows, e.g. {"mon": [{"start": "09:00", "end": "13:00"}]}.
    # A day left out has no OPD.
    opd_hours: dict[str, list[OpdWindow]]
    # Token numbers restart at midnight, and also at each of these times.
    reset_times: list[time] = Field(default_factory=list, max_length=6)
    walk_ins_only_in_opd_hours: bool
    patient_status_page: bool
    phone_required: bool


def _queue(clinic) -> QueueSettingsIO:
    current = clinic.get_settings()
    return QueueSettingsIO(
        opd_hours={day: current.queue.opd_hours.get(day, []) for day in WEEKDAYS},
        reset_times=current.queue.reset_times,
        walk_ins_only_in_opd_hours=current.queue.walk_ins_only_in_opd_hours,
        patient_status_page=current.queue.patient_status_page,
        phone_required=current.patient_form.phone_required,
    )


@router.get("/queue", response=QueueSettingsIO)
def queue_settings(request: HttpRequest):
    """OPD hours, when token numbers restart, and what the patient form asks."""
    return _queue(request.auth.clinic)


@router.put("/queue", response=QueueSettingsIO, auth=doctor_auth)
def set_queue_settings(request: HttpRequest, data: QueueSettingsIO):
    for day, windows in data.opd_hours.items():
        ordered = sorted(windows, key=lambda w: w.start)
        if any(a.end > b.start for a, b in zip(ordered, ordered[1:], strict=False)):
            raise HttpError(422, f"The OPD windows on {day} overlap.")
    if len(set(data.reset_times)) != len(data.reset_times):
        raise HttpError(422, "A reset time is listed twice.")
    stored = request.auth.clinic.settings
    _save_parts(
        request,
        {
            "queue": {
                **stored.get("queue", {}),
                "opd_hours": {
                    day: [w.model_dump(mode="json") for w in sorted(ws, key=lambda w: w.start)]
                    for day, ws in data.opd_hours.items()
                },
                "reset_times": [t.isoformat() for t in sorted(data.reset_times)],
                "walk_ins_only_in_opd_hours": data.walk_ins_only_in_opd_hours,
                "patient_status_page": data.patient_status_page,
            },
            "patient_form": {
                **stored.get("patient_form", {}),
                "phone_required": data.phone_required,
            },
        },
    )
    return _queue(request.auth.clinic)


# Fields and lists ------------------------------------------------------------


def _kept_types(before: list[FieldDef], after: list[FieldDef], where: str) -> None:
    """A field keeps its type: values are stored under its key (D-0009)."""
    old = {f.key: f for f in before}
    for field in after:
        was = old.get(field.key)
        if was and was.type != field.type:
            raise HttpError(
                422,
                f"{where} '{was.label}' is a {was.type.replace('_', '/')} field, and a field "
                "can't change its type once it exists, because values are stored under it. "
                "Add a new field instead, and remove this one.",
            )


@router.get("/fields", response=ExtraFieldSettings)
def fields_settings(request: HttpRequest):
    """The clinic's own fields on the patient's record and at each visit (D-0001)."""
    return request.auth.clinic.get_settings().extra_fields


@router.put("/fields", response=ExtraFieldSettings, auth=doctor_auth)
def set_fields_settings(request: HttpRequest, data: ExtraFieldSettings):
    """Replace the clinic's fields. A removed field's values stay where they are."""

    def check(before: ClinicSettings, after: ClinicSettings):
        _kept_types(before.extra_fields.patient, after.extra_fields.patient, "The patient field")
        _kept_types(before.extra_fields.visit, after.extra_fields.visit, "The visit field")

    after = _save_parts(request, {"extra_fields": data.model_dump(mode="json")}, check)
    return after.extra_fields


@router.get("/lists", response=ListSettings)
def lists_settings(request: HttpRequest):
    """Special conditions, symptoms and family-history conditions the visit screen offers."""
    return request.auth.clinic.get_settings().lists


@router.put("/lists", response=ListSettings, auth=doctor_auth)
def set_lists_settings(request: HttpRequest, data: ListSettings):
    """Replace the lists. A condition patients still have stays on the list."""
    from patients.models import PatientCondition

    clinic = request.auth.clinic

    def check(before: ClinicSettings, after: ClinicSettings):
        kept = {c.key for c in after.lists.conditions}
        for condition in before.lists.conditions:
            if condition.key in kept:
                new = after.lists.condition(condition.key)
                _kept_types(condition.fields, new.fields, f"{condition.label}: the field")
                continue
            ongoing = PatientCondition.objects.filter(
                clinic=clinic, key=condition.key, ended_on__isnull=True
            ).count()
            if ongoing:
                patients = "1 patient has" if ongoing == 1 else f"{ongoing} patients have"
                raise HttpError(
                    422,
                    f"{patients} '{condition.label}' on their record, so it stays on the list. "
                    "End it on their records first.",
                )
            used = [
                s.label for s in after.medicines.sample_patients if condition.key in s.conditions
            ]
            if used:
                raise HttpError(
                    422,
                    f"The sample patients {', '.join(used)} have '{condition.label}'. "
                    "Change them first.",
                )

    after = _save_parts(request, {"lists": data.model_dump(mode="json")}, check)
    return after.lists


# Medicines -------------------------------------------------------------------


class MedicineSettingsIO(Schema):
    banned_combination_warning: bool
    # The made-up patients dose rules are tried on (D-0001).
    sample_patients: list[SamplePatient] = Field(min_length=1, max_length=20)


@router.get("/medicines", response=MedicineSettingsIO)
def medicine_settings(request: HttpRequest):
    """The banned-combination warning, and the sample patients rules are tried on."""
    current = request.auth.clinic.get_settings().medicines
    return MedicineSettingsIO(**current.model_dump())


@router.put("/medicines", response=MedicineSettingsIO, auth=doctor_auth)
def set_medicine_settings(request: HttpRequest, data: MedicineSettingsIO):
    def check(before: ClinicSettings, after: ClinicSettings):
        known = {c.key for c in after.lists.conditions}
        for sample in after.medicines.sample_patients:
            unknown = [key for key in sample.conditions if key not in known]
            if unknown:
                raise HttpError(
                    422, f"{sample.label}: {', '.join(unknown)} isn't on the conditions list."
                )
        labels = [s.label for s in after.medicines.sample_patients]
        if len(set(labels)) != len(labels):
            raise HttpError(422, "Two sample patients have the same name.")

    stored = MedicineSettings.model_validate(
        {**request.auth.clinic.settings.get("medicines", {}), **data.model_dump(mode="json")}
    )
    after = _save_parts(request, {"medicines": stored.model_dump(mode="json")}, check)
    return MedicineSettingsIO(**after.medicines.model_dump())
