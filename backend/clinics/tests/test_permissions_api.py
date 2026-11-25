"""The doctor changes who may do what (D-0008, D-0010)."""

from conftest import make_patient


def test_everyone_sees_the_permissions_with_labels(nurse_client):
    rows = {row["action"]: row for row in nurse_client.get_json("/clinic/permissions").data}
    assert rows["write_visit"] == {
        "action": "write_visit",
        "label": "Write in a visit: its sections and visit fields",
        "lowest_role": "doctor",
        "default": "doctor",
    }
    assert rows["edit_patient"]["lowest_role"] == "nurse"
    assert set(rows) == {
        "call_patient",
        "start_visit",
        "open_close_joining",
        "write_visit",
        "write_history",
        "edit_patient",
        "add_scans",
    }


def test_doctor_changes_a_permission(doctor_client, nurse_client, clinic):
    clinic.settings = {"permissions": {"call_patient": "nurse"}}
    clinic.save()
    response = doctor_client.put_json(
        "/clinic/permissions", {"permissions": {"write_visit": "nurse"}}
    )
    assert response.status_code == 200
    rows = {row["action"]: row["lowest_role"] for row in response.data}
    assert rows["write_visit"] == "nurse"
    # Other settings are kept.
    assert rows["call_patient"] == "nurse"
    clinic.refresh_from_db()
    assert clinic.get_settings().permissions.write_visit == "nurse"


def test_only_a_doctor_changes_permissions(nurse_client):
    body = {"permissions": {"write_visit": "nurse"}}
    assert nurse_client.put_json("/clinic/permissions", body).status_code == 403


def test_unknown_actions_and_roles_are_refused(doctor_client):
    put = lambda body: doctor_client.put_json("/clinic/permissions", {"permissions": body})  # noqa: E731
    assert put({"delete_everything": "nurse"}).status_code == 422
    assert put({"write_visit": "patient"}).status_code == 422


def test_the_visit_says_what_the_user_may_do(doctor_client, nurse_client, clinic):
    patient = make_patient(clinic, 1)
    token_id = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data["id"]
    visit_id = doctor_client.post_json("/visits", {"token_id": token_id}).data["id"]
    allowed = nurse_client.get_json(f"/visits/{visit_id}").data["allowed"]
    assert allowed["write_visit"] is False
    assert allowed["edit_patient"] is True
    assert doctor_client.get_json(f"/visits/{visit_id}").data["allowed"]["write_visit"] is True
