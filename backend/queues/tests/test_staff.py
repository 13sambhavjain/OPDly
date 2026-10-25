"""The queue as staff see it: walk-ins, matching and status changes."""

import pytest

from accounts.models import Role
from conftest import ApiClient, intake, make_clinic, make_patient, make_user
from patients.models import Patient
from queues.services import current_state

pytestmark = pytest.mark.usefixtures("opd_time")


def join(client, queue, **fields):
    body = {**intake(**fields), "code": current_state(queue).day.join_code, "device_key": "d1"}
    response = client.post_json("/public/clinics/test/join", body)
    assert response.status_code == 201, response.data
    return response.data


def token_id(staff_client, number: int) -> int:
    tokens = staff_client.get_json("/queue/today").data["tokens"]
    return next(t["id"] for t in tokens if t["number"] == number)


def test_today_shows_joined_patients_and_the_code(nurse_client, anon, queue):
    join(anon, queue)
    response = nurse_client.get_json("/queue/today")
    assert response.status_code == 200
    assert response.data["join_code"] == current_state(queue).day.join_code
    [token] = response.data["tokens"]
    assert token["number"] == 1
    assert token["name"] == "Asha Verma"
    assert token["age"] == "36 y"
    assert token["match"] == "pending"
    assert token["source"] == "qr"
    assert token["patient"] is None


def test_walk_in_for_existing_patient(nurse_client, clinic):
    patient = make_patient(clinic, 1)
    response = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk})
    assert response.status_code == 201
    assert response.data["match"] == "linked"
    assert response.data["source"] == "staff"
    assert response.data["patient"]["clinic_patient_id"] == "P-00001"

    again = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk})
    assert again.status_code == 409


def test_walk_in_with_new_details_is_checked_for_matches(nurse_client, clinic):
    existing = make_patient(clinic, 1)
    response = nurse_client.post_json("/queue/tokens", {"intake": intake(name="Asha Varma")})
    assert response.status_code == 201
    assert response.data["match"] == "pending"

    detail = nurse_client.get_json(f"/queue/tokens/{response.data['id']}").data
    assert detail["intake"]["name"] == "Asha Varma"
    assert detail["candidates"][0]["patient"]["id"] == existing.pk


def test_walk_in_needs_patient_or_details(nurse_client, clinic):
    assert nurse_client.post_json("/queue/tokens", {}).status_code == 422


def test_walk_ins_can_be_limited_to_opd_hours(nurse_client, clinic, travel):
    from datetime import datetime

    from conftest import IST

    clinic.settings = {"queue": {"walk_ins_only_in_opd_hours": True}}
    clinic.save()
    travel(datetime(2026, 10, 26, 22, 0, tzinfo=IST))
    assert nurse_client.post_json("/queue/tokens", {"intake": intake()}).status_code == 403


def test_link_to_existing_patient(nurse_client, anon, clinic, queue):
    existing = make_patient(clinic, 1)
    join(anon, queue)
    tid = token_id(nurse_client, 1)

    candidates = nurse_client.get_json(f"/queue/tokens/{tid}").data["candidates"]
    assert candidates[0]["patient"]["id"] == existing.pk
    assert "Same phone" in candidates[0]["reasons"]

    response = nurse_client.post_json(f"/queue/tokens/{tid}/link", {"patient_id": existing.pk})
    assert response.status_code == 200
    assert response.data["match"] == "linked"
    assert response.data["patient"]["id"] == existing.pk
    assert nurse_client.get_json(f"/queue/tokens/{tid}").data["candidates"] == []


def test_mark_as_new_patient(nurse_client, anon, clinic, queue):
    join(anon, queue, name="Mohan Lal", gender="male", phone="9123456780")
    tid = token_id(nurse_client, 1)
    response = nurse_client.post_json(f"/queue/tokens/{tid}/new-patient")
    assert response.status_code == 200
    assert response.data["match"] == "new"
    assert response.data["patient"]["clinic_patient_id"] == "P-00001"
    patient = Patient.objects.get(pk=response.data["patient"]["id"])
    assert (patient.name, patient.phone, patient.place) == ("Mohan Lal", "9123456780", "Rampur")

    assert nurse_client.post_json(f"/queue/tokens/{tid}/new-patient").status_code == 409


def test_cannot_link_another_clinics_patient(nurse_client, anon, queue):
    other = make_patient(make_clinic("other"), 1)
    join(anon, queue)
    tid = token_id(nurse_client, 1)
    response = nurse_client.post_json(f"/queue/tokens/{tid}/link", {"patient_id": other.pk})
    assert response.status_code == 404


def test_only_the_doctor_calls_the_next_patient(nurse_client, doctor_client, anon, queue):
    join(anon, queue)
    tid = token_id(nurse_client, 1)
    assert nurse_client.post_json(f"/queue/tokens/{tid}/call").status_code == 403

    response = doctor_client.post_json(f"/queue/tokens/{tid}/call")
    assert response.status_code == 200
    assert response.data["status"] == "called"
    assert response.data["called_at"] is not None


