"""The streams screens listen on (D-0016)."""

import asyncio
import json

import pytest
from asgiref.sync import async_to_sync, sync_to_async
from django.db import connection
from django.test import AsyncClient

from accounts.models import Role
from conftest import ApiClient, intake, make_clinic, make_patient, make_user
from live import events
from queues.models import Queue, Token
from queues.services import create_token, current_state

pytestmark = pytest.mark.django_db


def token_for(clinic) -> Token:
    state = current_state(Queue.objects.get(clinic=clinic))
    return create_token(state, source=Token.Source.QR, intake=intake())


async def next_event(stream) -> dict:
    """The next event on a stream, passing over keep-alive lines."""
    async with asyncio.timeout(5):
        async for chunk in stream:
            text = chunk.decode()
            if text.startswith("data: "):
                return json.loads(text.removeprefix("data: "))
    raise AssertionError("The stream ended without an event.")


def run(scenario) -> None:
    """Run an async test body on this thread, inside this test's database transaction."""
    async_to_sync(scenario)()


async def logged_in(user) -> AsyncClient:
    client = AsyncClient()
    await client.aforce_login(user)
    return client


send = sync_to_async(events.send)


def test_a_staff_stream_hears_the_queue_and_staff_channels(doctor, clinic):
    async def scenario():
        client = await logged_in(doctor)
        response = await client.get("/api/events")
        assert response.status_code == 200
        assert response["Content-Type"] == "text/event-stream"
        assert response["Cache-Control"] == "no-store"
        stream = aiter(response)
        await send(events.queue_channel(clinic.pk), {"type": "queue"})
        assert await next_event(stream) == {"type": "queue"}
        await send(events.staff_channel(clinic.pk), {"type": "visit", "id": 7, "version": 3})
        assert await next_event(stream) == {"type": "visit", "id": 7, "version": 3}
        await stream.aclose()

    run(scenario)


def test_a_staff_stream_hears_nothing_from_another_clinic(doctor, clinic, db):
    other = make_clinic("other", "Other Clinic")

    async def scenario():
        client = await logged_in(doctor)
        stream = aiter(await client.get("/api/events"))
        await send(events.staff_channel(other.pk), {"type": "secret"})
        await send(events.queue_channel(other.pk), {"type": "secret"})
        await send(events.queue_channel(clinic.pk), {"type": "queue"})
        assert await next_event(stream) == {"type": "queue"}
        await stream.aclose()

    run(scenario)


def test_the_staff_stream_needs_a_staff_login(anon, clinic):
    patient_login = make_user(clinic, "patient", Role.PATIENT)
    no_clinic = make_user(None, "nobody", Role.DOCTOR)

    async def scenario():
        assert (await AsyncClient().get("/api/events")).status_code == 401
        assert (await (await logged_in(patient_login)).get("/api/events")).status_code == 403
        assert (await (await logged_in(no_clinic)).get("/api/events")).status_code == 403

    run(scenario)


def test_a_status_page_hears_only_that_the_queue_moved(clinic):
    token = token_for(clinic)

    async def scenario():
        response = await AsyncClient().get(f"/api/public/tokens/{token.status_key}/events")
        assert response.status_code == 200
        stream = aiter(response)
        # Sent first, so it would arrive first if this stream could hear it.
        await send(events.staff_channel(clinic.pk), {"type": "visit", "id": 7})
        await send(events.queue_channel(clinic.pk), {"type": "queue"})
        assert await next_event(stream) == {"type": "queue"}
        await stream.aclose()

    run(scenario)


def test_a_status_page_stream_needs_a_real_token_and_the_page_turned_on(clinic):
    token = token_for(clinic)
    url = f"/api/public/tokens/{token.status_key}/events"

    async def scenario():
        assert (await AsyncClient().get("/api/public/tokens/nope/events")).status_code == 404

        def turn_off():
            clinic.settings = {"queue": {"patient_status_page": False}}
            clinic.save(update_fields=["settings"])

        await sync_to_async(turn_off)()
        assert (await AsyncClient().get(url)).status_code == 404

    run(scenario)


