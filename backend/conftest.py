"""Shared test fixtures.

The tests talk to the backend over HTTP, the way the web app does, so a module
can be rewritten from scratch and checked against the same tests.
"""

import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
import time_machine
from django.core.cache import cache
from django.test import Client

from accounts.models import Role, User
from clinics.models import Clinic, Department, Facility, Location
from patients.models import Patient
from queues.models import Queue

IST = ZoneInfo("Asia/Kolkata")
# A Monday, inside the default morning OPD window (09:00-13:00).
OPD_MORNING = datetime(2026, 10, 26, 10, 0, tzinfo=IST)


@pytest.fixture(autouse=True)
def local_cache(settings):
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    cache.clear()


@pytest.fixture(autouse=True)
def no_cloud(settings):
    """Whatever this machine's .env says, a test starts with no bucket, no queue and
    no activity table: log entries stay in PostgreSQL. The `cloud` fixture gives it all three."""
    settings.AWS_ENDPOINT_URL = ""
    settings.S3_BROWSER_URL = ""
    settings.SCANS_BUCKET = ""
    settings.EXTRACTION_QUEUE = ""
    settings.EXTRACTION_SERVICE_TOKEN = ""
    settings.ACTIVITY_TABLE = ""


class Cloud:
    """S3, SQS and DynamoDB as a test sees them, and the extraction service's side of a job."""

    TOKEN = "test-service-token"

    def __init__(self, s3, sqs, dynamodb, bucket: str, queue_url: str, table: str):
        self.s3, self.sqs, self.bucket, self.queue_url = s3, sqs, bucket, queue_url
        self.dynamodb, self.table = dynamodb, table
        self.service = ApiClient(headers={"Authorization": f"Bearer {self.TOKEN}"})

    def queued(self) -> list[dict]:
        """The messages waiting on the queue, taken off it."""
        found = self.sqs.receive_message(QueueUrl=self.queue_url, MaxNumberOfMessages=10)
        messages = found.get("Messages", [])
        for message in messages:
            self.sqs.delete_message(QueueUrl=self.queue_url, ReceiptHandle=message["ReceiptHandle"])
        return [json.loads(message["Body"]) for message in messages]

    def stored(self) -> list[str]:
        """The keys of the files in the bucket."""
        found = self.s3.list_objects_v2(Bucket=self.bucket)
        return [item["Key"] for item in found.get("Contents", [])]

    def logged(self) -> list[dict]:
        """Every item in the activity table, as stored."""
        return self.dynamodb.scan(TableName=self.table)["Items"]

    def answer(self, job_id: int, suggestions: list | None = None, **more):
        """Answer a job as the extraction service would."""
        body = {"provider": "test", "suggestions": suggestions or [], **more}
        return self.service.post_json(f"/assist/service/jobs/{job_id}/result", body)


@pytest.fixture
def cloud(settings):
    """A bucket, a queue and the activity table, stood in for by moto inside this process
    (D-0007)."""
    from moto import mock_aws

    from activity import store
    from assist import queue
    from config import aws

    settings.SCANS_BUCKET = "test-scans"
    settings.EXTRACTION_QUEUE = "test-extraction"
    settings.EXTRACTION_SERVICE_TOKEN = Cloud.TOKEN
    settings.ACTIVITY_TABLE = "test-activity"
    with mock_aws():
        aws.client.cache_clear()
        queue._url.cache_clear()
        s3, sqs = aws.client("s3"), aws.client("sqs")
        s3.create_bucket(
            Bucket=settings.SCANS_BUCKET,
            CreateBucketConfiguration={"LocationConstraint": settings.AWS_REGION},
        )
        queue_url = sqs.create_queue(QueueName=settings.EXTRACTION_QUEUE)["QueueUrl"]
        store.create_table(settings.ACTIVITY_TABLE)
        yield Cloud(
            s3,
            sqs,
            aws.client("dynamodb"),
            settings.SCANS_BUCKET,
            queue_url,
            settings.ACTIVITY_TABLE,
        )
    aws.client.cache_clear()
    queue._url.cache_clear()


