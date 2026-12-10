from django.conf import settings
from django.db import connection
from django.http import HttpRequest
from ninja import NinjaAPI, Schema, Status

from accounts.api import router as auth_router
from activity.api import router as activity_router
from assist.api import router as assist_router
from assist.api import service_router
from billing.api import router as billing_router
from catalogue.api import router as catalogue_router
from clinics.api import router as clinic_router
from clinics.fields import FieldError
from handoffs.api import router as handoffs_router
from live.api import router as editing_router
from medicines.api import router as medicines_router
from patients.api import router as patients_router
from prescriptions.api import router as sets_router
from printing.api import router as printing_router
from queues.api import public_router
from queues.api import router as queue_router
from queues.services import QueueError
from scans.api import router as scans_router
from visits.api import router as visits_router

# The interactive docs at /api/docs only in development. The web app's types come
# from the schema by a command (npm run api:types), which doesn't need them.
api = NinjaAPI(
    title="OPDly API",
    version="0.1.0",
    docs_url="/docs" if settings.DEBUG else None,
    openapi_url="/openapi.json" if settings.DEBUG else None,
)

api.add_router("/auth", auth_router)
api.add_router("/clinic", clinic_router)
api.add_router("/public", public_router)
api.add_router("/queue", queue_router)
api.add_router("/patients", patients_router)
api.add_router("/visits", visits_router)
api.add_router("/medicines", medicines_router)
api.add_router("/catalogue", catalogue_router)
api.add_router("/sets", sets_router)
api.add_router("/billing", billing_router)
api.add_router("/handoffs", handoffs_router)
api.add_router("/printing", printing_router)
api.add_router("/editing", editing_router)
api.add_router("/scans", scans_router)
api.add_router("/assist", assist_router)
api.add_router("/activity", activity_router)
# The extraction service's own endpoints (D-0017). No staff login reaches them.
api.add_router("/assist/service", service_router)


class HealthOut(Schema):
    database: bool
    # Live updates and rate limits. The app works without it, more slowly (D-0016).
    redis: bool


@api.get("/health", response={200: HealthOut, 503: HealthOut}, tags=["health"])
def health(request: HttpRequest):
    """Whether this server can answer: 503 when it can't reach the database.

    For the proxy in front and for deploys, which wait for it. No login.
    """
    from live.events import client

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        database = True
    except Exception:
        database = False
    try:
        redis = bool(client().ping())
    except Exception:
        redis = False
    return Status(200 if database else 503, HealthOut(database=database, redis=redis))


@api.exception_handler(QueueError)
def queue_error(request: HttpRequest, exc: QueueError):
    return api.create_response(request, {"detail": exc.message}, status=exc.status)


@api.exception_handler(FieldError)
def field_error(request: HttpRequest, exc: FieldError):
    return api.create_response(request, {"detail": str(exc)}, status=422)
