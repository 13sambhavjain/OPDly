"""Delete uploads that never reached the patient's record (D-0017).

    python manage.py clean_pending_scans

A scan starts as pending when the browser is given its upload link, and goes on
the record once the backend sees the file arrived. One left pending a day later
was abandoned: closed tab, lost connection. Its file, if any, and its row go.
The server runs this every hour.
"""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from scans import storage
from scans.models import Scan

PENDING_FOR = timedelta(days=1)


class Command(BaseCommand):
    help = "Delete scans left uploading for over a day, with their files."

    def handle(self, *args, **options):
        old = Scan.objects.filter(
            status=Scan.Status.PENDING, created_at__lt=timezone.now() - PENDING_FOR
        )
        deleted = kept = 0
        for scan in old.iterator():
            try:
                if settings.SCANS_BUCKET:
                    storage.delete(scan.key)
            except storage.StorageError as exc:
                # The row stays, so the next run tries the file again.
                self.stderr.write(f"Scan {scan.pk}: {exc}")
                kept += 1
                continue
            scan.delete()
            deleted += 1
        self.stdout.write(f"Deleted {deleted} abandoned uploads; {kept} to try again.")
