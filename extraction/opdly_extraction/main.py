"""The service's web side: it starts the worker, and says how it is doing.

    uvicorn opdly_extraction.main:app --port 8100

Jobs don't arrive over HTTP. They come from the queue (worker.py), so the
service needs no address the backend can reach, and can run behind a clinic's
router.
"""

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI

from . import providers, reading
from .config import Settings
from .worker import Worker

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("opdly.extraction")

state: dict = {"worker": None, "thread": None, "problem": ""}


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings()
    stop = threading.Event()
    if not settings.extraction_queue or not settings.extraction_service_token:
        state["problem"] = "EXTRACTION_QUEUE or EXTRACTION_SERVICE_TOKEN isn't set: taking no jobs."
        logger.warning(state["problem"])
    else:
        worker = Worker(settings, providers.get(settings.extraction_provider))
        thread = threading.Thread(target=worker.run, args=(stop,), name="jobs", daemon=True)
        thread.start()
        state.update(worker=worker, thread=thread)
    yield
    stop.set()
    if state["thread"]:
        state["thread"].join(timeout=settings.extraction_wait_seconds + 2)


app = FastAPI(title="OPDly extraction service", version="0.1.0", lifespan=lifespan)


@app.get("/health")
def health() -> dict:
    """Whether jobs are being taken, by which provider, and how many so far."""
    worker: Worker | None = state["worker"]
    thread: threading.Thread | None = state["thread"]
    return {
        "taking_jobs": bool(thread and thread.is_alive()),
        "provider": worker.provider.name if worker else None,
        "reads_photos": reading.ocr_available(),
        "handled": worker.handled if worker else 0,
        "failed": worker.failed if worker else 0,
        "waiting_on": (worker.last_error if worker else state["problem"]) or None,
    }
