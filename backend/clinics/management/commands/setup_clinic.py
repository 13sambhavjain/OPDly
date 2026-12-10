"""Make a clinic and its first doctor's login, on a new server.

    python manage.py setup_clinic --name "Sharma Clinic" --slug sharma --doctor drsharma

It asks for the doctor's password. The clinic gets one OPD queue, a consulting
room and a nursing station, and OPDly's default settings, which the doctor then
changes on the Settings screen. `--starter-lists` adds the optional starter
medicines, tests, procedures and sets. Nurses' logins are added in the admin panel.
"""

from getpass import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.text import slugify

from accounts.models import Role, User
from catalogue.starter import load_starter_procedures, load_starter_tests
from clinics.models import Clinic, Department, Facility, Location
from clinics.settings_schema import ClinicSettings
from medicines.starter import load_starter_drugs
from prescriptions.starter import load_starter_sets
from queues.models import Queue


class Command(BaseCommand):
    help = "Make a clinic with one OPD queue, and its first doctor's login."

    def add_arguments(self, parser):
        parser.add_argument("--name", required=True, help="The clinic's name, as printed.")
        parser.add_argument(
            "--slug",
            help="Used in the patients' join link, /join/<slug>. From the name if left out.",
        )
        parser.add_argument("--doctor", required=True, help="The doctor's username.")
        parser.add_argument("--doctor-name", default="", help="The doctor's full name.")
        parser.add_argument(
            "--prefix", default="P", help="Starts every patient ID, e.g. P for P-00042."
        )
        parser.add_argument("--timezone", default="Asia/Kolkata")
        parser.add_argument(
            "--starter-lists",
            action="store_true",
            help="Add the starter medicines, tests, procedures and sets (no doses or prices).",
        )

    def handle(self, *args, **options):
        slug = options["slug"] or slugify(options["name"])
        if not slug:
            raise CommandError("Give a --slug: the name makes none.")
        if Clinic.objects.filter(slug=slug).exists():
            raise CommandError(f"There is already a clinic with the slug {slug!r}.")
        username = options["doctor"]
        if User.objects.filter(username=username).exists():
            raise CommandError(f"The username {username!r} is taken.")
        try:
            ClinicSettings.model_validate({"patient_id_prefix": options["prefix"]})
        except ValueError as exc:
            raise CommandError(f"--prefix: {exc}") from None
        password = self._password(username)
        first, _, last = options["doctor_name"].partition(" ")

        with transaction.atomic():
            clinic = Clinic.objects.create(
                name=options["name"],
                slug=slug,
                timezone=options["timezone"],
                settings={"patient_id_prefix": options["prefix"]},
            )
            facility = Facility.objects.create(clinic=clinic, name="Main building")
            department = Department.objects.create(clinic=clinic, facility=facility, name="OPD")
            room = Location.objects.create(
                clinic=clinic, department=department, name="Consulting room"
            )
            Location.objects.create(
                clinic=clinic,
                department=department,
                name="Nursing station",
                kind=Location.Kind.NURSING_STATION,
            )
            Queue.objects.create(clinic=clinic, location=room, service="OPD")
            User.objects.create_user(
                username=username,
                password=password,
                clinic=clinic,
                role=Role.DOCTOR,
                first_name=first,
                last_name=last,
            )
            lists = ""
            if options["starter_lists"]:
                counts = (
                    load_starter_drugs(clinic),
                    load_starter_tests(clinic),
                    load_starter_procedures(clinic),
                    load_starter_sets(clinic),
                )
                lists = (
                    f"\n  Starter lists: {counts[0]} medicines, {counts[1]} tests, "
                    f"{counts[2]} procedures, {counts[3]} sets"
                )

        self.stdout.write(
            self.style.SUCCESS(f"{clinic.name} is ready.")
            + f"\n  Doctor's login: {username}"
            + f"\n  Patients join at: /join/{slug}"
            + lists
            + "\n  Next: the doctor logs in and goes through Settings."
        )

    def _password(self, username: str) -> str:
        for _ in range(3):
            password = getpass(f"Password for {username}: ")
            if password != getpass("Again: "):
                self.stderr.write("The two don't match.")
                continue
            try:
                validate_password(password, User(username=username))
            except ValidationError as exc:
                self.stderr.write(" ".join(exc.messages))
                continue
            return password
        raise CommandError("No password set.")
