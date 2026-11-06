from clinics.settings_schema import ClinicSettings

from .models import BannedCombination, DoseRule, Drug
from .rules import ingredient_key


def banned_matches(drugs: list[Drug], settings: ClinicSettings) -> dict[int, BannedCombination]:
    """Medicines whose ingredients are those of a banned combination, by medicine ID.

    Empty when the clinic has turned the warning off.
    """
    if not settings.medicines.banned_combination_warning:
        return {}
    combinations = [d for d in drugs if len(d.ingredients) > 1]
    if not combinations:
        return {}
    banned = {tuple(b.ingredients): b for b in BannedCombination.objects.all()}
    keys = {d.pk: ingredient_key(i["name"] for i in d.ingredients) for d in combinations}
    return {pk: banned[key] for pk, key in keys.items() if key in banned}


def banned_warning(combination: BannedCombination | None) -> str:
    if combination is None:
        return ""
    return (
        f"Same ingredients as a combination banned by {combination.notification} "
        f"({combination.notified_on:%d %b %Y}). Check the strength and form."
    )


def rules_by_drug(drugs: list[Drug], live_only: bool) -> dict[int, list[DoseRule]]:
    rules = DoseRule.objects.filter(drug__in=drugs).order_by("position", "id")
    if live_only:
        rules = rules.filter(status=DoseRule.Status.LIVE)
    found: dict[int, list[DoseRule]] = {d.pk: [] for d in drugs}
    for rule in rules:
        found[rule.drug_id].append(rule)
    return found
