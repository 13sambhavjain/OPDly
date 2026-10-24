import pytest

from accounts.models import Role
from conftest import ApiClient, make_user

PASSWORD = "test-password-123"


def login(client: ApiClient, username: str, password: str = PASSWORD):
    return client.post_json("/auth/login", {"username": username, "password": password})


def test_me_is_null_when_logged_out_and_sets_csrf_cookie(anon):
    response = anon.get_json("/auth/me")
    assert response.status_code == 200
    assert response.data is None
    assert "csrftoken" in response.cookies


def test_login_then_me(anon, doctor):
    response = login(anon, "doctor")
    assert response.status_code == 200
    assert response.data["role"] == "doctor"
    assert response.data["clinic"] == {"name": "Test Clinic", "slug": "test"}
    assert anon.get_json("/auth/me").data["username"] == "doctor"


def test_wrong_password(anon, doctor):
    response = login(anon, "doctor", "not-the-password")
    assert response.status_code == 401
    assert anon.get_json("/auth/me").data is None


def test_login_needs_csrf_token(db, doctor):
    client = ApiClient(enforce_csrf_checks=True)
    assert login(client, "doctor").status_code == 403

    client.get_json("/auth/me")
    token = client.cookies["csrftoken"].value
    response = client.post_json(
        "/auth/login", {"username": "doctor", "password": PASSWORD}, HTTP_X_CSRFTOKEN=token
    )
    assert response.status_code == 200


def test_account_without_clinic_cannot_log_in(anon):
    make_user(None, "sysadmin", Role.DOCTOR)
    assert login(anon, "sysadmin").status_code == 403


def test_patient_role_cannot_log_in(anon, clinic):
    make_user(clinic, "someone", Role.PATIENT)
    assert login(anon, "someone").status_code == 403


def test_logout(nurse_client):
    assert nurse_client.post_json("/auth/logout").status_code == 204
    assert nurse_client.get_json("/auth/me").data is None


def test_logout_other_devices_keeps_this_one(db, nurse):
    phone, laptop = ApiClient(), ApiClient()
    login(phone, "nurse")
    login(laptop, "nurse")

    assert laptop.post_json("/auth/logout-other-devices").status_code == 204

    assert laptop.get_json("/auth/me").data["username"] == "nurse"
    assert phone.get_json("/auth/me").data is None
    assert phone.get_json("/queue/today").status_code == 401


def test_deactivated_user_is_logged_out(nurse_client, nurse):
    nurse.is_active = False
    nurse.save()
    assert nurse_client.get_json("/auth/me").data is None


def test_staff_endpoints_need_login(anon, clinic):
    assert anon.get_json("/queue/today").status_code == 401
    assert anon.get_json("/patients?q=asha").status_code == 401


@pytest.mark.usefixtures("opd_time")
def test_staff_writes_need_csrf_token(db, nurse):
    client = ApiClient(enforce_csrf_checks=True)
    client.force_login(nurse)
    response = client.post_json("/queue/tokens", {"intake": None, "patient_id": 1})
    assert response.status_code == 403
