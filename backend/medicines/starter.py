"""An optional starter list of common OPD medicines (requirements §4).

Only what identifies each medicine: its name, form, generic ingredients and
strength. It has no doses, timings or rules. Those are the doctor's to add, so
nothing here suggests a dose the doctor didn't write.
"""

from decimal import Decimal

from clinics.models import Clinic

from .models import Drug

F = Drug.Form

# (name, form, [(ingredient, strength)], dose unit, mg of the first ingredient per dose unit).
# Strengths are left out where products differ.
STARTER_DRUGS = [
    ("Paracetamol 500 mg tablet", F.TABLET, [("Paracetamol", "500 mg")], "tab", 500),
    ("Paracetamol 650 mg tablet", F.TABLET, [("Paracetamol", "650 mg")], "tab", 650),
    ("Paracetamol 120 mg/5 ml syrup", F.SYRUP, [("Paracetamol", "120 mg/5 ml")], "ml", 24),
    ("Paracetamol 250 mg/5 ml syrup", F.SYRUP, [("Paracetamol", "250 mg/5 ml")], "ml", 50),
    ("Ibuprofen 400 mg tablet", F.TABLET, [("Ibuprofen", "400 mg")], "tab", 400),
    ("Ibuprofen 100 mg/5 ml suspension", F.SYRUP, [("Ibuprofen", "100 mg/5 ml")], "ml", 20),
    ("Cetirizine 10 mg tablet", F.TABLET, [("Cetirizine", "10 mg")], "tab", 10),
    ("Cetirizine 5 mg/5 ml syrup", F.SYRUP, [("Cetirizine", "5 mg/5 ml")], "ml", 1),
    ("Amoxicillin 500 mg capsule", F.CAPSULE, [("Amoxicillin", "500 mg")], "cap", 500),
    ("Amoxicillin 250 mg/5 ml suspension", F.SYRUP, [("Amoxicillin", "250 mg/5 ml")], "ml", 50),
    (
        "Amoxicillin + Clavulanic acid 625 mg tablet",
        F.TABLET,
        [("Amoxicillin", "500 mg"), ("Clavulanic acid", "125 mg")],
        "tab",
        500,
    ),
    ("Azithromycin 500 mg tablet", F.TABLET, [("Azithromycin", "500 mg")], "tab", 500),
    ("Azithromycin 200 mg/5 ml suspension", F.SYRUP, [("Azithromycin", "200 mg/5 ml")], "ml", 40),
    ("Pantoprazole 40 mg tablet", F.TABLET, [("Pantoprazole", "40 mg")], "tab", 40),
    ("Ondansetron 4 mg tablet", F.TABLET, [("Ondansetron", "4 mg")], "tab", 4),
    ("Oral rehydration salts sachet", F.SACHET, [("Oral rehydration salts", "")], "sachet", None),
    ("Zinc 20 mg dispersible tablet", F.TABLET, [("Zinc sulphate", "20 mg")], "tab", 20),
    ("Albendazole 400 mg tablet", F.TABLET, [("Albendazole", "400 mg")], "tab", 400),
    ("Metformin 500 mg tablet", F.TABLET, [("Metformin", "500 mg")], "tab", 500),
    ("Amlodipine 5 mg tablet", F.TABLET, [("Amlodipine", "5 mg")], "tab", 5),
    ("Telmisartan 40 mg tablet", F.TABLET, [("Telmisartan", "40 mg")], "tab", 40),
    ("Salbutamol 100 mcg inhaler", F.INHALER, [("Salbutamol", "100 mcg per puff")], "puff", None),
    ("Folic acid 5 mg tablet", F.TABLET, [("Folic acid", "5 mg")], "tab", 5),
    (
        "Ferrous sulphate + Folic acid tablet",
        F.TABLET,
        [("Ferrous sulphate", ""), ("Folic acid", "")],
        "tab",
        None,
    ),
    (
        "Calcium carbonate + Vitamin D3 tablet",
        F.TABLET,
        [("Calcium carbonate", ""), ("Vitamin D3", "")],
        "tab",
        None,
    ),
    ("Clotrimazole 1% cream", F.CREAM, [("Clotrimazole", "1%")], "application", None),
    ("Mupirocin 2% ointment", F.CREAM, [("Mupirocin", "2%")], "application", None),
]


def load_starter_drugs(clinic: Clinic) -> int:
    """Add the starter medicines the clinic doesn't have yet. Returns how many were added."""
    have = {
        name.lower() for name in Drug.objects.filter(clinic=clinic).values_list("name", flat=True)
    }
    added = 0
    for name, form, ingredients, dose_unit, mg_per_unit in STARTER_DRUGS:
        if name.lower() in have:
            continue
        Drug.objects.create(
            clinic=clinic,
            name=name,
            form=form,
            ingredients=[{"name": n, "strength": s} for n, s in ingredients],
            dose_unit=dose_unit,
            mg_per_unit=Decimal(mg_per_unit) if mg_per_unit else None,
            round_to=Decimal("0.5"),
        )
        added += 1
    return added
