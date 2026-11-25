from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from activity.log import send_waiting
from activity.models import OutboxEntry


class Command(BaseCommand):
    help = (
        "Send activity log entries that are waiting in PostgreSQL to the log in "
        "DynamoDB. Each change sends the waiting ones too; this is for when the log "
        "was away and nothing has changed since."
    )

    def handle(self, *args, **options):
        if not settings.ACTIVITY_TABLE:
            raise CommandError("ACTIVITY_TABLE isn't set, so entries stay in PostgreSQL.")
        total = 0
        while sent := send_waiting(retry_now=True):
            total += sent
        waiting = OutboxEntry.objects.filter(sent_at=None).count()
        self.stdout.write(f"Sent {total}; {waiting} still waiting.")
        if waiting:
            raise CommandError("The activity log can't be reached.")