def test_a_finished_token_has_nothing_more_to_hear(clinic):
    token = token_for(clinic)
    token.status = Token.Status.CANCELLED
    token.save()

    async def scenario():
        response = await AsyncClient().get(f"/api/public/tokens/{token.status_key}/events")
        # 204 tells the browser not to reconnect.
        assert response.status_code == 204

    run(scenario)


def test_a_stream_ends_by_itself_so_the_login_is_checked_again(doctor, settings):
    settings.LIVE_STREAM_SECONDS = 0.2

    async def scenario():
        client = await logged_in(doctor)
        response = await client.get("/api/events")
        chunks = [chunk.decode() async for chunk in response]
        assert chunks[0].startswith("retry: ")
        assert all(c.startswith(("retry: ", ":")) for c in chunks)

    run(scenario)


def test_a_quiet_stream_sends_keep_alive_lines(doctor, settings):
    settings.LIVE_STREAM_SECONDS = 0.5
    settings.LIVE_KEEPALIVE_SECONDS = 0.1

    async def scenario():
        client = await logged_in(doctor)
        chunks = [chunk.decode() async for chunk in await client.get("/api/events")]
        assert len([c for c in chunks if c == ": keep-alive\n\n"]) >= 3

    run(scenario)


def test_without_redis_the_screen_is_told_to_check_for_itself(doctor, clinic, settings):
    settings.REDIS_URL = "redis://localhost:1/0"
    token = token_for(clinic)

    async def scenario():
        client = await logged_in(doctor)
        assert (await client.get("/api/events")).status_code == 503
        url = f"/api/public/tokens/{token.status_key}/events"
        assert (await AsyncClient().get(url)).status_code == 503

    run(scenario)


@pytest.mark.django_db(transaction=True)
def test_an_open_stream_holds_no_database_connection(doctor):
    """A connection held for the life of each stream would run the database out of
    them with a few dozen phones waiting. Real transactions here: inside a test's
    usual one, the connection has to stay open."""

    async def scenario():
        client = await logged_in(doctor)
        stream = aiter(await client.get("/api/events"))
        await anext(stream)
        assert await sync_to_async(lambda: connection.connection)() is None
        await stream.aclose()

    run(scenario)


def test_too_many_streams_are_refused(doctor, settings):
    settings.LIVE_MAX_STREAMS = 0

    async def scenario():
        client = await logged_in(doctor)
        assert (await client.get("/api/events")).status_code == 503

    run(scenario)


def test_runserver_has_no_streams_and_the_rest_still_works(doctor_client, clinic):
    """Under runserver (WSGI, as this test client is) a stream would tie up a thread."""
    assert doctor_client.get_json("/events").status_code == 503
    assert doctor_client.get_json("/queue/today").status_code == 200


def test_a_status_page_says_go_to_the_nurse_until_they_are_done(
    doctor_client, nurse_client, clinic
):
    patient = make_patient(clinic, 1)
    made = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data
    key = Token.objects.get(pk=made["id"]).status_key
    visit = doctor_client.post_json("/visits", {"token_id": made["id"]}).data
    anon = ApiClient()

    assert anon.get_json(f"/public/tokens/{key}").data["go_to_nurse"] is False
    doctor_client.post_json(f"/visits/{visit['id']}/finish", {"handoff": "nurses"})
    status = anon.get_json(f"/public/tokens/{key}").data
    assert status["status"] == "done"
    assert status["go_to_nurse"] is True

    # Still able to change, so the stream stays open.
    async def stream_opens():
        response = await AsyncClient().get(f"/api/public/tokens/{key}/events")
        assert response.status_code == 200
        await aiter(response).aclose()

    run(stream_opens)

    handoff = nurse_client.get_json("/handoffs").data[0]
    nurse_client.put_json(f"/handoffs/{handoff['id']}/done", {"done": True})
    assert anon.get_json(f"/public/tokens/{key}").data["go_to_nurse"] is False


def test_sent_straight_home_is_not_go_to_the_nurse(doctor_client, nurse_client, clinic):
    patient = make_patient(clinic, 1)
    made = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data
    key = Token.objects.get(pk=made["id"]).status_key
    visit = doctor_client.post_json("/visits", {"token_id": made["id"]}).data
    doctor_client.post_json(f"/visits/{visit['id']}/finish", {"handoff": "patient"})
    assert ApiClient().get_json(f"/public/tokens/{key}").data["go_to_nurse"] is False
