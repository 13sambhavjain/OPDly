"""The streams screens listen on: server-sent events (D-0016).

These are plain async Django views, outside the Ninja API: an endless response
has no place in the OpenAPI schema, and an async view can't run inside the
transaction ATOMIC_REQUESTS opens for every other request.

A stream ends by itself every few minutes and the browser reconnects, which runs
the login and token checks again. It carries only events (`live.events`), so the
worst a stale one can leak is that something, somewhere in the clinic, changed.
"""

import time

import redis
import redis.asyncio as aioredis
from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.handlers.asgi import ASGIRequest
from django.db import connection, transaction
from django.http import HttpRequest, HttpResponse, JsonResponse, StreamingHttpResponse
from django.views.decorators.http import require_GET

from accounts.models import Role
from handoffs.services import with_the_nurses
from queues.models import Token

from .events import queue_channel, staff_channel

# How long the browser waits before reconnecting after a stream ends.
RECONNECT_MS = 3000

# Open streams in this process. Each holds one Redis connection and an idle thread.
_open_streams = 0


def _refused(status: int, detail: str) -> JsonResponse:
    return JsonResponse({"detail": detail}, status=status)


def _unavailable() -> JsonResponse:
    return _refused(503, "Live updates aren't available. The screen checks for changes instead.")


def _release_database() -> None:
    """A request keeps its database connection until the response ends, which here
    is minutes away. Thirty phones waiting must not hold thirty connections."""
    if not connection.in_atomic_block:  # A test's transaction has to survive.
        connection.close()


async def _stream(client: aioredis.Redis, pubsub):
    global _open_streams
    _open_streams += 1
    try:
        # Here, not in the view: middleware touches the session after the view returns.
        await sync_to_async(_release_database)()
        yield f"retry: {RECONNECT_MS}\n\n"
        ends_at = time.monotonic() + settings.LIVE_STREAM_SECONDS
        while (left := ends_at - time.monotonic()) > 0:
            wait = min(left, settings.LIVE_KEEPALIVE_SECONDS)
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=wait)
            # A comment line keeps proxies from closing a quiet connection.
            yield f"data: {message['data']}\n\n" if message else ": keep-alive\n\n"
    except redis.RedisError:
        pass  # The browser reconnects, and is told if Redis is still away.
    finally:
        _open_streams -= 1
        await pubsub.aclose()
        await client.aclose()


async def _open(request: HttpRequest, *channels: str) -> HttpResponse:
    # runserver can't hold a stream open without tying up a thread for good.
    if not isinstance(request, ASGIRequest) or _open_streams >= settings.LIVE_MAX_STREAMS:
        return _unavailable()
    client = aioredis.Redis.from_url(
        settings.REDIS_URL, decode_responses=True, socket_connect_timeout=1
    )
    pubsub = client.pubsub()
    try:
        # Before the response starts: once a screen sees the stream open, it is
        # subscribed, so what it fetches next can't miss a change.
        await pubsub.subscribe(*channels)
    except redis.RedisError:
        await client.aclose()
        return _unavailable()
    return StreamingHttpResponse(
        _stream(client, pubsub),
        content_type="text/event-stream",
        # X-Accel-Buffering: a proxy that buffers would hold events back.
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@require_GET
@transaction.non_atomic_requests
async def staff_events(request: HttpRequest) -> HttpResponse:
    """What staff screens listen on: everything that changes in the clinic."""
    user = await request.auser()
    if not user.is_authenticated:
        return _refused(401, "Unauthorized")
    if user.clinic_id is None or not user.has_role(Role.NURSE):
        return _refused(403, "You don't have permission to do this.")
    return await _open(request, queue_channel(user.clinic_id), staff_channel(user.clinic_id))


def _status_page_token(status_key: str) -> tuple[Token | None, bool]:
    """The token, if its status page is on, and whether its page can still change."""
    token = Token.objects.select_related("queue__clinic").filter(status_key=status_key).first()
    if token is None or not token.queue.clinic.get_settings().queue.patient_status_page:
        return None, False
    return token, token.status in Token.ACTIVE or with_the_nurses(token)


@require_GET
@transaction.non_atomic_requests
async def token_events(request: HttpRequest, status_key: str) -> HttpResponse:
    """What a patient's status page listens on: only that the queue moved. No login,
    so it hears nothing else, and nothing once the token can't change any more."""
    token, can_change = await sync_to_async(_status_page_token)(status_key)
    if token is None:
        return _refused(404, "Not found.")
    if not can_change:
        return HttpResponse(status=204)  # Tells the browser not to reconnect.
    return await _open(request, queue_channel(token.queue.clinic_id))
