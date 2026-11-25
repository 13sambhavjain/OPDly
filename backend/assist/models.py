from django.conf import settings
from django.db import models

from clinics.models import ClinicScoped
from scans.models import Scan
from visits.models import Visit


class Job(ClinicScoped):
    """Something for the extraction service to read: a scan, or text to turn into fields.

    The job goes on a queue by its ID alone. The service asks for it, reads it,
    and sends back suggestions, which are only ever suggestions (D-0004, D-0017).
    """

    class Kind(models.TextChoices):
        TEXT = "text", "Fill from text"
        SCAN = "scan", "Read a scan"

    class Status(models.TextChoices):
        QUEUED = "queued", "Waiting"
        RUNNING = "running", "Being read"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"

    kind = models.CharField(max_length=8, choices=Kind.choices)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.QUEUED)
    # A text job: the visit it was typed or dictated in, and the text.
    visit = models.ForeignKey(
        Visit, on_delete=models.CASCADE, null=True, blank=True, related_name="+"
    )
    text = models.TextField(blank=True)
    # A scan job: the scan to read.
    scan = models.ForeignKey(
        Scan, on_delete=models.CASCADE, null=True, blank=True, related_name="jobs"
    )
    # What the service suggested, as checked on arrival. Kept as it came, so what
    # a provider reads can be compared with what the doctor confirmed.
    suggestions = models.JSONField(default=list, blank=True)
    # Which provider read it, as the service names it.
    provider = models.CharField(max_length=60, blank=True)
    # Why it failed, in words for the screen.
    error = models.CharField(max_length=300, blank=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.get_kind_display()} #{self.pk}: {self.get_status_display()}"
