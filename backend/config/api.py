from django.http import HttpRequest
from ninja import NinjaAPI

from accounts.api import router as auth_router
from patients.api import router as patients_router
from queues.api import public_router
from queues.api import router as queue_router
from queues.services import QueueError
from visits.api import router as visits_router

api = NinjaAPI(title="OPDly API", version="0.1.0")

api.add_router("/auth", auth_router)
api.add_router("/public", public_router)
api.add_router("/queue", queue_router)
api.add_router("/patients", patients_router)
api.add_router("/visits", visits_router)


@api.exception_handler(QueueError)
def queue_error(request: HttpRequest, exc: QueueError):
    return api.create_response(request, {"detail": exc.message}, status=exc.status)
