"""Tests from the clinic's list in a visit, and their typed results (requirements §5, D-0013)."""

import uuid

import pytest

from accounts.models import Role
from catalogue.models import LabTest
from conftest import ApiClient, make_clinic, make_patient, make_user

pytestmark = pytest.mark.usefixtures("opd_time")


@pytest.fixture
def visit(doctor_client, nurse_client, clinic) -> dict:
    patient = make_patient(clinic, 1)
    token_id = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data["id"]
    return doctor_client.post_json("/visits", {"token_id": token_id}).data


@pytest.fixture
def cbc(clinic) -> LabTest:
    return LabTest.objects.create(clinic=clinic, name="CBC", instructions="", price=250)


def with_test(client, visit, test: LabTest | None = None, name="CBC") -> tuple[dict, str]:
    """The visit saved with one test, and that test's row ID."""
    uid = str(uuid.uuid4())
    row = {"uid": uid, "name": name, "lab_test_id": test.pk if test else None}
    saved = client.put_json(f"/visits/{visit['id']}", {"version": visit["version"], "tests": [row]})
    assert saved.status_code == 200, saved.data
    return saved.data, uid


def result(client, visit, uid, text):
    return client.put_json(f"/visits/{visit['id']}/tests/{uid}/result", {"text": text})


def test_the_list_offers_active_tests(nurse_client, clinic, cbc):
    LabTest.objects.create(clinic=clinic, name="Widal", is_active=False)
    tests = nurse_client.get_json("/catalogue/tests").data
    assert [(t["name"], t["price"]) for t in tests] == [("CBC", "250.00")]
    every = nurse_client.get_json("/catalogue/tests?include_inactive=true").data
    assert [t["name"] for t in every] == ["CBC", "Widal"]


def test_a_test_remembers_the_test_on_the_list(doctor_client, visit, cbc, clinic):
    saved, _ = with_test(doctor_client, visit, cbc)
    assert saved["content"]["tests"][0]["lab_test_id"] == cbc.pk

    theirs = LabTest.objects.create(clinic=make_clinic("other", "Other Clinic"), name="CBC")
    row = {"uid": str(uuid.uuid4()), "name": "CBC", "lab_test_id": theirs.pk}
    response = doctor_client.put_json(
        f"/visits/{visit['id']}", {"version": saved["version"], "tests": [row]}
    )
    assert response.status_code == 422
    assert response.data["detail"] == "A test isn't on the clinic's list. Reload the page."


def test_type_change_and_clear_a_result(doctor_client, visit, cbc):
    saved, uid = with_test(doctor_client, visit, cbc)
    response = result(doctor_client, saved, uid, "  Hb 11.2 g/dL ")
    assert response.status_code == 200
    [found] = response.data["test_results"]
    assert (found["uid"], found["text"], found["recorded_by"]) == (uid, "Hb 11.2 g/dL", "doctor")
    # A result doesn't change the visit's content or its version.
    assert response.data["version"] == saved["version"]

    changed = result(doctor_client, saved, uid, "Hb 12.0 g/dL").data["test_results"]
    assert changed[0]["text"] == "Hb 12.0 g/dL"
    assert result(doctor_client, saved, uid, "").data["test_results"] == []


def test_a_result_can_come_after_the_visit_is_finished(
    doctor_client, nurse_client, visit, cbc, clinic
):
    saved, uid = with_test(doctor_client, visit, cbc)
    doctor_client.post_json(f"/visits/{visit['id']}/finish")
    assert result(doctor_client, saved, uid, "Normal").status_code == 200

    token_id = nurse_client.post_json("/queue/tokens", {"patient_id": visit["patient"]["id"]}).data[
        "id"
    ]
    later = doctor_client.post_json("/visits", {"token_id": token_id}).data
    [past] = later["past_visits"]
    assert past["test_results"][0]["text"] == "Normal"


def test_only_a_saved_test_takes_a_result(doctor_client, visit):
    saved, _ = with_test(doctor_client, visit)
    assert result(doctor_client, saved, str(uuid.uuid4()), "Normal").status_code == 404
    precaution = {"uid": str(uuid.uuid4()), "name": "Rest"}
    body = {"version": saved["version"], "precautions": [precaution]}
    saved = doctor_client.put_json(f"/visits/{visit['id']}", body).data
    assert result(doctor_client, saved, precaution["uid"], "Normal").status_code == 404


def test_removing_the_test_removes_its_result(doctor_client, visit):
    saved, uid = with_test(doctor_client, visit)
    result(doctor_client, saved, uid, "Normal")
    emptied = doctor_client.put_json(
        f"/visits/{visit['id']}", {"version": saved["version"], "tests": []}
    ).data
    assert emptied["test_results"] == []


def test_results_follow_the_write_visit_permission(doctor_client, nurse_client, visit, clinic):
    saved, uid = with_test(doctor_client, visit)
    assert result(nurse_client, saved, uid, "Normal").status_code == 403
    clinic.settings = {"permissions": {"write_visit": "nurse"}}
    clinic.save()
    response = result(nurse_client, saved, uid, "Normal")
    assert response.data["test_results"][0]["recorded_by"] == "nurse"


def test_another_clinics_visit_takes_no_result(doctor_client, visit):
    saved, uid = with_test(doctor_client, visit)
    other_clinic = make_clinic("other", "Other Clinic")
    other = ApiClient()
    other.force_login(make_user(other_clinic, "other-doctor", Role.DOCTOR))
    assert result(other, saved, uid, "Normal").status_code == 404
