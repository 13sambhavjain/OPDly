from django.http import HttpRequest
from ninja import NinjaAPI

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

api = NinjaAPI(title="OPDly API", version="0.1.0")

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


@api.exception_handler(QueueError)
def queue_error(request: HttpRequest, exc: QueueError):
    return api.create_response(request, {"detail": exc.message}, status=exc.status)


@api.exception_handler(FieldError)
def field_error(request: HttpRequest, exc: FieldError):
    return api.create_response(request, {"detail": str(exc)}, status=422)