@pytest.fixture
def committed(django_capture_on_commit_callbacks):
    """Runs a request as a real one would end: what waits for the commit happens,
    such as putting a job on the queue."""

    def run(request):
        with django_capture_on_commit_callbacks(execute=True):
            return request()

    return run


@pytest.fixture
def travel():
    """Move the clock: travel(datetime) can be called many times in one test."""
    traveller = None

    def go(when: datetime):
        nonlocal traveller
        if traveller is not None:
            traveller.stop()
        traveller = time_machine.travel(when, tick=False)
        traveller.start()

    yield go
    if traveller is not None:
        traveller.stop()


@pytest.fixture
def opd_time(travel):
    travel(OPD_MORNING)


def make_clinic(slug: str = "test", name: str = "Test Clinic") -> Clinic:
    clinic = Clinic.objects.create(name=name, slug=slug)
    facility = Facility.objects.create(clinic=clinic, name="Main")
    department = Department.objects.create(clinic=clinic, facility=facility, name="General")
    location = Location.objects.create(clinic=clinic, department=department, name="Room 1")
    Queue.objects.create(clinic=clinic, location=location, service="OPD")
    return clinic


def make_user(clinic: Clinic | None, username: str, role: Role) -> User:
    return User.objects.create_user(
        username=username, password="test-password-123", clinic=clinic, role=role
    )


@pytest.fixture
def clinic(db) -> Clinic:
    return make_clinic()


@pytest.fixture
def queue(clinic) -> Queue:
    return Queue.objects.get(clinic=clinic)


@pytest.fixture
def doctor(clinic) -> User:
    return make_user(clinic, "doctor", Role.DOCTOR)


@pytest.fixture
def nurse(clinic) -> User:
    return make_user(clinic, "nurse", Role.NURSE)


class ApiClient(Client):
    """A test client that sends and reads JSON, with paths relative to /api."""

    def call(self, method: str, path: str, data=None, **extra):
        kwargs = {"content_type": "application/json"}
        if data is not None:
            kwargs["data"] = json.dumps(data, default=str)
        response = getattr(self, method)(f"/api{path}", **kwargs, **extra)
        response.data = response.json() if response.content else None
        return response

    def get_json(self, path: str, **extra):
        response = self.get(f"/api{path}", **extra)
        response.data = response.json() if response.content else None
        return response

    def post_json(self, path: str, data=None, **extra):
        return self.call("post", path, data, **extra)

    def put_json(self, path: str, data=None, **extra):
        return self.call("put", path, data, **extra)

    def delete_json(self, path: str, **extra):
        return self.call("delete", path, **extra)


@pytest.fixture
def anon(db) -> ApiClient:
    return ApiClient()


@pytest.fixture
def doctor_client(doctor) -> ApiClient:
    client = ApiClient()
    client.force_login(doctor)
    return client


@pytest.fixture
def nurse_client(nurse) -> ApiClient:
    client = ApiClient()
    client.force_login(nurse)
    return client


def intake(**overrides) -> dict:
    data = {
        "name": "Asha Verma",
        "date_of_birth": "1990-05-14",
        "dob_approximate": False,
        "gender": "female",
        "place": "Rampur",
        "phone": "9876543210",
        "visited_before": False,
        "patient_id": "",
    }
    data.update(overrides)
    return data


def make_patient(clinic: Clinic, number: int, **fields) -> Patient:
    values = {
        "name": "Asha Verma",
        "date_of_birth": date(1990, 5, 14),
        "gender": "female",
        "place": "Rampur",
        "phone": "9876543210",
    }
    values.update(fields)
    return Patient.objects.create(clinic=clinic, clinic_patient_id=f"P-{number:05d}", **values)
