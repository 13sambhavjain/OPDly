from decimal import Decimal

from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Router, Status
from ninja.errors import HttpError

from accounts.permissions import can_see_cost
from accounts.security import doctor_auth, nurse_auth
from activity.log import changes, record
from live import events

from .models import DoseRule, Drug
from .rules import ConditionList, Facts, check_rule, suggest
from .schemas import (
    DrugDetailOut,
    DrugIn,
    DrugOut,
    RuleIn,
    RuleOrderIn,
    RuleOut,
    RuleSavedOut,
    RuleStatusIn,
    TryIn,
    TryOut,
    drug_out,
    rule_out,
    suggestion_out,
)
from .services import banned_matches, rules_by_drug

router = Router(tags=["medicines"], auth=nurse_auth)


@router.get("/drugs", response=list[DrugOut])
def list_drugs(request: HttpRequest, include_inactive: bool = False):
    """The clinic's medicines. Visits offer the active ones."""
    clinic = request.auth.clinic
    drugs = Drug.objects.filter(clinic=clinic)
    if not include_inactive:
        drugs = drugs.filter(is_active=True)
    drugs = list(drugs)
    rules = rules_by_drug(drugs, live_only=False)
    banned = banned_matches(drugs, clinic.get_settings())
    prices = can_see_cost(request.auth)
    return [drug_out(d, rules[d.pk], banned.get(d.pk), prices) for d in drugs]


def _drug(request: HttpRequest, drug_id: int) -> Drug:
    return get_object_or_404(Drug, pk=drug_id, clinic=request.auth.clinic)


@router.get("/drugs/{drug_id}", response=DrugDetailOut)
def get_drug(request: HttpRequest, drug_id: int):
    """A medicine with its dose rules, in words."""
    clinic = request.auth.clinic
    settings = clinic.get_settings()
    drug = _drug(request, drug_id)
    rules = rules_by_drug([drug], live_only=False)[drug.pk]
    banned = banned_matches([drug], settings).get(drug.pk)
    return DrugDetailOut(
        **drug_out(drug, rules, banned, can_see_cost(request.auth)).model_dump(),
        rules=[rule_out(r, settings) for r in rules],
    )


@router.post("/drugs/{drug_id}/try", response=list[TryOut])
def try_rules(request: HttpRequest, drug_id: int, data: TryIn):
    """Try a medicine's rules, drafts included, on sample patients (D-0001).

    Nothing is saved. Visits only ever use live rules.
    """
    settings = request.auth.clinic.get_settings()
    drug = _drug(request, drug_id)
    rules = rules_by_drug([drug], live_only=False)[drug.pk]
    samples = data.samples if data.samples is not None else settings.medicines.sample_patients
    return [
        TryOut(
            sample=s, suggestion=suggestion_out(suggest(drug, rules, Facts.for_sample(s), settings))
        )
        for s in samples
    ]


@router.put("/rules/{rule_id}/status", response=RuleOut, auth=doctor_auth)
def set_rule_status(request: HttpRequest, rule_id: int, data: RuleStatusIn):
    """Make a rule live after trying it, or take it back to draft. Doctors only."""
    settings = request.auth.clinic.get_settings()
    rule = get_object_or_404(
        DoseRule.objects.select_related("drug"), pk=rule_id, clinic=request.auth.clinic
    )
    if data.status == DoseRule.Status.LIVE:
        try:
            check_rule(rule, settings)
        except ValueError as exc:
            raise HttpError(422, f"Fix the rule before it goes live: {exc}") from None
    if rule.status != data.status:
        record(request, "rule_status", rule=rule.pk, drug=rule.drug.name, status=data.status)
    rule.status = data.status
    rule.updated_by = request.auth
    rule.save(update_fields=["status", "updated_by", "updated_at"])
    return rule_out(rule, settings)


# Editing the list and the rules (slice 10). Doctors only. -------------------


def _detail(request: HttpRequest, drug: Drug) -> DrugDetailOut:
    return get_drug(request, drug.pk)


def _plain(number) -> str | None:
    """12.50 and 12.5 compare as the same: "12.5"."""
    return None if number is None else format(Decimal(number).normalize(), "f")


def _drug_values(drug: Drug) -> dict:
    """What the activity log compares when a medicine changes: no clinical content."""
    return {
        "name": drug.name,
        "price": _plain(drug.price),
        "is_active": drug.is_active,
        "usual dose": " ".join(filter(None, [drug.dose, drug.frequency, drug.duration])),
        "mg_per_unit": _plain(drug.mg_per_unit),
    }


def _same_name(model, clinic, name: str, pk: int | None) -> bool:
    return model.objects.filter(clinic=clinic, name__iexact=name.strip()).exclude(pk=pk).exists()


def _save_drug(request: HttpRequest, drug: Drug, data: DrugIn) -> DrugDetailOut:
    clinic = request.auth.clinic
    new = drug.pk is None
    if _same_name(Drug, clinic, data.name, drug.pk):
        raise HttpError(409, f"There is already a medicine called {data.name.strip()}.")
    before = {} if new else _drug_values(drug)
    old_strength = (drug.mg_per_unit, drug.round_to)
    for name, value in data.model_dump().items():
        setattr(drug, name, value.strip() if isinstance(value, str) else value)
    drug.ingredients = [i.model_dump() for i in data.ingredients]
    drug.save()
    # A per-kg rule's dose comes from the strength: a live one has to be tried again.
    to_draft = 0
    if not new and old_strength != (drug.mg_per_unit, drug.round_to):
        to_draft = DoseRule.objects.filter(
            drug=drug, status=DoseRule.Status.LIVE, mg_per_kg__isnull=False
        ).update(status=DoseRule.Status.DRAFT, updated_by=request.auth)
    changed = changes(before, _drug_values(drug)) if not new else {}
    if new or changed or to_draft:
        record(request, "drug_saved", drug=drug.name, new=new, changed=changed, to_draft=to_draft)
    events.settings_changed(clinic.pk)
    return _detail(request, drug)


