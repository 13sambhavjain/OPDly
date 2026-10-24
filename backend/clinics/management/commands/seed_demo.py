"""Create a demo clinic filled with made-up patients, for local development.

    python manage.py seed_demo            # first time
    python manage.py seed_demo --reset    # wipe the demo clinic and start again

Every name, phone number and visit here is invented. Never load real patient
data into a development database.
"""

import random
from datetime import date, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import Role, User
from clinics.models import Clinic, Department, Facility, Location
from patients.models import Patient, PatientIdCounter
from patients.services import next_clinic_patient_id
from queues import services as queue_services
from queues.models import Queue, QueueDay, Token
from visits.models import Visit

DEMO_SLUG = "demo"
# Shared by every demo login. Development only.
DEMO_PASSWORD = "opdly-demo"

FIRST_NAMES = {
    "female": ["Asha", "Sunita", "Priya", "Kavita", "Meena", "Pooja", "Rekha", "Anita", "Neha"],
    "male": ["Ramesh", "Suresh", "Mohan", "Rajesh", "Amit", "Vijay", "Arjun", "Deepak", "Rohan"],
}
SURNAMES = ["Verma", "Sharma", "Gupta", "Yadav", "Singh", "Kumar", "Patel", "Jain", "Mishra"]
PLACES = ["Rampur", "Sitapur", "Lalganj", "Nawabganj", "Barabanki", "Kheri"]
NOTES_ANY_AGE = [
    "Fever 2 days, body ache. Paracetamol. Review if fever persists beyond 3 days.",
    "Dry cough 1 week. No fever. Steam inhalation advised.",
    "Loose motions since yesterday. ORS, zinc. Watch for dehydration.",
]
NOTES_ADULT = [
    "BP 150/95. Started on amlodipine 5 mg. Recheck in 2 weeks.",
    "Follow-up: BP 132/84. Continue same.",
    "Knee pain, both sides, worse on stairs. Advised exercises.",
]


