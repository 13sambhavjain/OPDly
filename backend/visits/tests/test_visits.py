import pytest

from conftest import make_patient
from visits.models import Visit

pytestmark = pytest.mark.usefixtures("opd_time")


@pytest.fixture
def patient(clinic):
    return make_patient(clinic, 1)


@pytest.fixture
def token_id(nurse_client, patient) -> int:
    return nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data["id"]


def start(client, token_id: int):
    return client.post_json("/visits", {"token_id": token_id})


def test_doctor_starts_a_visit_from_the_queue(doctor_client, token_id, patient):
    response = start(doctor_client, token_id)
    assert response.status_code == 201
    assert response.data["status"] == "in_progress"
    assert response.data["token_number"] == 1
    assert response.data["patient"]["clinic_patient_id"] == "P-00001"
    assert response.data["patient"]["age"] == "36 y"

    tokens = doctor_client.get_json("/queue/today").data["tokens"]
    assert tokens[0]["status"] == "in_visit"
    assert tokens[0]["visit_id"] == response.data["id"]


def test_nurse_cannot_start_a_visit(nurse_client, token_id):
    assert start(nurse_client, token_id).status_code == 403


def test_unmatched_patient_must_be_matched_first(doctor_client, nurse_client):
    from conftest import intake

    tid = nurse_client.post_json("/queue/tokens", {"intake": intake()}).data["id"]
    response = start(doctor_client, tid)
    assert response.status_code == 409
    assert "Match" in response.data["detail"]


def test_cannot_start_twice(doctor_client, token_id):
    start(doctor_client, token_id)
    assert start(doctor_client, token_id).status_code == 409


def test_finish_visit_marks_token_done(doctor_client, token_id):
    visit_id = start(doctor_client, token_id).data["id"]
    response = doctor_client.post_json(f"/visits/{visit_id}/finish")
    assert response.status_code == 200
    assert response.data["status"] == "completed"
    assert doctor_client.get_json("/queue/today").data["tokens"][0]["status"] == "done"
    assert doctor_client.post_json(f"/visits/{visit_id}/finish").status_code == 409


def test_notes_until_finished(doctor_client, nurse_client, token_id):
    visit_id = start(doctor_client, token_id).data["id"]
    body = {"version": 0, "notes": "Fever 3 days"}
    assert nurse_client.put_json(f"/visits/{visit_id}", body).status_code == 403
    response = doctor_client.put_json(f"/visits/{visit_id}", body)
    assert response.data["content"]["notes"] == "Fever 3 days"
    doctor_client.post_json(f"/visits/{visit_id}/finish")
    body["version"] = response.data["version"]
    assert doctor_client.put_json(f"/visits/{visit_id}", body).status_code == 409


def test_past_visits_load_for_returning_patients(doctor_client, clinic, patient, token_id, doctor):
    earlier = Visit.objects.create(
        clinic=clinic, patient=patient, doctor=doctor, status="completed", notes="Cough"
    )
    response = start(doctor_client, token_id)
    assert [v["id"] for v in response.data["past_visits"]] == [earlier.pk]
    assert response.data["past_visits"][0]["content"]["notes"] == "Cough"
    assert response.data["past_visits"][0]["doctor_name"] == "doctor"


def test_nurse_can_read_a_visit(doctor_client, nurse_client, token_id):
    visit_id = start(doctor_client, token_id).data["id"]
    assert nurse_client.get_json(f"/visits/{visit_id}").status_code == 200


def test_clinic_can_let_nurses_start_visits(nurse_client, doctor_client, clinic, token_id, doctor):
    clinic.settings = {"permissions": {"start_visit": "nurse"}}
    clinic.save()
    response = start(nurse_client, token_id)
    assert response.status_code == 201
    visit = Visit.objects.get(pk=response.data["id"])
    assert visit.doctor is None
    assert visit.started_by.username == "nurse"

    # The doctor who finishes it becomes the visit's doctor.
    doctor_client.post_json(f"/visits/{visit.pk}/finish")
    visit.refresh_from_db()
    assert visit.doctor == doctor


def test_discard_a_visit_the_patient_left_before(doctor_client, token_id):
    visit = start(doctor_client, token_id).data
    test = {"uid": "6f1c3a52-6f43-4a4b-9d0a-5f9b6f2e1c11", "name": "CBC"}
    doctor_client.put_json(f"/visits/{visit['id']}", {"version": 0, "tests": [test]})

    assert doctor_client.delete_json(f"/visits/{visit['id']}").status_code == 204
    assert doctor_client.get_json(f"/visits/{visit['id']}").status_code == 404
    [token] = doctor_client.get_json("/queue/today").data["tokens"]
    assert token["status"] == "missed"
    assert token["visit_id"] is None
    # If the patient comes back, a new visit can start from the same token.
    assert start(doctor_client, token_id).status_code == 201


def test_a_finished_visit_cant_be_discarded(doctor_client, token_id):
    visit_id = start(doctor_client, token_id).data["id"]
    doctor_client.post_json(f"/visits/{visit_id}/finish")
    response = doctor_client.delete_json(f"/visits/{visit_id}")
    assert response.status_code == 409
    assert doctor_client.get_json(f"/visits/{visit_id}").status_code == 200


def test_whoever_may_start_a_visit_may_discard_one(doctor_client, nurse_client, clinic, token_id):
    visit_id = start(doctor_client, token_id).data["id"]
    assert nurse_client.delete_json(f"/visits/{visit_id}").status_code == 403
    clinic.settings = {"permissions": {"start_visit": "nurse"}}
    clinic.save()
    assert nurse_client.delete_json(f"/visits/{visit_id}").status_code == 204