def test_missed_and_skipped_tokens_go_back_to_the_queue(nurse_client, doctor_client, anon, queue):
    join(anon, queue)
    tid = token_id(nurse_client, 1)

    assert nurse_client.post_json(f"/queue/tokens/{tid}/miss").status_code == 409
    doctor_client.post_json(f"/queue/tokens/{tid}/call")
    assert nurse_client.post_json(f"/queue/tokens/{tid}/miss").data["status"] == "missed"
    assert nurse_client.post_json(f"/queue/tokens/{tid}/requeue").data["status"] == "waiting"
    assert nurse_client.post_json(f"/queue/tokens/{tid}/skip").data["status"] == "skipped"
    assert nurse_client.post_json(f"/queue/tokens/{tid}/requeue").data["status"] == "waiting"
    assert nurse_client.post_json(f"/queue/tokens/{tid}/cancel").data["status"] == "cancelled"
    assert nurse_client.post_json(f"/queue/tokens/{tid}/requeue").status_code == 409


def test_unknown_action(nurse_client, anon, queue):
    join(anon, queue)
    tid = token_id(nurse_client, 1)
    assert nurse_client.post_json(f"/queue/tokens/{tid}/delete").status_code == 422


def test_status_page_follows_the_doctor(doctor_client, anon, queue):
    status_key = join(anon, queue)["status_key"]
    tid = token_id(doctor_client, 1)
    doctor_client.post_json(f"/queue/tokens/{tid}/call")
    status = anon.get_json(f"/public/tokens/{status_key}").data
    assert status["status"] == "called"
    assert status["now_serving"] == [1]


def test_display_screen(nurse_client, doctor_client, anon, queue):
    join(anon, queue)
    join(anon, queue, name="Mohan Lal", gender="male")
    doctor_client.post_json(f"/queue/tokens/{token_id(doctor_client, 2)}/call")
    response = nurse_client.get_json("/queue/display")
    assert response.data["join_code"] == current_state(queue).day.join_code
    assert response.data["clinic_slug"] == "test"
    assert response.data["now_calling"] == [2]
    assert response.data["waiting"] == 1


def test_clinics_cannot_see_each_others_queues(anon, queue):
    join(anon, queue)
    other = make_clinic("other", "Other Clinic")
    outsider = ApiClient()
    outsider.force_login(make_user(other, "outsider", Role.DOCTOR))

    assert outsider.get_json("/queue/today").data["tokens"] == []
    from queues.models import Token

    tid = Token.objects.get(queue=queue).pk
    assert outsider.get_json(f"/queue/tokens/{tid}").status_code == 404
    assert outsider.post_json(f"/queue/tokens/{tid}/call").status_code == 404


def allow_nurses(clinic, *actions):
    clinic.settings = {"permissions": {action: "nurse" for action in actions}}
    clinic.save()


def test_clinic_can_let_nurses_call(nurse_client, anon, clinic, queue):
    join(anon, queue)
    tid = token_id(nurse_client, 1)
    assert nurse_client.get_json("/queue/today").data["allowed"]["call_patient"] is False

    allow_nurses(clinic, "call_patient")
    assert nurse_client.get_json("/queue/today").data["allowed"]["call_patient"] is True
    assert nurse_client.post_json(f"/queue/tokens/{tid}/call").data["status"] == "called"


class TestJoiningOverride:
    def test_staff_close_joining_during_hours(self, nurse_client, anon, queue):
        response = nurse_client.put_json("/queue/joining", {"mode": "closed"})
        assert response.status_code == 200
        assert response.data["joining"] == "closed"
        assert response.data["is_open"] is False
        assert response.data["within_hours"] is True
        assert anon.get_json("/public/clinics/test").data["is_open"] is False
        body = {**intake(), "code": current_state(queue).day.join_code}
        assert anon.post_json("/public/clinics/test/join", body).status_code == 403

    def test_staff_open_joining_outside_hours(self, nurse_client, anon, queue, travel):
        from datetime import datetime

        from conftest import IST

        travel(datetime(2026, 10, 26, 14, 30, tzinfo=IST))
        assert nurse_client.get_json("/queue/today").data["is_open"] is False
        nurse_client.put_json("/queue/joining", {"mode": "open"})
        assert nurse_client.get_json("/queue/display").data["is_open"] is True
        assert join(anon, queue)["number"] == 1

    def test_back_to_auto_and_resets_next_day(self, nurse_client, travel):
        from datetime import datetime

        from conftest import IST

        nurse_client.put_json("/queue/joining", {"mode": "closed"})
        auto = nurse_client.put_json("/queue/joining", {"mode": "auto"}).data
        assert (auto["joining"], auto["is_open"]) == ("auto", True)

        nurse_client.put_json("/queue/joining", {"mode": "closed"})
        travel(datetime(2026, 10, 27, 10, 0, tzinfo=IST))
        next_day = nurse_client.get_json("/queue/today").data
        assert (next_day["joining"], next_day["is_open"]) == ("auto", True)

    def test_clinic_can_limit_it_to_the_doctor(self, nurse_client, doctor_client, clinic):
        clinic.settings = {"permissions": {"open_close_joining": "doctor"}}
        clinic.save()
        assert nurse_client.get_json("/queue/today").data["allowed"]["open_close_joining"] is False
        assert nurse_client.put_json("/queue/joining", {"mode": "closed"}).status_code == 403
        assert doctor_client.put_json("/queue/joining", {"mode": "closed"}).status_code == 200

    def test_unknown_mode(self, nurse_client, clinic):
        assert nurse_client.put_json("/queue/joining", {"mode": "maybe"}).status_code == 422
