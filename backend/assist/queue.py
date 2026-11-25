"""The queue the extraction service takes its jobs from: SQS (D-0017).

A message is a job's ID and nothing else. The service asks this backend for the
job, so no patient data waits in the queue, and what the service may see is
decided in one place.
"""

import json
from functools import cache

from django.conf import settings

from config import aws


def available() -> bool:
    return bool(settings.EXTRACTION_QUEUE)


@cache
def _url() -> str:
    return aws.client("sqs").get_queue_url(QueueName=settings.EXTRACTION_QUEUE)["QueueUrl"]


def send(job_id: int) -> None:
    """Raises aws.AwsError when the queue can't be reached."""
    aws.client("sqs").send_message(QueueUrl=_url(), MessageBody=json.dumps({"job_id": job_id}))
