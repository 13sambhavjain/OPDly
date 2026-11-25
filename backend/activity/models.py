from django.db import models

from clinics.models import ClinicScoped


class OutboxEntry(ClinicScoped):
    """An activity log entry on its way to DynamoDB (D-0018).

    It is written in the same transaction as the change it describes, so a change
    that is rolled back leaves no entry and a change that is kept always has one.
    Once the transaction commits, it is sent to the log in DynamoDB. If the log
    can't be reached, it waits here and goes with the next one.

    A sent entry stays here a few minutes more, because DynamoDB's indexes can
    take a moment to show a new entry. Screens read both places, so an entry
    shows as soon as it is made.

    The visit, patient and user are plain numbers, not links: an entry outlives
    a visit that is discarded, or a patient whose record is erased.
    """

    id = models.UUIDField(primary_key=True)
    at = models.DateTimeField()
    # The clinic's date at that moment: the log is read a day at a time.
    day = models.DateField()
    visit_id = models.PositiveIntegerField(null=True, blank=True)
    patient_id = models.PositiveIntegerField(null=True, blank=True)
    user_id = models.PositiveIntegerField(null=True, blank=True)
    # The entry as it is written to the log.
    data = models.JSONField()
    # When the log accepted it. Empty while it waits.
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name_plural = "outbox entries"
        indexes = [
            models.Index(fields=["sent_at", "at"]),
            models.Index(fields=["clinic", "visit_id"]),
            models.Index(fields=["clinic", "patient_id"]),
            models.Index(fields=["clinic", "day"]),
        ]

    def __str__(self):
        return f"{self.data.get('action')} at {self.at:%Y-%m-%d %H:%M}"
