"""Create a demo clinic filled with made-up patients, for local development.

    python manage.py seed_demo            # first time
    python manage.py seed_demo --reset    # wipe the demo clinic and start again

Every name, phone number and visit here is invented. Never load real patient
data into a development database.
"""

import random
import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import Role, User
from activity.models import OutboxEntry
from billing.models import Bill
from catalogue.models import LabTest, Procedure
from catalogue.starter import load_starter_procedures, load_starter_tests
from clinics.models import Clinic, Department, Facility, Location
from handoffs.models import Handoff
from medicines.models import DoseRule, Drug
from medicines.starter import load_starter_drugs
from patients.models import FamilyHistory, Patient, PatientCondition, PatientIdCounter, Relation
from patients.services import next_clinic_patient_id
from prescriptions.models import PrescriptionSet
from prescriptions.starter import load_starter_sets
from queues import services as queue_services
from queues.models import Queue, QueueDay, Token
from visits.models import Order, TestResult, Visit

DEMO_SLUG = "demo"
# Shared by every demo login. Development only.
DEMO_PASSWORD = "opdly-demo"

FIRST_NAMES = {
    "female": ["Asha", "Sunita", "Priya", "Kavita", "Meena", "Pooja", "Rekha", "Anita", "Neha"],
    "male": ["Ramesh", "Suresh", "Mohan", "Rajesh", "Amit", "Vijay", "Arjun", "Deepak", "Rohan"],
}
SURNAMES = ["Verma", "Sharma", "Gupta", "Yadav", "Singh", "Kumar", "Patel", "Jain", "Mishra"]
PLACES = ["Rampur", "Sitapur", "Lalganj", "Nawabganj", "Barabanki", "Kheri"]
# Past visits. Medicines are (name, dose, how often, when, for how long).
VISITS_ANY_AGE = [
    {
        "symptoms": [("Fever", "2 days"), ("Body ache", "")],
        "notes": "Viral fever likely. Throat normal.",
        "medicines": [("Paracetamol 500 mg", "1 tab", "1-0-1", "After food", "3 days")],
        "precautions": ["Plenty of fluids", "Rest"],
        # Recorded in °F, before the default became °C. It keeps its unit.
        "extra": {"temperature": {"value": 100.8, "unit": "°F"}},
    },
    {
        "symptoms": [("Cough", "1 week")],
        "notes": "Dry cough. Chest clear.",
        "medicines": [("Cough syrup", "5 ml", "1-1-1", "After food", "5 days")],
        "precautions": ["Steam inhalation twice a day"],
    },
    {
        "symptoms": [("Loose motions", "since yesterday"), ("Stomach pain", "")],
        "notes": "Mild dehydration.",
        "medicines": [
            ("ORS", "1 packet in 1 litre of water", "SOS", "", ""),
            ("Zinc 20 mg", "1 tab", "1-0-0", "After food", "14 days"),
        ],
        "precautions": ["Watch for signs of dehydration"],
    },
]
VISITS_ADULT = [
    {
        "symptoms": [("Headache", "2 weeks")],
        "notes": "BP high. Started treatment.",
        "medicines": [("Amlodipine 5 mg", "1 tab", "1-0-0", "After food", "1 month")],
        "precautions": ["Less salt"],
        "tests": ["Lipid profile", "Blood sugar (fasting)"],
        "extra": {"bp": "150/95"},
    },
    {
        "notes": "Follow-up. BP controlled. Continue the same.",
        "medicines": [("Amlodipine 5 mg", "1 tab", "1-0-0", "After food", "1 month")],
        "extra": {"bp": "132/84"},
    },
    {
        "symptoms": [("Joint pain", "3 months")],
        "notes": "Knee pain, both sides, worse on stairs.",
        "precautions": ["Knee exercises every day"],
        "tests": ["X-ray of both knees"],
    },
]


