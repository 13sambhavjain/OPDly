"""The worker's side of a job: taken from the queue, read, answered, and only then deleted.

The queue is moto's SQS inside this process. The main backend is played by a
small handler that records what the worker asks and sends.
"""

import json

import boto3
import httpx
import pytest
from moto import mock_aws

from opdly_extraction.config import Settings
from opdly_extraction.providers import Unreadable, get
from opdly_extraction.schemas import Suggestion
from opdly_extraction.worker import FAILED, Worker

QUEUE = "test-extraction"
PDF = b"%PDF-1.4 not really a PDF"


class Backend:
    """Plays the main backend: knows some jobs, and keeps the answers it is sent."""

    def __init__(self):
        self.jobs: dict[int, dict] = {}
        self.answers: dict[int, dict] = {}
        self.refuse_answers_with: int | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer secret"
        parts = request.url.path.split("/")
        job_id = int(parts[parts.index("jobs") + 1])
        if request.method == "GET":
            if job_id not in self.jobs:
                return httpx.Response(404, json={"detail": "Not Found"})
            if job_id in self.answers:
                return httpx.Response(409, json={"detail": "Already finished."})
            return httpx.Response(200, json=self.jobs[job_id])
        if self.refuse_answers_with:
            return httpx.Response(self.refuse_answers_with, json={"detail": "No."})
        self.answers[job_id] = json.loads(request.content)
        return httpx.Response(204)


@pytest.fixture
def sqs():
    with mock_aws():
        client = boto3.client("sqs", region_name="ap-south-1")
        # Visibility 0: a message that isn't deleted can be received again at once.
        client.create_queue(QueueName=QUEUE, Attributes={"VisibilityTimeout": "0"})
        yield client


@pytest.fixture
def backend() -> Backend:
    return Backend()


def make_worker(sqs, backend, provider=None, files=None) -> Worker:
    settings = Settings(
        _env_file=None,
        extraction_queue=QUEUE,
        extraction_service_token="secret",
        extraction_wait_seconds=0,
        extraction_max_tries=3,
        extraction_max_bytes=1000,
    )
    return Worker(
        settings,
        provider or get("rules"),
        sqs=sqs,
        backend=httpx.Client(
            base_url="http://backend/api/assist/service",
            headers={"Authorization": "Bearer secret"},
            transport=httpx.MockTransport(backend),
        ),
        files=httpx.Client(
            transport=httpx.MockTransport(
                files or (lambda request: httpx.Response(200, content=PDF))
            )
        ),
    )


def send(sqs, body: dict | str) -> None:
    url = sqs.get_queue_url(QueueName=QUEUE)["QueueUrl"]
    sqs.send_message(QueueUrl=url, MessageBody=body if isinstance(body, str) else json.dumps(body))


def waiting(sqs) -> int:
    url = sqs.get_queue_url(QueueName=QUEUE)["QueueUrl"]
    attributes = sqs.get_queue_attributes(
        QueueUrl=url, AttributeNames=["ApproximateNumberOfMessages"]
    )
    return int(attributes["Attributes"]["ApproximateNumberOfMessages"])


def text_job(job_id: int, text: str) -> dict:
    return {"id": job_id, "kind": "text", "text": text, "hints": {"symptoms": ["Fever"]}}


def scan_job(job_id: int, content_type: str = "application/pdf") -> dict:
    file = {"url": "http://bucket/scan", "content_type": content_type, "kind": "prescription"}
    return {"id": job_id, "kind": "scan", "file": file, "hints": {}}


def test_a_text_job_is_read_answered_and_taken_off_the_queue(sqs, backend):
    backend.jobs[7] = text_job(7, "fever for 3 days")
    send(sqs, {"job_id": 7})
    worker = make_worker(sqs, backend)
    assert worker.poll() == 1
    assert backend.answers[7] == {
        "provider": "rules",
        "suggestions": [
            {
                "section": "symptoms",
                "values": {"name": "Fever", "duration": "3 days"},
                "source": "fever for 3 days",
            }
        ],
    }
    assert waiting(sqs) == 0
    assert worker.handled == 1
    assert worker.poll() == 0


def test_a_job_that_is_gone_or_already_answered_is_dropped(sqs, backend):
    backend.jobs[2] = text_job(2, "fever")
    backend.answers[2] = {}
    for body in ({"job_id": 1}, {"job_id": 2}, "not a job", {"something": "else"}):
        send(sqs, body)
    worker = make_worker(sqs, backend)
    while worker.poll():
        pass
    assert waiting(sqs) == 0
    assert backend.answers == {2: {}}


def test_a_document_that_cannot_be_read_is_answered_with_the_reason(sqs, backend):
    backend.jobs[3] = scan_job(3)
    send(sqs, {"job_id": 3})
    make_worker(sqs, backend).poll()
    answer = backend.answers[3]
    assert "suggestions" not in answer
    assert "couldn't be opened" in answer["error"]
    assert waiting(sqs) == 0


def test_a_file_that_is_too_large_is_not_read(sqs, backend):
    backend.jobs[4] = scan_job(4)
    send(sqs, {"job_id": 4})
    big = lambda request: httpx.Response(200, content=b"x" * 5000)  # noqa: E731
    make_worker(sqs, backend, files=big).poll()
    assert "too large" in backend.answers[4]["error"]


class Broken:
    name = "broken"

    def __init__(self):
        self.calls = 0

    def from_text(self, text, hints):
        self.calls += 1
        raise RuntimeError("a fault in the provider")

    def from_file(self, data, content_type, kind, hints):
        raise Unreadable("no")


def test_a_fault_is_tried_again_and_then_given_up_on(sqs, backend):
    backend.jobs[5] = text_job(5, "fever")
    send(sqs, {"job_id": 5})
    provider = Broken()
    worker = make_worker(sqs, backend, provider=provider)
    # Twice it stays on the queue, unanswered.
    for _ in range(2):
        assert worker.poll() == 1
        assert backend.answers == {} and waiting(sqs) == 1
    # The third time is the last: the job is answered as failed.
    assert worker.poll() == 1
    assert backend.answers[5] == {"provider": "broken", "error": FAILED}
    assert waiting(sqs) == 0
    assert (provider.calls, worker.failed) == (3, 3)


def test_an_answer_the_backend_cannot_take_now_is_sent_again_later(sqs, backend):
    backend.jobs[6] = text_job(6, "fever")
    send(sqs, {"job_id": 6})
    backend.refuse_answers_with = 503
    worker = make_worker(sqs, backend)
    worker.poll()
    assert waiting(sqs) == 1
    backend.refuse_answers_with = None
    worker.poll()
    assert 6 in backend.answers and waiting(sqs) == 0


def test_no_more_suggestions_are_sent_than_the_backend_takes(sqs, backend):
    class Chatty(Broken):
        def from_text(self, text, hints):
            return [
                Suggestion(section="symptoms", values={"name": f"Symptom {n}"}) for n in range(150)
            ]

    backend.jobs[8] = text_job(8, "everything")
    send(sqs, {"job_id": 8})
    make_worker(sqs, backend, provider=Chatty()).poll()
    assert len(backend.answers[8]["suggestions"]) == 100


def test_an_unknown_provider_is_named():
    with pytest.raises(ValueError, match="Known: rules"):
        get("magic")
