"""The QR form and the patient's status page."""

from datetime import datetime

import pytest
import redis
from ninja.throttling import SimpleRateThrottle

from conftest import IST, intake
from queues.models import QueueDay
from queues.services import current_state

pytestmark = pytest.mark.usefixtures("opd_time")


def code_for_today(queue) -> str:
    """The code shown on the clinic screen today."""
    return current_state(queue).day.join_code


@pytest.fixture
def code(queue) -> str:
    return code_for_today(queue)


def join(client, code: str, device_key: str = "device-1", **fields):
    body = {**intake(**fields), "code": code, "device_key": device_key, "language": "en"}
    return client.post_json("/public/clinics/test/join", body)


def test_patients_can_still_join_with_redis_away(anon, code, monkeypatch):
    """The rate limit counts in Redis. A patient turned away by that is worse than no limit."""

    class Away:
        def get(self, *args, **kwargs):
            raise redis.ConnectionError("Redis is away")

    monkeypatch.setattr(SimpleRateThrottle, "cache", Away())
    assert join(anon, code).status_code == 201


def test_clinic_info(anon, clinic):
    response = anon.get_json("/public/clinics/test")
    assert response.status_code == 200
    assert response.data["name"] == "Test Clinic"
    assert response.data["is_open"] is True
    assert response.data["hours_today"] == [
        {"start": "09:00:00", "end": "13:00:00"},
        {"start": "17:00:00", "end": "20:00:00"},
    ]


def test_unknown_clinic(anon, clinic):
    assert anon.get_json("/public/clinics/nope").status_code == 404


def test_join_and_follow_status(anon, code):
    first = join(anon, code)
    assert first.status_code == 201
    assert first.data["number"] == 1
    assert first.data["already_joined"] is False

    second = join(anon, code, device_key="device-2", name="Mohan Lal", gender="male")
    assert second.data["number"] == 2

    status = anon.get_json(f"/public/tokens/{second.data['status_key']}")
    assert status.status_code == 200
    assert status.data["status"] == "waiting"
    assert status.data["ahead"] == 1
    assert status.data["clinic_name"] == "Test Clinic"
    # The status page shows no personal details.
    assert "name" not in status.data


def test_wrong_code(anon, code):
    wrong = "0000" if code != "0000" else "1111"
    response = join(anon, wrong)
    assert response.status_code == 400
    assert "code" in response.data["detail"]


def test_closed_outside_opd_hours(anon, code, travel):
    travel(datetime(2026, 10, 26, 14, 30, tzinfo=IST))
    assert anon.get_json("/public/clinics/test").data["is_open"] is False
    assert join(anon, code).status_code == 403


def test_closed_on_sunday(anon, clinic, travel):
    travel(datetime(2026, 10, 25, 10, 0, tzinfo=IST))
    response = anon.get_json("/public/clinics/test")
    assert response.data["is_open"] is False
    assert response.data["hours_today"] == []


def test_phone_can_be_required(anon, clinic, code):
    clinic.settings = {"patient_form": {"phone_required": True}}
    clinic.save()
    assert join(anon, code, phone="").status_code == 400
    assert join(anon, code, phone="9876543210").status_code == 201


def test_same_person_same_phone_gets_the_same_token(anon, code):
    first = join(anon, code)
    again = join(anon, code, name="  asha   verma ")
    assert again.status_code == 200
    assert again.data["already_joined"] is True
    assert again.data["status_key"] == first.data["status_key"]


def test_family_members_can_join_from_one_phone(anon, code):
    join(anon, code)
    child = join(anon, code, name="Rohan Verma", date_of_birth="2015-03-02", gender="male")
    assert child.status_code == 201
    assert child.data["number"] == 2


@pytest.mark.parametrize(
    "fields",
    [
        {"phone": "12345"},
        {"date_of_birth": "2030-01-01"},
        {"date_of_birth": "1850-01-01"},
        {"name": "   "},
        {"gender": "unknown"},
    ],
)
def test_invalid_details_are_rejected(anon, code, fields):
    assert join(anon, code, **fields).status_code == 422


def test_rate_limited_per_client(anon, code):
    statuses = [
        join(anon, code, device_key=f"d{i}", name=f"Person {i}").status_code for i in range(31)
    ]
    assert statuses[:30] == [201] * 30
    assert statuses[30] == 429


def test_numbers_restart_at_reset_time_and_old_tokens_expire(anon, clinic, queue, travel):
    clinic.settings = {
        "queue": {
            "reset_times": ["14:00"],
            "opd_hours": {"mon": [{"start": "09:00", "end": "20:00"}]},
        }
    }
    clinic.save()
    morning = join(anon, code_for_today(queue))
    assert morning.data["number"] == 1

    travel(datetime(2026, 10, 26, 15, 0, tzinfo=IST))
    evening = join(anon, code_for_today(queue), device_key="device-2", name="Mohan Lal")
    assert evening.data["number"] == 1
    old = anon.get_json(f"/public/tokens/{morning.data['status_key']}")
    assert old.data["status"] == "expired"


def test_new_day_new_code(anon, queue, code, travel):
    token = join(anon, code)
    travel(datetime(2026, 10, 27, 10, 0, tzinfo=IST))
    new_code = code_for_today(queue)
    assert QueueDay.objects.filter(queue=queue).count() == 2
    if new_code != code:
        assert join(anon, code, device_key="x", name="Late Comer").status_code == 400
    assert join(anon, new_code, device_key="y", name="Early Bird").data["number"] == 1
    status = anon.get_json(f"/public/tokens/{token.data['status_key']}")
    assert status.data["status"] == "expired"


def test_unknown_status_key(anon, clinic):
    assert anon.get_json("/public/tokens/not-a-real-key").status_code == 404