class Command(BaseCommand):
    help = "Create a demo clinic with made-up patients and a queue for today."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete the demo clinic first.")

    @transaction.atomic
    def handle(self, *args, reset: bool, **options):
        existing = Clinic.objects.filter(slug=DEMO_SLUG).first()
        if existing and not reset:
            raise CommandError("The demo clinic already exists. Use --reset to recreate it.")
        if existing:
            self._delete(existing)

        rng = random.Random(42)
        clinic = Clinic.objects.create(
            name="Demo Clinic",
            slug=DEMO_SLUG,
            # Long demo hours, so the QR form is open whenever you try it.
            settings={
                "queue": {
                    "opd_hours": {
                        day: [{"start": "07:00", "end": "23:00"}]
                        for day in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
                    }
                }
            },
        )
        facility = Facility.objects.create(clinic=clinic, name="Main building")
        department = Department.objects.create(clinic=clinic, facility=facility, name="General OPD")
        room = Location.objects.create(clinic=clinic, department=department, name="Consulting room")
        Location.objects.create(
            clinic=clinic,
            department=department,
            name="Nursing station",
            kind=Location.Kind.NURSING_STATION,
        )
        queue = Queue.objects.create(clinic=clinic, location=room, service="OPD")

        doctor = self._user(clinic, "doctor", Role.DOCTOR, "Demo", "Doctor")
        self._user(clinic, "nurse", Role.NURSE, "Demo", "Nurse")
        self._user(clinic, "shared", Role.NURSE, "Shared", "nurse device")
        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", password=DEMO_PASSWORD, role=Role.DOCTOR)

        patients = self._patients(clinic, rng, count=30)
        self._past_visits(clinic, doctor, patients, rng)
        self._queue_today(queue, patients)

        self.stdout.write(self.style.SUCCESS("Demo clinic ready."))
        self.stdout.write(
            f"  Logins: doctor, nurse, shared (common nurse account), admin (Django admin)\n"
            f"  Password for all: {DEMO_PASSWORD}\n"
            f"  Public join page: /join/{DEMO_SLUG}"
        )

    def _delete(self, clinic: Clinic):
        Visit.objects.filter(clinic=clinic).delete()
        Token.objects.filter(clinic=clinic).delete()
        QueueDay.objects.filter(clinic=clinic).delete()
        Queue.objects.filter(clinic=clinic).delete()
        Patient.objects.filter(clinic=clinic).delete()
        PatientIdCounter.objects.filter(clinic=clinic).delete()
        User.objects.filter(clinic=clinic).delete()
        Location.objects.filter(clinic=clinic).delete()
        Department.objects.filter(clinic=clinic).delete()
        Facility.objects.filter(clinic=clinic).delete()
        clinic.delete()

    def _user(self, clinic, username, role, first, last) -> User:
        return User.objects.create_user(
            username=username,
            password=DEMO_PASSWORD,
            clinic=clinic,
            role=role,
            first_name=first,
            last_name=last,
        )

    def _patients(self, clinic, rng: random.Random, count: int) -> list[Patient]:
        today = clinic.local_now().date()
        patients = []
        for _ in range(count):
            gender = rng.choice(["female", "male"])
            age_days = rng.randint(200, 80 * 365)
            approximate = age_days > 60 * 365 and rng.random() < 0.5
            patients.append(
                Patient.objects.create(
                    clinic=clinic,
                    clinic_patient_id=next_clinic_patient_id(clinic),
                    name=f"{rng.choice(FIRST_NAMES[gender])} {rng.choice(SURNAMES)}",
                    date_of_birth=today - timedelta(days=age_days),
                    dob_approximate=approximate,
                    gender=gender,
                    place=rng.choice(PLACES),
                    phone=f"9{rng.randint(100000000, 999999999)}" if rng.random() < 0.8 else "",
                )
            )
        return patients

    def _past_visits(self, clinic, doctor, patients, rng: random.Random):
        now = timezone.now()
        today = clinic.local_now().date()
        for patient in patients[:20]:
            adult = (today - patient.date_of_birth).days >= 18 * 365
            notes = NOTES_ANY_AGE + (NOTES_ADULT if adult else [])
            for _ in range(rng.randint(1, 3)):
                started = now - timedelta(days=rng.randint(7, 400), hours=rng.randint(0, 8))
                visit = Visit.objects.create(
                    clinic=clinic,
                    patient=patient,
                    doctor=doctor,
                    status=Visit.Status.COMPLETED,
                    notes=rng.choice(notes),
                    completed_at=started + timedelta(minutes=10),
                )
                Visit.objects.filter(pk=visit.pk).update(started_at=started)

    def _queue_today(self, queue: Queue, patients: list[Patient]):
        state = queue_services.current_state(queue)
        # A returning patient who joined by QR and spelt their name differently.
        returning = patients[0]
        queue_services.create_token(
            state,
            source=Token.Source.QR,
            intake=_intake(returning, name_variant=True),
        )
        # A walk-in the nurse already found in the records.
        queue_services.create_token(
            state, source=Token.Source.STAFF, intake={}, patient=patients[1]
        )
        # Someone new.
        queue_services.create_token(
            state,
            source=Token.Source.QR,
            intake={
                "name": "Kiran Chauhan",
                "date_of_birth": date(1987, 8, 3).isoformat(),
                "dob_approximate": False,
                "gender": "female",
                "place": "Lalganj",
                "phone": "9000012345",
                "visited_before": False,
                "patient_id": "",
                "language": "hi",
            },
        )


def _intake(patient: Patient, name_variant: bool = False) -> dict:
    name = patient.name
    if name_variant:
        # "Ramesh Kumar" becomes "Raamesh Kumar", as patients often type it.
        name = name.replace("a", "aa", 1) if "a" in name else name + "h"
    return {
        "name": name,
        "date_of_birth": patient.date_of_birth.isoformat(),
        "dob_approximate": patient.dob_approximate,
        "gender": patient.gender,
        "place": patient.place,
        "phone": patient.phone,
        "visited_before": True,
        "patient_id": "",
        "language": "en",
    }
