"""One visit covers the patient's stay that day: a doctor reopens it the same day (D-0014)."""

import uuid
from datetime import timedelta

import pytest

from conftest import OPD_MORNING, make_patient

pytestmark = pytest.mark.usefixtures("opd_time")


@pytest.fixture
def visit(doctor_client, nurse_client, clinic) -> dict:
    patient = make_patient(clinic, 1)
    token_id = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data["id"]
    started = doctor_client.post_json("/visits", {"token_id": token_id}).data
    row = {"uid": str(uuid.uuid4()), "name": "Plenty of fluids"}
    body = {"version": started["version"], "precautions": [row]}
    return doctor_client.put_json(f"/visits/{started['id']}", body).data


def reopen(client, visit):
    return client.post_json(f"/visits/{visit['id']}/reopen")


def test_a_visit_finished_today_reopens_and_its_token_goes_back_to_the_doctor(
    doctor_client, nurse_client, visit
):
    finished = doctor_client.post_json(f"/visits/{visit['id']}/finish", {"handoff": "nurses"}).data
    assert finished["can_reopen"] is True
    assert nurse_client.get_json(f"/visits/{visit['id']}").data["can_reopen"] is False
    assert reopen(nurse_client, visit).status_code == 403

    reopened = reopen(doctor_client, visit).data
    assert (reopened["status"], reopened["handoff"]) == ("in_progress", "")
    assert reopened["completed_at"] is not None
    [token] = nurse_client.get_json("/queue/today").data["tokens"]
    assert token["status"] == "in_visit"
    body = {**reopened["content"], "version": reopened["version"], "notes": "Report normal"}
    assert doctor_client.put_json(f"/visits/{visit['id']}", body).status_code == 200

    # It was finished once, so it isn't discarded.
    refused = doctor_client.delete_json(f"/visits/{visit['id']}")
    assert (refused.status_code, refused.data["detail"]) == (
        409,
        "A finished visit can't be discarded.",
    )

    # Finishing again updates the hand-off still open rather than making another.
    again = doctor_client.post_json(
        f"/visits/{visit['id']}/finish", {"handoff": "nurses", "message": "New report"}
    ).data
    assert [(h["at_finish"], h["message"]) for h in again["handoffs"]] == [(True, "New report")]
    assert reopen(doctor_client, again).data["status"] == "in_progress"


def test_a_visit_from_an_earlier_day_isnt_reopened(doctor_client, visit, travel):
    doctor_client.post_json(f"/visits/{visit['id']}/finish")
    travel(OPD_MORNING + timedelta(days=1))
    assert doctor_client.get_json(f"/visits/{visit['id']}").data["can_reopen"] is False
    refused = reopen(doctor_client, visit)
    assert (refused.status_code, refused.data["detail"]) == (
        409,
        "Only a visit finished today can be reopened.",
    )
    assert reopen(doctor_client, {"id": visit["id"] + 1000}).status_code == 404


def test_an_unfinished_visit_isnt_reopened(doctor_client, visit):
    refused = reopen(doctor_client, visit)
    assert (refused.status_code, refused.data["detail"]) == (409, "This visit isn't finished.")
