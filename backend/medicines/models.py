import json

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Lower

from clinics.models import ClinicScoped


class Drug(ClinicScoped):
    """A medicine on the clinic's list: one drug, or a combination (requirements §4).

    Choosing it in a visit fills in the dose (from its rules, or the default
    below), how often, when, for how long and its precautions. All stay editable.
    """

    class Form(models.TextChoices):
        TABLET = "tablet", "Tablet"
        CAPSULE = "capsule", "Capsule"
        SYRUP = "syrup", "Syrup or suspension"
        DROPS = "drops", "Drops"
        INJECTION = "injection", "Injection"
        INHALER = "inhaler", "Inhaler"
        CREAM = "cream", "Cream, gel or ointment"
        SACHET = "sachet", "Sachet or powder"
        OTHER = "other", "Other"

    # As written on the prescription, e.g. "Paracetamol 250 mg/5 ml syrup".
    name = models.CharField(max_length=200)
    form = models.CharField(max_length=16, choices=Form.choices, default=Form.TABLET)
    # Generic names with strengths, e.g. [{"name": "Paracetamol", "strength": "250 mg/5 ml"}].
    # Two or more make a combination, which is checked against banned combinations.
    ingredients = models.JSONField(
        default=list,
        help_text='Generic names, e.g. [{"name": "Paracetamol", "strength": "250 mg/5 ml"}]',
    )
    # What one dose is counted in, e.g. "tab" or "ml".
    dose_unit = models.CharField(max_length=20, blank=True)
    # For per-kg rules: mg of the dosing ingredient in one dose unit, e.g. 50
    # for 250 mg/5 ml. Without it, rules can only give a fixed dose.
    mg_per_unit = models.DecimalField(
        max_digits=9,
        decimal_places=3,
        null=True,
        blank=True,
        help_text="For dose-per-kg rules: mg in one dose unit, e.g. 50 for 250 mg/5 ml.",
    )
    # A per-kg dose is rounded to this many dose units, e.g. half a tablet.
    round_to = models.DecimalField(max_digits=6, decimal_places=3, default=0.5)
    # The usual dose, filled in when none of the medicine's rules is about the patient.
    dose = models.CharField(max_length=100, blank=True)
    frequency = models.CharField(max_length=100, blank=True)
    timing = models.CharField(max_length=100, blank=True)
    duration = models.CharField(max_length=100, blank=True)
    # Copied into the medicine's note in the visit, e.g. "May cause drowsiness".
    precautions = models.CharField(max_length=300, blank=True)
    # What the clinic charges when it gives this medicine in a visit (a strip, a
    # bottle), for the bill (requirements §7). Empty for one the patient buys elsewhere.
    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # A medicine no longer used is turned off rather than deleted, so old visits keep it.
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint("clinic", Lower("name"), name="unique_drug_name_per_clinic")
        ]

    def __str__(self):
        return self.name

    def clean(self):
        from .rules import IngredientList

        try:
            self.ingredients = IngredientList.validate_python(self.ingredients)
        except ValueError as exc:
            raise ValidationError({"ingredients": str(exc)}) from exc
        if self.round_to <= 0:
            raise ValidationError({"round_to": "Must be more than 0."})


class DoseRule(ClinicScoped):
    """One rule for a medicine's dose (D-0001, D-0012).

    A medicine's rules are read in order, and the first one whose conditions
    all hold gives the dose, a warning, or both. So a narrower rule (pregnancy,
    a small child) goes before a broader one. When none holds, the medicine's
    usual dose applies.
    """

    class Status(models.TextChoices):
        # Tried on sample patients only. Visits use live rules alone.
        DRAFT = "draft", "Draft"
        LIVE = "live", "Live"

    drug = models.ForeignKey(Drug, on_delete=models.CASCADE, related_name="rules")
    # Rules are read from the lowest number up.
    position = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.DRAFT)
    # [{"field": "age_years", "op": "<", "value": 12}, ...]; all must hold.
    # The fields and operators are in medicines.rules.
    conditions = models.JSONField(default=list, blank=True)
    # The dose: either fixed text such as "5 ml", or mg per kg of weight, at most max_mg.
    dose_text = models.CharField(max_length=100, blank=True)
    mg_per_kg = models.DecimalField(max_digits=9, decimal_places=3, null=True, blank=True)
    max_mg = models.DecimalField(max_digits=9, decimal_places=3, null=True, blank=True)
    # Replace the medicine's defaults when set.
    frequency = models.CharField(max_length=100, blank=True)
    duration = models.CharField(max_length=100, blank=True)
    # Shown in red next to the medicine. It never stops the doctor.
    warning = models.CharField(max_length=300, blank=True)
    # The doctor's own note, e.g. where the dose comes from. Not shown in visits.
    note = models.CharField(max_length=300, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["drug", "position", "id"]

    def __str__(self):
        return f"{self.drug} · rule {self.position}"

    # What the rule does. Changing any of these puts a live rule back to draft.
    BEHAVIOUR = (
        "position",
        "conditions",
        "dose_text",
        "mg_per_kg",
        "max_mg",
        "frequency",
        "duration",
        "warning",
    )

    def behaviour(self) -> str:
        values = {name: getattr(self, name) for name in self.BEHAVIOUR}
        return json.dumps(values, sort_keys=True, default=str)

    @classmethod
    def from_db(cls, db, field_names, values, *args, **kwargs):
        rule = super().from_db(db, field_names, values, *args, **kwargs)
        rule._loaded_behaviour = rule.behaviour()
        return rule

    def save(self, *args, **kwargs):
        # A changed rule has to be tried again before it goes live.
        loaded = getattr(self, "_loaded_behaviour", None)
        if loaded is not None and loaded != self.behaviour():
            self.status = self.Status.DRAFT
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = {*kwargs["update_fields"], "status"}
        super().save(*args, **kwargs)
        self._loaded_behaviour = self.behaviour()

    def clean(self):
        from .rules import check_rule

        try:
            check_rule(self, self.drug.clinic.get_settings())
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc


class BannedCombination(models.Model):
    """A fixed-dose combination banned in India, matched by its ingredients.

    This is national reference data, not a clinic's own, so it has no clinic.
    Bans name a strength and form too; OPDly matches the ingredients only and
    says so in its warning.
    """

    # Generic names, lower case, sorted, e.g. ["chlorpheniramine", "paracetamol"].
    ingredients = models.JSONField()
    # The gazette notification it comes from, e.g. "S.O. 3633(E)".
    notification = models.CharField(max_length=200)
    notified_on = models.DateField()
    # The combination as the notification words it.
    description = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-notified_on"]

    def __str__(self):
        return " + ".join(self.ingredients)

    def save(self, *args, **kwargs):
        from .rules import ingredient_key

        self.ingredients = list(ingredient_key(self.ingredients))
        super().save(*args, **kwargs)