class Command(BaseCommand):
    help = "Create a demo clinic with made-up patients and a queue for today."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete the demo clinic first.")

    @transaction.atomic
    def handle(self, *args, reset: bool, **options):
        # Its logins share a password written in this file, and one is a superuser.
        if not settings.DEBUG:
            raise CommandError(
                "seed_demo makes logins with a published password, one of them a superuser, so it "
                "only runs with DJANGO_DEBUG on. On a server, use setup_clinic."
            )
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
                },
                # A made-up fee, so the bill shows one.
                "billing": {"consultation_fee": "200"},
                # A made-up letterhead and footer for printed prescriptions.
                "printing": {
                    "header_lines": [
                        "12 Station Road, Rampur",
                        "Phone 00000 00000 · OPD 9 am to 1 pm, 5 to 8 pm",
                    ],
                    "footer": "Bring this slip to your next visit.",
                },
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
        # Made-up details for the prescription's letterhead.
        doctor.qualifications = "MBBS, MD (Medicine)"
        doctor.registration_number = "DEMO 00000"
        doctor.save(update_fields=["qualifications", "registration_number"])
        self._user(clinic, "nurse", Role.NURSE, "Demo", "Nurse")
        self._user(clinic, "shared", Role.NURSE, "Shared", "nurse device")
        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", password=DEMO_PASSWORD, role=Role.DOCTOR)

        patients = self._patients(clinic, rng, count=30)
        self._past_visits(clinic, doctor, patients, rng)
        self._history(clinic, doctor, patients[1])
        pregnant = self._pregnant_patient(clinic, doctor)
        self._medicines(clinic, doctor)
        self._tests_and_sets(clinic, doctor, pregnant)
        self._queue_today(queue, patients, pregnant)
        self._sent_to_nurses(queue, doctor, patients[5])

        self.stdout.write(self.style.SUCCESS("Demo clinic ready."))
        self.stdout.write(
            f"  Logins: doctor, nurse, shared (common nurse account), admin (Django admin)\n"
            f"  Password for all: {DEMO_PASSWORD}\n"
            f"  Public join page: /join/{DEMO_SLUG}"
        )

    def _delete(self, clinic: Clinic):
        # The demo clinic's log entries waiting in PostgreSQL go with it; DynamoDB keeps its copy.
        OutboxEntry.objects.filter(clinic=clinic).delete()
        Visit.objects.filter(clinic=clinic).delete()
        PrescriptionSet.objects.filter(clinic=clinic).delete()
        DoseRule.objects.filter(clinic=clinic).delete()
        Drug.objects.filter(clinic=clinic).delete()
        LabTest.objects.filter(clinic=clinic).delete()
        Procedure.objects.filter(clinic=clinic).delete()
        PatientCondition.objects.filter(clinic=clinic).delete()
        FamilyHistory.objects.filter(clinic=clinic).delete()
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
            templates = VISITS_ANY_AGE + (VISITS_ADULT if adult else [])
            for _ in range(rng.randint(1, 3)):
                started = now - timedelta(days=rng.randint(7, 400), hours=rng.randint(0, 8))
                extra = {"weight": {"value": rng.randint(48, 85), "unit": "kg"}} if adult else {}
                _make_visit(clinic, patient, doctor, started, rng.choice(templates), extra)

    def _history(self, clinic, doctor, patient: Patient):
        """Special conditions and family history for the walk-in in today's queue."""
        adult = (clinic.local_now().date() - patient.date_of_birth).days >= 18 * 365
        conditions = [("hypertension", "Hypertension", {}, "Since 2021")] if adult else []
        conditions.append(("drug_allergy", "Drug allergy", {"allergic_to": "Sulfa drugs"}, ""))
        for key, label, values, note in conditions:
            PatientCondition.objects.create(
                clinic=clinic,
                patient=patient,
                key=key,
                label=label,
                values=values,
                note=note,
                recorded_by=doctor,
            )
        FamilyHistory.objects.create(
            clinic=clinic,
            patient=patient,
            condition="Diabetes",
            relation=Relation.FATHER,
            recorded_by=doctor,
        )
        patient.extra = {"blood_group": "B+"}
        patient.save(update_fields=["extra"])
        first = Visit.objects.filter(patient=patient).order_by("started_at").first()
        if first:
            _recorded_at(patient, first.started_at)

    def _pregnant_patient(self, clinic, doctor) -> Patient:
        """A patient about 14 weeks pregnant, to show the pregnancy weeks and due date."""
        today = clinic.local_now().date()
        lmp = today - timedelta(days=100)
        patient = Patient.objects.create(
            clinic=clinic,
            clinic_patient_id=next_clinic_patient_id(clinic),
            name="Pooja Yadav",
            date_of_birth=date(today.year - 27, 3, 12),
            gender="female",
            place="Rampur",
            phone="9000054321",
        )
        PatientCondition.objects.create(
            clinic=clinic,
            patient=patient,
            key="pregnancy",
            label="Pregnancy",
            values={"lmp": lmp.isoformat()},
            note="First pregnancy",
            recorded_by=doctor,
        )
        FamilyHistory.objects.create(
            clinic=clinic,
            patient=patient,
            condition="Hypertension",
            relation=Relation.MOTHER,
            recorded_by=doctor,
        )
        first_visit = {
            "symptoms": [("Missed period", "6 weeks")],
            "notes": "Urine pregnancy test positive.",
            "medicines": [("Folic acid 5 mg", "1 tab", "1-0-0", "After food", "3 months")],
            "tests": ["CBC", "Blood group", "Ultrasound (dating scan)"],
        }
        started = timezone.now() - timedelta(days=58)
        extra = {"weight": {"value": 54, "unit": "kg"}, "bp": "110/70"}
        _make_visit(clinic, patient, doctor, started, first_visit, extra)
        _recorded_at(patient, started)
        return patient

    def _medicines(self, clinic, doctor):
        """The starter list, with the usual instructions and example rules on a few medicines.

        The rules are examples to show how rules work. A real clinic's doctor
        writes their own and checks them against a current reference.
        """
        load_starter_drugs(clinic)
        drugs = {d.name: d for d in Drug.objects.filter(clinic=clinic)}
        usual = {
            "Paracetamol 500 mg tablet": ("1 tab", "1-1-1", "After food", "3 days", ""),
            "Cetirizine 10 mg tablet": (
                "1 tab",
                "0-0-1",
                "At bedtime",
                "5 days",
                "May cause drowsiness",
            ),
            "Pantoprazole 40 mg tablet": ("1 tab", "1-0-0", "Empty stomach", "7 days", ""),
            "Paracetamol 250 mg/5 ml syrup": (
                "",
                "Every 6 hours if fever",
                "After food",
                "3 days",
                "Not more than 4 doses in a day",
            ),
        }
        for name, (dose, frequency, timing, duration, precautions) in usual.items():
            Drug.objects.filter(pk=drugs[name].pk).update(
                dose=dose,
                frequency=frequency,
                timing=timing,
                duration=duration,
                precautions=precautions,
            )
        # Made-up prices on the few medicines the demo clinic gives out itself.
        prices = {
            "Paracetamol 500 mg tablet": 20,
            "Paracetamol 250 mg/5 ml syrup": 45,
            "Oral rehydration salts sachet": 20,
            "Zinc 20 mg dispersible tablet": 30,
        }
        for name, price in prices.items():
            Drug.objects.filter(pk=drugs[name].pk).update(price=Decimal(price))
        example = "Example rule in the demo data. Check rules against a current reference."
        syrup = drugs["Paracetamol 250 mg/5 ml syrup"]
        rules = [
            (
                syrup,
                1,
                "live",
                [{"field": "condition", "op": "has", "value": "liver_disease"}],
                {
                    "warning": "Liver disease: check the dose before giving",
                },
            ),
            (
                syrup,
                2,
                "live",
                [{"field": "age_years", "op": "<", "value": 12}],
                {
                    "mg_per_kg": Decimal(15),
                    "max_mg": Decimal(500),
                },
            ),
            (
                drugs["Ibuprofen 100 mg/5 ml suspension"],
                1,
                "live",
                [{"field": "condition", "op": "has", "value": "pregnancy"}],
                {"warning": "Usually avoided in pregnancy: check before giving"},
            ),
            (
                drugs["Amoxicillin 250 mg/5 ml suspension"],
                1,
                "draft",
                [{"field": "condition", "op": "has", "value": "drug_allergy"}],
                {"warning": "Check the allergy isn't to penicillins"},
            ),
        ]
        for drug, position, status, conditions, outcome in rules:
            DoseRule.objects.create(
                clinic=clinic,
                drug=drug,
                position=position,
                status=status,
                conditions=conditions,
                note=example,
                updated_by=doctor,
                **outcome,
            )

    def _tests_and_sets(self, clinic, doctor, pregnant: Patient):
        """The starter tests and procedures (made-up prices on a few), the sets, and a result."""
        load_starter_tests(clinic)
        load_starter_procedures(clinic)
        prices = {"CBC": 250, "Blood sugar (fasting)": 80, "Lipid profile": 500, "Chest X-ray": 400}
        for name, price in prices.items():
            LabTest.objects.filter(clinic=clinic, name=name).update(price=Decimal(price))
        prices = {"Injection (IM)": 50, "Dressing": 100, "Nebulisation": 80, "Suturing": 300}
        for name, price in prices.items():
            Procedure.objects.filter(clinic=clinic, name=name).update(price=Decimal(price))
        load_starter_sets(clinic, created_by=doctor)
        # The pregnant patient came back with her blood count.
        cbc = Order.objects.filter(
            visit__patient=pregnant, kind=Order.Kind.TEST, name="CBC"
        ).first()
        if cbc:
            TestResult.objects.create(
                clinic=clinic, order=cbc, text="Hb 11.2 g/dL. Otherwise normal.", recorded_by=doctor
            )

    def _sent_to_nurses(self, queue: Queue, doctor, patient: Patient):
        """Token 5: seen already, and sent to the nurses with one task done."""
        clinic = queue.clinic
        state = queue_services.current_state(queue)
        token = queue_services.create_token(
            state, source=Token.Source.STAFF, intake={}, patient=patient
        )
        token.status = Token.Status.DONE
        token.called_at = timezone.now()
        token.save()
        visit = Visit.objects.create(
            clinic=clinic,
            patient=patient,
            token=token,
            doctor=doctor,
            started_by=doctor,
            status=Visit.Status.COMPLETED,
            handoff=Visit.Handoff.NURSES,
            # The doctor asked for a printed copy, so the Tasks screen offers to print it.
            patient_copy=Visit.Copy.THIS,
            symptoms=[{"uid": str(uuid.uuid4()), "name": "Fever", "duration": "2 days"}],
            notes="Viral fever likely. Cut on the left palm, cleaned.",
            completed_at=timezone.now(),
        )
        drug = Drug.objects.get(clinic=clinic, name="Paracetamol 500 mg tablet")
        dressing = Procedure.objects.get(clinic=clinic, name="Dressing")
        injection = Procedure.objects.get(clinic=clinic, name="Injection (IM)")
        rows = [
            (Order.Kind.MEDICINE, "Paracetamol 500 mg tablet", {"drug": drug, "dose": "1 tab"}),
            (Order.Kind.PROCEDURE, "Injection (IM)", {"procedure": injection}),
            (Order.Kind.PROCEDURE, "Dressing", {"procedure": dressing, "note": "Left palm"}),
            (Order.Kind.PRECAUTION, "Keep the dressing dry", {}),
            (Order.Kind.PRECAUTION, "Plenty of fluids", {}),
        ]
        for position, (kind, name, more) in enumerate(rows):
            item = more.get("drug") or more.get("procedure")
            Order.objects.create(
                clinic=clinic,
                visit=visit,
                kind=kind,
                position=position,
                name=name,
                price=item.price if item else None,
                frequency="1-1-1" if kind == Order.Kind.MEDICINE else "",
                duration="3 days" if kind == Order.Kind.MEDICINE else "",
                # The injection is given already.
                done_at=timezone.now() if name == "Injection (IM)" else None,
                done_by=doctor if name == "Injection (IM)" else None,
                **more,
            )
        Bill.objects.create(
            clinic=clinic,
            visit=visit,
            prices_fixed_at=timezone.now(),
            consultation_fee=clinic.get_settings().billing.consultation_fee,
        )
        Handoff.objects.create(
            clinic=clinic,
            visit=visit,
            to_user=None,
            message="Dressing after the injection, please.",
            at_finish=True,
            created_by=doctor,
        )

    def _queue_today(self, queue: Queue, patients: list[Patient], pregnant: Patient):
        state = queue_services.current_state(queue)
        # A returning patient who joined by QR and spelt their name differently.
        returning = patients[0]
        queue_services.create_token(
            state,
            source=Token.Source.QR,
            intake=_intake(returning, name_variant=True),
        )
        # Walk-ins the nurse already found in the records.
        queue_services.create_token(
            state, source=Token.Source.STAFF, intake={}, patient=patients[1]
        )
        queue_services.create_token(state, source=Token.Source.STAFF, intake={}, patient=pregnant)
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


