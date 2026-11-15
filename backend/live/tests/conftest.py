"""These tests use the real Redis (`sh scripts/services.sh start`), because what they
check is what passes through it. A prefix for each test keeps them apart from each
other and from a development server on the same Redis."""

import json
import uuid

import pytest
import redis
from django.conf import settings as django_settings

from live import events


@pytest.fixture(autouse=True)
def live_prefix(settings):
    settings.LIVE_PREFIX = f"test-{uuid.uuid4().hex}"


class Heard:
    """Everything published to one clinic's channels, read from Redis as a screen would."""

    def __init__(self, clinic_id: int):
        self.client = redis.Redis.from_url(django_settings.REDIS_URL, decode_responses=True)
        self.pubsub = self.client.pubsub(ignore_subscribe_messages=True)
        self.queue = events.queue_channel(clinic_id)
        self.staff = events.staff_channel(clinic_id)
        self.pubsub.subscribe(self.queue, self.staff)
        for _ in (self.queue, self.staff):
            self.pubsub.get_message(ignore_subscribe_messages=False, timeout=1)

    def read(self) -> list[tuple[str, dict]]:
        """What has arrived, as (queue or staff, event)."""
        found = []
        while message := self.pubsub.get_message(timeout=0.05):
            where = "queue" if message["channel"] == self.queue else "staff"
            found.append((where, json.loads(message["data"])))
        return found

    def close(self):
        self.pubsub.close()
        self.client.close()


@pytest.fixture
def heard(clinic):
    listener = Heard(clinic.pk)
    yield listener
    listener.close()
