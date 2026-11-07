"""Optional starter lists of common OPD tests and procedures (requirements §3, §5). No prices."""

from clinics.models import Clinic

from .models import LabTest, Procedure

# (name, instructions for the patient)
STARTER_TESTS = [
    ("CBC", ""),
    ("ESR", ""),
    ("Blood sugar (fasting)", "Fasting for 8–10 hours"),
    ("Blood sugar (after meal)", "2 hours after a meal"),
    ("Blood sugar (random)", ""),
    ("HbA1c", ""),
    ("Lipid profile", ""),
    ("LFT", ""),
    ("KFT", ""),
    ("TSH", ""),
    ("Urine routine", ""),
    ("Urine pregnancy test", ""),
    ("Blood group", ""),
    ("Widal", ""),
    ("Dengue NS1", ""),
    ("Malaria antigen", ""),
    ("Chest X-ray", ""),
    ("ECG", ""),
    ("Ultrasound abdomen", ""),
]


def load_starter_tests(clinic: Clinic) -> int:
    """Add the starter tests the clinic doesn't have yet. Returns how many were added."""
    have = {n.lower() for n in LabTest.objects.filter(clinic=clinic).values_list("name", flat=True)}
    added = 0
    for name, instructions in STARTER_TESTS:
        if name.lower() not in have:
            LabTest.objects.create(clinic=clinic, name=name, instructions=instructions)
            added += 1
    return added


# (name, instructions for whoever does it)
STARTER_PROCEDURES = [
    ("Injection (IM)", ""),
    ("Injection (IV)", ""),
    ("IV drip", ""),
    ("Dressing", "Keep the dressing dry"),
    ("Wound cleaning", ""),
    ("Suturing", "Stitches out after 7 days"),
    ("Suture removal", ""),
    ("Nebulisation", ""),
    ("Ear wax removal", ""),
    ("Blood sugar test (glucometer)", ""),
    ("Catheterisation", ""),
    ("Plaster or splint", "Keep it dry; come back if fingers or toes swell"),
]


def load_starter_procedures(clinic: Clinic) -> int:
    """Add the starter procedures the clinic doesn't have yet. Returns how many were added."""
    have = {
        n.lower() for n in Procedure.objects.filter(clinic=clinic).values_list("name", flat=True)
    }
    added = 0
    for name, instructions in STARTER_PROCEDURES:
        if name.lower() not in have:
            Procedure.objects.create(clinic=clinic, name=name, instructions=instructions)
            added += 1
    return added
