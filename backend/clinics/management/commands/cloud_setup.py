from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from activity import store
from config import aws


class Command(BaseCommand):
    help = (
        "Create the bucket for scans, the queue for extraction jobs and the table for "
        "the activity log in the local stand-in for AWS, if they aren't there. "
        "scripts/services.sh runs it."
    )

    def handle(self, *args, **options):
        if not settings.AWS_ENDPOINT_URL:
            # Real buckets, queues and tables are made with the rest of the infrastructure.
            raise CommandError("OPDLY_AWS_ENDPOINT_URL isn't set: this is only for local use.")
        if settings.SCANS_BUCKET:
            s3 = aws.client("s3")
            names = [bucket["Name"] for bucket in s3.list_buckets()["Buckets"]]
            if settings.SCANS_BUCKET not in names:
                s3.create_bucket(
                    Bucket=settings.SCANS_BUCKET,
                    CreateBucketConfiguration={"LocationConstraint": settings.AWS_REGION},
                )
                self.stdout.write(f"Created the bucket {settings.SCANS_BUCKET}")
        if settings.EXTRACTION_QUEUE:
            sqs = aws.client("sqs")
            existing = sqs.list_queues(QueueNamePrefix=settings.EXTRACTION_QUEUE)
            if not existing.get("QueueUrls"):
                # A job being read is hidden from other readers for this long. If the
                # service stops meanwhile, the job comes back and is read again.
                sqs.create_queue(
                    QueueName=settings.EXTRACTION_QUEUE, Attributes={"VisibilityTimeout": "60"}
                )
                self.stdout.write(f"Created the queue {settings.EXTRACTION_QUEUE}")
        if settings.ACTIVITY_TABLE and store.create_table(settings.ACTIVITY_TABLE):
            self.stdout.write(f"Created the table {settings.ACTIVITY_TABLE}")
