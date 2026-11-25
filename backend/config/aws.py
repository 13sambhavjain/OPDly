"""Clients for the AWS services OPDly uses: S3 for scans and SQS for jobs (D-0017),
and DynamoDB for the activity log (D-0018).

In local development and in tests nothing here reaches AWS. Locally,
OPDLY_AWS_ENDPOINT_URL points every client at moto, a stand-in that runs on this
computer (D-0007). In production it is empty, and the clients find AWS and their
credentials the usual way.
"""

from functools import cache

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings

# What a call raises when the service is away or refuses it.
AwsError = (BotoCoreError, ClientError)
__all__ = ["AwsError", "BotoCoreError", "ClientError", "client"]


@cache
def client(service: str):
    local = bool(settings.AWS_ENDPOINT_URL)
    quick = service == "dynamodb"
    return boto3.client(
        service,
        region_name=settings.AWS_REGION,
        endpoint_url=settings.AWS_ENDPOINT_URL or None,
        # The local stand-in takes any credentials. Naming them here keeps a real
        # AWS login on this computer out of it.
        aws_access_key_id="local" if local else None,
        aws_secret_access_key="local" if local else None,
        config=Config(
            # Short timeouts and one retry: a request must not hang on a service that is away.
            # The activity log gets one quick try: its entries wait and go with the next change.
            connect_timeout=1 if quick else 2,
            read_timeout=2 if quick else 5,
            retries={"max_attempts": 1 if quick else 2, "mode": "standard"},
            signature_version="s3v4",
            # The stand-in has no bucket subdomains, so the bucket goes in the path.
            s3={"addressing_style": "path" if local else "virtual"},
        ),
    )
