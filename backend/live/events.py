"""Telling open screens that something changed (D-0016).

An event names what changed, never what it changed to. A screen that hears one
refetches through the API, where every permission check lives, so nothing about
a patient passes through Redis or reaches a stream.

Events go out once the request's transaction has committed, so a screen that
refetches straight away finds the change. Losing one does no lasting harm: the
screens also refetch on a slow timer and whenever their stream reconnects. So a
failure here is logged, and never fails the request.
"""

import json
import logging
from functools import cache, partial

import redis
from django.conf import settings
from django.db import transaction

logger = logging.getLogger(__name__)


@cache
def client() -> redis.Redis:
    # Short timeouts: a Redis that is away must not hold up saving a visit.
    return redis.Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=0.25,
        socket_timeout=0.25,
    )


def queue_channel(clinic_id: int) -> str:
    """What patients' status pages hear as well: only that the queue moved."""
    return f"{settings.LIVE_PREFIX}:clinic:{clinic_id}:queue"


def staff_channel(clinic_id: int) -> str:
    """What only staff screens hear."""
    return f"{settings.LIVE_PREFIX}:clinic:{clinic_id}:staff"


def send(channel: str, event: dict) -> None:
    try:
        client().publish(channel, json.dumps(event))
    except redis.RedisError as exc:
        logger.warning("Live update not sent: %s", exc)


def _publish(channel: str, **event) -> None:
    transaction.on_commit(partial(send, channel, event), robust=True)


def queue_changed(clinic_id: int) -> None:
    _publish(queue_channel(clinic_id), type="queue")


def handoffs_changed(clinic_id: int) -> None:
    _publish(staff_channel(clinic_id), type="handoffs")


def visit_changed(clinic_id: int, visit_id: int, version: int | None = None) -> None:
    """`version` is set when what was written changed. A screen already at that
    version has nothing to fetch. Ticks, bills and results don't change the version."""
    _publish(staff_channel(clinic_id), type="visit", id=visit_id, version=version)


def patient_changed(clinic_id: int) -> None:
    """A patient's details or history: anything showing a patient refetches."""
    _publish(staff_channel(clinic_id), type="patient")


def editing_changed(clinic_id: int, visit_id: int) -> None:
    _publish(staff_channel(clinic_id), type="editing", visit_id=visit_id)


def settings_changed(clinic_id: int) -> None:
    _publish(staff_channel(clinic_id), type="settings")


def scans_changed(clinic_id: int, patient_id: int) -> None:
    """A patient's scans, or what was read from one."""
    _publish(staff_channel(clinic_id), type="scans", patient_id=patient_id)


def job_changed(clinic_id: int, job_id: int) -> None:
    """The extraction service answered a job, or the job failed (D-0017)."""
    _publish(staff_channel(clinic_id), type="job", id=job_id)
