"""Add OPDly's optional starter lists to a clinic: medicines, tests and prescription sets.

    python manage.py load_starter_lists <clinic-slug>

Items the clinic already has (by name) are left alone. The lists have no
doses, rules or prices; the doctor adds those.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from catalogue.starter import load_starter_tests
from clinics.models import Clinic
from medicines.starter import load_starter_drugs
from prescriptions.starter import load_starter_sets


class Command(BaseCommand):
    help = "Add the optional starter lists of medicines, tests and prescription sets to a clinic."

    def add_arguments(self, parser):
        parser.add_argument("slug", help="The clinic's slug, as in its join link.")

    @transaction.atomic
    def handle(self, *args, slug: str, **options):
        clinic = Clinic.objects.filter(slug=slug).first()
        if clinic is None:
            raise CommandError(f"No clinic with the slug {slug!r}.")
        # Medicines and tests first, so the sets can link to them.
        drugs = load_starter_drugs(clinic)
        tests = load_starter_tests(clinic)
        sets = load_starter_sets(clinic)
        self.stdout.write(
            self.style.SUCCESS(
                f"Added to {clinic.name}: {drugs} medicines, {tests} tests, {sets} sets."
            )
        )
