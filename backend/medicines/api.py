from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Router
from ninja.errors import HttpError

from accounts.permissions import can_see_cost
from accounts.security import doctor_auth, nurse_auth
from activity.log import record

from .models import DoseRule, Drug
from .rules import Facts, check_rule, suggest
from .schemas import (
    DrugDetailOut,
    DrugOut,
    RuleOut,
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
