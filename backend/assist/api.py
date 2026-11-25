import hmac

from django.conf import settings
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Field, Router, Schema, Status
from ninja.errors import HttpError
from ninja.security import HttpBearer

from accounts.permissions import can
from accounts.security import nurse_auth
from visits.models import Visit

from . import services
from .models import Job
from .suggestions import MAX_SUGGESTIONS, Section, Suggestion, in_order

router = Router(tags=["assist"], auth=nurse_auth)


class FillIn(Schema):
    visit_id: int
    # What the doctor dictated or typed, e.g. "fever 3 days, dry cough".
    text: str = Field(min_length=1, max_length=5000)


class JobSuggestionOut(Schema):
    # Its place in the job's list.
    id: int
    section: Section
    values: dict[str, str]
    # The piece of text it was read from.
    source: str
    # A medicine, test or procedure whose name is on the clinic's list: that item.
    list_id: int | None


class JobOut(Schema):
    id: int
    kind: str
    # queued, running, done or failed.
    status: str
    # Why it failed, in words for the screen.
    error: str
    provider: str
    suggestions: list[JobSuggestionOut]


def job_out(job: Job, clinic) -> JobOut:
    ids = services.list_ids(clinic, job.suggestions)
    return JobOut(
        id=job.pk,
        kind=job.kind,
        status=job.status,
        error=job.error,
        provider=job.provider,
        suggestions=[
            JobSuggestionOut(
                id=index,
                list_id=ids[index],
                section=suggestion["section"],
                values=in_order(suggestion["section"], suggestion["values"]),
                source=suggestion["source"],
            )
            for index, suggestion in enumerate(job.suggestions)
        ],
    )


@router.post("/fill", response={201: JobOut})
def fill_from_text(request: HttpRequest, data: FillIn):
    """Turn dictated or typed text into suggestions for a visit (requirements §10).

    The answer comes later, from the extraction service: fetch the job again
    when a live update names it. Nothing is written in the visit; the web app
    adds what the doctor accepts.
    """
    user = request.auth
    if not can(user, "write_visit"):
        raise HttpError(403, "You don't have permission to write in a visit.")
    if not user.clinic.get_settings().assist.fill_from_text:
        raise HttpError(409, "Fill from text is switched off for this clinic (Settings).")
    visit = get_object_or_404(
        Visit.objects.select_related("patient__clinic"), pk=data.visit_id, clinic=user.clinic
    )
    if visit.status != Visit.Status.IN_PROGRESS:
        raise HttpError(409, "This visit is finished.")
    text = data.text.strip()
    if not text:
        raise HttpError(422, "Type or dictate something first.")
    try:
        job = services.fill_from_text(visit, text, user)
    except services.AssistError as exc:
        raise HttpError(exc.status, exc.message) from exc
    return Status(201, job_out(job, user.clinic))


@router.get("/jobs/{job_id}", response=JobOut)
def get_job(request: HttpRequest, job_id: int):
    job = get_object_or_404(Job, pk=job_id, clinic=request.auth.clinic)
    return job_out(services.settle(job), request.auth.clinic)


class ServiceAuth(HttpBearer):
    """The extraction service, which proves itself with a shared token (D-0017).

    It has no login and belongs to no clinic: it can only ask for a job by its
    ID and answer it.
    """

    def authenticate(self, request: HttpRequest, token: str) -> str | None:
        expected = settings.EXTRACTION_SERVICE_TOKEN
        if expected and hmac.compare_digest(token.encode(), expected.encode()):
            return "extraction-service"
        return None


service_router = Router(tags=["extraction service"], auth=ServiceAuth())


class JobFileOut(Schema):
    # A link to the file that works for a few minutes.
    url: str
    content_type: str
    # prescription, report or other: what the clinic said the document is.
    kind: str


class HintsOut(Schema):
    symptoms: list[str]
    medicines: list[str]
    tests: list[str]
    procedures: list[str]


class JobInputOut(Schema):
    id: int
    kind: str
    # A text job: what to turn into fields.
    text: str
    # A scan job: the file to read.
    file: JobFileOut | None
    # Names on the clinic's lists, to spell what is read the clinic's way.
    hints: HintsOut


class ResultIn(Schema):
    provider: str = Field(default="", max_length=60)
    suggestions: list[Suggestion] = Field(default_factory=list, max_length=MAX_SUGGESTIONS)
    # Set when the job couldn't be read: why, in words for the screen.
    error: str = Field(default="", max_length=300)


def _job(job_id: int, for_update: bool = False) -> Job:
    jobs = Job.objects.select_related("scan__patient__clinic", "visit__patient__clinic")
    if for_update:
        jobs = jobs.select_for_update(of=("self",))
    return get_object_or_404(jobs, pk=job_id)


@service_router.get("/jobs/{job_id}", response=JobInputOut)
def take_job(request: HttpRequest, job_id: int):
    """What to read. Asking marks the job as being read; asking again is harmless."""
    job = _job(job_id, for_update=True)
    try:
        services.take(job)
    except services.AssistError as exc:
        raise HttpError(exc.status, exc.message) from exc
    return services.job_input(job)


@service_router.post("/jobs/{job_id}/result", response={204: None})
def answer_job(request: HttpRequest, job_id: int, data: ResultIn):
    """The suggestions, or why there are none."""
    job = _job(job_id, for_update=True)
    try:
        services.finish(job, data.provider, data.suggestions, data.error.strip())
    except services.AssistError as exc:
        raise HttpError(exc.status, exc.message) from exc
    return Status(204, None)
