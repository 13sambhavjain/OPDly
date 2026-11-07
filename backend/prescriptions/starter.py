"""An optional starter list of prescription sets (requirements §3).

Starting points for the doctor to edit. They name medicines without doses: a
medicine from the clinic's list gets its dose from its rules or its usual
dose when the set is applied (D-0012, D-0013).
"""

from catalogue.models import LabTest
from clinics.models import Clinic
from medicines.models import Drug

from .models import PrescriptionSet

# (name, symptom tags, medicines, precautions, tests)
STARTER_SETS = [
    (
        "Fever (adult)",
        ["Fever", "Body ache", "Headache"],
        ["Paracetamol 500 mg tablet"],
        ["Plenty of fluids", "Rest"],
        [],
    ),
    (
        "Fever (child)",
        ["Fever"],
        ["Paracetamol 250 mg/5 ml syrup"],
        ["Plenty of fluids", "Sponge with lukewarm water if the fever is high"],
        [],
    ),
    (
        "Fever for more than 3 days",
        ["Fever"],
        [],
        [],
        ["CBC", "Malaria antigen", "Dengue NS1"],
    ),
    (
        "Cold and cough",
        ["Cough", "Cold / runny nose", "Sore throat"],
        ["Cetirizine 10 mg tablet"],
        ["Steam inhalation twice a day", "Warm salt-water gargles"],
        [],
    ),
    (
        "Loose motions (child)",
        ["Loose motions", "Vomiting"],
        ["Oral rehydration salts sachet", "Zinc 20 mg dispersible tablet"],
        ["Small, frequent sips of fluid", "Watch for signs of dehydration"],
        [],
    ),
    (
        "Acidity",
        ["Acidity", "Stomach pain"],
        ["Pantoprazole 40 mg tablet"],
        ["Avoid spicy and oily food", "Don't lie down soon after eating"],
        [],
    ),
]


def load_starter_sets(clinic: Clinic, created_by=None) -> int:
    """Add the starter sets the clinic doesn't have yet. Returns how many were added.

    Medicines and tests are linked to the clinic's lists by name, when it has them.
    """
    drugs = {d.name.lower(): d.pk for d in Drug.objects.filter(clinic=clinic)}
    tests = {t.name.lower(): t.pk for t in LabTest.objects.filter(clinic=clinic)}
    have = {
        n.lower()
        for n in PrescriptionSet.objects.filter(clinic=clinic).values_list("name", flat=True)
    }
    added = 0
    for name, tags, medicines, precautions, test_names in STARTER_SETS:
        if name.lower() in have:
            continue
        PrescriptionSet.objects.create(
            clinic=clinic,
            name=name,
            tags=tags,
            medicines=[
                {
                    "name": m,
                    "note": "",
                    "drug_id": drugs.get(m.lower()),
                    "dose": "",
                    "frequency": "",
                    "timing": "",
                    "duration": "",
                }
                for m in medicines
            ],
            precautions=[{"name": p, "note": ""} for p in precautions],
            procedures=[],
            tests=[
                {"name": t, "note": "", "lab_test_id": tests.get(t.lower())} for t in test_names
            ],
            created_by=created_by,
        )
        added += 1
    return added
