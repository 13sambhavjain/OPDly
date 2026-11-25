"""A visit's history: who did what at meaningful points, not at every save (D-0018)."""

import uuid

import pytest

from activity.models import OutboxEntry
from conftest import make_patient

pytestmark = pytest.mark.usefixtures("opd_time")


@pytest.fixture
def patient(clinic):
    return make_patient(clinic, 1)


@pytest.fixture
def visit(doctor_client, nurse_client, patient) -> dict:
    token_id = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data["id"]
    return doctor_client.post_json("/visits", {"token_id": token_id}).data


def row(name: str, **more) -> dict:
    return {"uid": str(uuid.uuid4()), "name": name, **more}


def save(client, visit: dict, **changes) -> dict:
    """Save the visit as it is, with these sections changed."""
    body = {**visit["content"], **changes, "version": visit["version"]}
    response = client.put_json(f"/visits/{visit['id']}", body)
    assert response.status_code == 200, response.data
    return response.data


def history(client, visit: dict) -> list[dict]:
    response = client.get_json(f"/activity/visits/{visit['id']}")
    assert response.status_code == 200, response.data
    assert response.data["complete"]
    return response.data["entries"]


def texts(entries: list[dict]) -> list[str]:
    return [e["text"] for e in entries]


def test_saves_are_gathered_into_the_finish(doctor_client, nurse_client, doctor, visit):
    doctor_client.put_json("/clinic/permissions", {"permissions": {"write_visit": "nurse"}})
    symptom = {"uid": str(uuid.uuid4()), "name": "Fever", "duration": "2 days"}
    visit = save(doctor_client, visit, symptoms=[symptom])
    visit = save(doctor_client, visit, symptoms=[{**symptom, "duration": "3 days"}])
    visit = save(doctor_client, visit, symptoms=[symptom], notes="Viral, likely")
    visit = save(nurse_client, visit, precautions=[row("Rest")])
    # Saved four times, and nothing in the history until it is finished.
    assert texts(history(doctor_client, visit)) == ["Started the visit (token 1)"]

    doctor_client.post_json(f"/visits/{visit['id']}/finish", {"handoff": "patient"})
    finished, started = history(nurse_client, visit)
    assert finished["text"] == "Finished the visit and sent the patient home"
    assert finished["lines"] == [
        "Written in:",
        "Symptoms: doctor",
        "Analysis and notes: doctor",
        "Precautions: nurse",
    ]
    assert finished["by_name"] == "doctor" and finished["by_role"] == "doctor"
    assert finished["visit_id"] == visit["id"]
    assert finished["patient"]["clinic_patient_id"] == "P-00001"
    assert started["by_name"] == "doctor"


def test_a_reopened_visit_shows_what_was_amended(doctor_client, visit):
    visit = save(doctor_client, visit, medicines=[row("Paracetamol 500 mg")])
    doctor_client.post_json(f"/visits/{visit['id']}/finish", {"handoff": "patient"})
    visit = doctor_client.post_json(f"/visits/{visit['id']}/reopen").data
    save(doctor_client, visit, tests=[row("CBC")])
    doctor_client.post_json(
        f"/visits/{visit['id']}/finish", {"handoff": "patient", "patient_copy": "this"}
    )

    entries = history(doctor_client, visit)
    assert texts(entries) == [
        "Finished the visit again and sent the patient home",
        "Reopened the visit",
        "Finished the visit and sent the patient home",
        "Started the visit (token 1)",
    ]
    # Only what changed after reopening, and the copy the doctor chose.
    assert entries[0]["lines"] == [
        "Patient's copy: this visit",
        "Written in since it was reopened:",
        "Tests: doctor",
    ]
    assert entries[2]["lines"] == ["Written in:", "Medicines: doctor"]


def test_a_save_that_changes_nothing_isnt_counted(doctor_client, visit):
    visit = save(doctor_client, visit, notes="Seen")
    visit = save(doctor_client, visit)
    doctor_client.post_json(f"/visits/{visit['id']}/finish", {"handoff": "patient"})
    lines = history(doctor_client, visit)[0]["lines"]
    assert lines == ["Written in:", "Analysis and notes: doctor"]


