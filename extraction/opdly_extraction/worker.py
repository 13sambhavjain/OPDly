"""Taking jobs from the queue, one at a time.

A message on the queue is a job's ID. For each one the worker asks the main
backend what to read, reads it with the provider, and sends back suggestions or
the reason there are none. Only then is the message deleted, so a job that was
being read when the service stopped comes back after the queue's visibility
timeout and is read again.
"""

import json
import logging
import threading

import boto3
import httpx
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from .config import Settings
from .providers import Provider, Unreadable
from .schemas import JobInput, Suggestion

logger = logging.getLogger("opdly.extraction")

FAILED = "This couldn't be read. Try again, or type it in."
# The backend refuses more suggestions than this from one job.
MAX_SUGGESTIONS = 100


def sqs_client(settings: Settings):
    local = bool(settings.opdly_aws_endpoint_url)
    return boto3.client(
        "sqs",
        region_name=settings.opdly_aws_region,
        endpoint_url=settings.opdly_aws_endpoint_url or None,
        # The local stand-in takes any credentials. In production they are found the usual way.
        aws_access_key_id="local" if local else None,
        aws_secret_access_key="local" if local else None,
        config=Config(retries={"max_attempts": 2, "mode": "standard"}),
    )


def backend_client(settings: Settings) -> httpx.Client:
    return httpx.Client(
        base_url=settings.opdly_backend_url.rstrip("/") + "/api/assist/service",
        headers={"Authorization": f"Bearer {settings.extraction_service_token}"},
        timeout=10,
    )


class Worker:
    def __init__(self, settings: Settings, provider: Provider, sqs=None, backend=None, files=None):
        self.settings = settings
        self.provider = provider
        self.sqs = sqs or sqs_client(settings)
        self.backend = backend or backend_client(settings)
        # Fetches a scan's file by its link.
        self.files = files or httpx.Client(timeout=20, follow_redirects=False)
        self.queue_url: str | None = None
        self.handled = 0
        self.failed = 0
        self.last_error = ""

    # ---- the loop

    def run(self, stop: threading.Event) -> None:
        logger.info("Taking jobs from %s with the %s provider", self.settings.extraction_queue,
                    self.provider.name)  # fmt: skip
        while not stop.is_set():
            try:
                self.poll()
                self.last_error = ""
            except (BotoCoreError, ClientError, httpx.HTTPError) as exc:
                # The queue or the backend is away: wait, and try again.
                if str(exc) != self.last_error:
                    logger.warning("Waiting: %s", exc)
                self.last_error = str(exc)
                self.queue_url = None
                stop.wait(3)

    def poll(self) -> int:
        """Wait a few seconds for a job, and handle what arrives. Returns how many."""
        if self.queue_url is None:
            self.queue_url = self.sqs.get_queue_url(QueueName=self.settings.extraction_queue)[
                "QueueUrl"
            ]
        response = self.sqs.receive_message(
            QueueUrl=self.queue_url,
            MaxNumberOfMessages=1,
            WaitTimeSeconds=self.settings.extraction_wait_seconds,
            AttributeNames=["ApproximateReceiveCount"],
        )
        messages = response.get("Messages", [])
        for message in messages:
            if self.handle(message):
                self.sqs.delete_message(
                    QueueUrl=self.queue_url, ReceiptHandle=message["ReceiptHandle"]
                )
        return len(messages)

    # ---- one job

    def handle(self, message: dict) -> bool:
        """Read one job. True when its message is done with and can be deleted."""
        tries = int(message.get("Attributes", {}).get("ApproximateReceiveCount", "1"))
        last_try = tries >= self.settings.extraction_max_tries
        try:
            job_id = int(json.loads(message["Body"])["job_id"])
        except ValueError, KeyError, TypeError:
            logger.warning("Dropped a message that isn't a job: %.80s", message.get("Body"))
            return True
        asked = self.backend.get(f"/jobs/{job_id}")
        if asked.status_code in (404, 409):
            # Deleted, or already answered.
            return True
        if asked.status_code >= 400:
            logger.warning("Job %s: the backend answered %s", job_id, asked.status_code)
            return last_try
        job = JobInput.model_validate(asked.json())
        try:
            answer = {"suggestions": self.read(job)}
            self.handled += 1
        except Unreadable as exc:
            answer = {"error": str(exc)}
            self.handled += 1
        except Exception:
            # A fault here, not in the document. Try again later, a few times.
            logger.exception("Job %s failed (try %s)", job_id, tries)
            self.failed += 1
            if not last_try:
                return False
            answer = {"error": FAILED}
        sent = self.backend.post(
            f"/jobs/{job_id}/result", json={"provider": self.provider.name, **answer}
        )
        if sent.status_code >= 400 and sent.status_code not in (404, 409):
            logger.warning("Job %s: the answer was refused with %s", job_id, sent.status_code)
            return last_try
        return True

    def read(self, job: JobInput) -> list[dict]:
        if job.kind == "text":
            suggestions = self.provider.from_text(job.text, job.hints)
        else:
            if job.file is None:
                raise Unreadable("There is no file to read.")
            suggestions = self.provider.from_file(
                self.fetch(job.file.url), job.file.content_type, job.file.kind, job.hints
            )
        return [_dump(s) for s in suggestions[:MAX_SUGGESTIONS]]

    def fetch(self, url: str) -> bytes:
        limit = self.settings.extraction_max_bytes
        with self.files.stream("GET", url) as response:
            response.raise_for_status()
            data = b""
            for piece in response.iter_bytes():
                data += piece
                if len(data) > limit:
                    raise Unreadable("This file is too large to read. It is saved as it is.")
        return data


def _dump(suggestion: Suggestion) -> dict:
    return suggestion.model_dump()