@router.post("/drugs", response=DrugDetailOut, auth=doctor_auth)
def add_drug(request: HttpRequest, data: DrugIn):
    """Add a medicine to the clinic's list."""
    return _save_drug(request, Drug(clinic=request.auth.clinic), data)


@router.put("/drugs/{drug_id}", response=DrugDetailOut, auth=doctor_auth)
def change_drug(request: HttpRequest, drug_id: int, data: DrugIn):
    """Change a medicine, or turn it off. Visits that used it keep what they wrote.

    A change to its strength puts its live per-kg rules back to draft.
    """
    return _save_drug(request, _drug(request, drug_id), data)


def _number(value) -> Decimal | None:
    return None if value is None else Decimal(value).quantize(Decimal("0.001"))


def _apply_rule(rule: DoseRule, data: RuleIn) -> None:
    """Set only what really changed, so an unchanged live rule stays live."""
    conditions = [c.model_dump() for c in data.conditions]
    try:
        old = ConditionList.validate_python(rule.conditions or [])
    except ValueError:
        old = None
    if old != data.conditions:
        rule.conditions = conditions
    for name in ("mg_per_kg", "max_mg"):
        if _number(getattr(rule, name)) != _number(getattr(data, name)):
            setattr(rule, name, _number(getattr(data, name)))
    for name in ("dose_text", "frequency", "duration", "warning", "note"):
        setattr(rule, name, getattr(data, name).strip())


def _checked(request: HttpRequest, rule: DoseRule) -> None:
    try:
        check_rule(rule, request.auth.clinic.get_settings())
    except ValueError as exc:
        raise HttpError(422, str(exc)) from None


def _rule(request: HttpRequest, rule_id: int) -> DoseRule:
    return get_object_or_404(
        DoseRule.objects.select_related("drug"), pk=rule_id, clinic=request.auth.clinic
    )


def _saved(request: HttpRequest, rule: DoseRule, was_live: bool) -> RuleSavedOut:
    out = rule_out(rule, request.auth.clinic.get_settings())
    return RuleSavedOut(**out.model_dump(), back_to_draft=was_live and rule.status != "live")


@router.post("/drugs/{drug_id}/rules", response=RuleSavedOut, auth=doctor_auth)
def add_rule(request: HttpRequest, drug_id: int, data: RuleIn):
    """Add a dose rule at the end of the medicine's rules, as a draft to try."""
    drug = _drug(request, drug_id)
    last = DoseRule.objects.filter(drug=drug).order_by("-position").first()
    rule = DoseRule(clinic=drug.clinic, drug=drug, position=(last.position + 1) if last else 1)
    _apply_rule(rule, data)
    _checked(request, rule)
    rule.updated_by = request.auth
    rule.save()
    record(request, "rule_saved", rule=rule.pk, drug=drug.name, new=True)
    events.settings_changed(drug.clinic_id)
    return _saved(request, rule, was_live=False)


@router.put("/rules/{rule_id}", response=RuleSavedOut, auth=doctor_auth)
def change_rule(request: HttpRequest, rule_id: int, data: RuleIn):
    """Change a dose rule. A live rule whose behaviour changes goes back to draft."""
    rule = _rule(request, rule_id)
    was_live = rule.status == DoseRule.Status.LIVE
    before = rule.behaviour()
    _apply_rule(rule, data)
    _checked(request, rule)
    rule.updated_by = request.auth
    rule.save()
    if rule.behaviour() != before or not was_live:
        record(
            request,
            "rule_saved",
            rule=rule.pk,
            drug=rule.drug.name,
            new=False,
            to_draft=was_live and rule.status != DoseRule.Status.LIVE,
        )
    events.settings_changed(rule.clinic_id)
    return _saved(request, rule, was_live)


@router.delete("/rules/{rule_id}", response={204: None}, auth=doctor_auth)
def delete_rule(request: HttpRequest, rule_id: int):
    """Delete a dose rule. Visits keep the doses they were given."""
    rule = _rule(request, rule_id)
    record(
        request,
        "rule_deleted",
        drug=rule.drug.name,
        was_live=rule.status == DoseRule.Status.LIVE,
    )
    rule.delete()
    events.settings_changed(request.auth.clinic.pk)
    return Status(204, None)


@router.put("/drugs/{drug_id}/rule-order", response=DrugDetailOut, auth=doctor_auth)
def order_rules(request: HttpRequest, drug_id: int, data: RuleOrderIn):
    """Put the medicine's rules in a new order. A live rule that moves goes back to draft:
    the first rule that fits decides, so the order is part of what a rule does."""
    drug = _drug(request, drug_id)
    rules = {r.pk: r for r in DoseRule.objects.filter(drug=drug)}
    if sorted(data.rule_ids) != sorted(rules):
        raise HttpError(422, "Give every rule of this medicine, each once.")
    moved = to_draft = 0
    for position, rule_id in enumerate(data.rule_ids, start=1):
        rule = rules[rule_id]
        if rule.position == position:
            continue
        was_live = rule.status == DoseRule.Status.LIVE
        rule.position = position
        rule.updated_by = request.auth
        rule.save()
        moved += 1
        to_draft += was_live
    if moved:
        record(request, "rules_reordered", drug=drug.name, to_draft=to_draft)
    events.settings_changed(drug.clinic_id)
    return _detail(request, drug)