def _recorded_at(patient: Patient, when):
    """Date the patient's history from their first visit, so past visits show it (D-0011)."""
    for model in (PatientCondition, FamilyHistory):
        model.objects.filter(patient=patient).update(recorded_at=when)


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


def _make_visit(clinic, patient, doctor, started, template: dict, extra: dict) -> Visit:
    visit = Visit.objects.create(
        clinic=clinic,
        patient=patient,
        doctor=doctor,
        status=Visit.Status.COMPLETED,
        extra={**template.get("extra", {}), **extra},
        symptoms=[
            {"uid": str(uuid.uuid4()), "name": name, "duration": duration}
            for name, duration in template.get("symptoms", [])
        ],
        notes=template.get("notes", ""),
        completed_at=started + timedelta(minutes=10),
    )
    Visit.objects.filter(pk=visit.pk).update(started_at=started)
    orders = [
        Order(
            visit=visit,
            kind=Order.Kind.MEDICINE,
            position=i,
            name=name,
            dose=dose,
            frequency=frequency,
            timing=timing,
            duration=duration,
        )
        for i, (name, dose, frequency, timing, duration) in enumerate(template.get("medicines", []))
    ]
    for kind, section in ((Order.Kind.PRECAUTION, "precautions"), (Order.Kind.TEST, "tests")):
        orders += [
            Order(visit=visit, kind=kind, position=i, name=name)
            for i, name in enumerate(template.get(section, []))
        ]
    for order in orders:
        order.clinic = clinic
    Order.objects.bulk_create(orders)
    return visit
