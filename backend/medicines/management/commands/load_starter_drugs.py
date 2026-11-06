"""Add OPDly's optional starter list of medicines to a clinic.

    python manage.py load_starter_drugs <clinic-slug>

Medicines the clinic already has (by name) are left alone. The list has no
doses or rules; the doctor adds those.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from clinics.models import Clinic
from medicines.starter import load_starter_drugs


class Command(BaseCommand):
    help = "Add the optional starter list of medicines to a clinic."

    def add_arguments(self, parser):
        parser.add_argument("slug", help="The clinic's slug, as in its join link.")

    @transaction.atomic
    def handle(self, *args, slug: str, **options):
        clinic = Clinic.objects.filter(slug=slug).first()
        if clinic is None:
            raise CommandError(f"No clinic with the slug {slug!r}.")
        added = load_starter_drugs(clinic)
        self.stdout.write(self.style.SUCCESS(f"Added {added} medicines to {clinic.name}."))