def test_tasks_results_and_the_bill_are_logged(doctor_client, nurse_client, nurse, visit):
    medicine, test = row("Paracetamol syrup"), row("CBC")
    visit = save(doctor_client, visit, medicines=[medicine], tests=[test])
    finish = {"handoff": "nurses", "to_user_id": nurse.pk}
    doctor_client.post_json(f"/visits/{visit['id']}/finish", finish)
    tasks = f"/visits/{visit['id']}/tasks/{medicine['uid']}"
    nurse_client.put_json(tasks, {"done": True})
    nurse_client.put_json(tasks, {"done": True})  # already done: nothing new
    nurse_client.put_json(tasks, {"done": False})
    result = f"/visits/{visit['id']}/tests/{test['uid']}/result"
    doctor_client.put_json(result, {"text": "Hb 12.1"})
    doctor_client.put_json(result, {"text": "Hb 12.1"})  # the same: nothing new
    doctor_client.put_json(result, {"text": "Hb 12.4"})
    doctor_client.put_json(result, {"text": ""})
    bill = f"/billing/visits/{visit['id']}"
    doctor_client.put_json(f"{bill}/total", {"amount": "300"})
    doctor_client.put_json(f"{bill}/lock", {"locked": True})
    doctor_client.put_json(f"{bill}/collected", {"collected": True})

    assert texts(history(nurse_client, visit)) == [
        "Marked ₹300 collected",
        "Locked the total at ₹300",
        "Changed the total to ₹300",
        "Cleared the result of CBC",
        "Changed the result of CBC",
        "Typed the result of CBC",
        "Took the done mark off Paracetamol syrup",
        "Marked Paracetamol syrup given",
        "Finished the visit and sent the patient to nurse",
        "Started the visit (token 1)",
    ]
    # What the result said is on the visit, not in the log.
    assert "12.1" not in str(list(OutboxEntry.objects.values_list("data", flat=True)))


def test_a_row_taken_out_of_the_visit_is_named_as_such(doctor_client, nurse_client, visit):
    medicine = row("Ibuprofen")
    visit = save(doctor_client, visit, medicines=[medicine])
    nurse_client.put_json(f"/visits/{visit['id']}/tasks/{medicine['uid']}", {"done": True})
    save(doctor_client, visit, medicines=[])
    assert history(doctor_client, visit)[0]["text"] == (
        "Marked a row since removed from the visit done"
    )


def test_passing_on_and_printing_are_logged(doctor_client, nurse_client, nurse, visit):
    body = {"visit_id": visit["id"], "section": "medicines", "to_user_id": nurse.pk}
    handoff = doctor_client.post_json("/handoffs", {**body, "message": "BP 150/90, recheck"})
    nurse_client.put_json(f"/handoffs/{handoff.data['id']}/done", {"done": True})
    printed = nurse_client.get(f"/api/printing/visits/{visit['id']}?download=true")
    assert printed.status_code == 200
    # Reading a print as HTML, as the tests do, isn't a print.
    nurse_client.get(f"/api/printing/visits/{visit['id']}?output=html")

    entries = history(doctor_client, visit)
    assert texts(entries)[:3] == [
        "Downloaded the patient's copy",
        "Marked Medicines done, passed to nurse",
        "Passed Medicines to nurse",
    ]
    # The message stays on the hand-off.
    assert "150/90" not in str(entries)


def test_a_discarded_visit_is_logged_without_what_was_written(doctor_client, patient, visit):
    visit = save(doctor_client, visit, notes="Something private")
    assert doctor_client.delete_json(f"/visits/{visit['id']}").status_code == 204

    entries = doctor_client.get_json(f"/activity/patients/{patient.pk}").data["entries"]
    discarded = entries[0]
    assert discarded["text"] == (
        "Discarded the visit, before the checkup; the token went back to missed"
    )
    assert discarded["lines"] == ["Written in:", "Analysis and notes: doctor"]
    # The visit is gone, so the entries no longer point at it.
    assert {e["visit_id"] for e in entries} == {None}
    assert "private" not in str(list(OutboxEntry.objects.values_list("data", flat=True)))
    assert doctor_client.get_json(f"/activity/visits/{visit['id']}").status_code == 404


def test_another_clinics_visit_history_isnt_found(visit, other_doctor_client):
    assert other_doctor_client.get_json(f"/activity/visits/{visit['id']}").status_code == 404


@pytest.fixture
def other_doctor_client():
    from accounts.models import Role
    from conftest import ApiClient, make_clinic, make_user

    client = ApiClient()
    client.force_login(make_user(make_clinic("other", "Other Clinic"), "other-doc", Role.DOCTOR))
    return client
