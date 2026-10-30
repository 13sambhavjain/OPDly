"""Correcting a patient's own details, and the patient fields (D-0010)."""

import pytest

from accounts.models import Role
from conftest import ApiClient, intake, make_clinic, make_patient, make_user

pytestmark = pytest.mark.usefixtures("opd_time")


@pytest.fixture
def patient(clinic):
    return make_patient(clinic, 1)


def details(**overrides) -> dict:
    data = intake(name="Asha Varma", phone="+91 98765 00000", place=" Sitapur ")
    for key in ("visited_before", "patient_id"):
        data.pop(key)
    data.update(overrides)
    return data


def test_nurse_corrects_a_patients_details(nurse_client, patient):
    response = nurse_client.put_json(f"/patients/{patient.pk}", details())
    assert response.status_code == 200
    assert response.data["name"] == "Asha Varma"
    assert response.data["phone"] == "9876500000"
    assert response.data["place"] == "Sitapur"
    # The patient ID never changes.
    assert response.data["clinic_patient_id"] == "P-00001"
    assert nurse_client.get_json(f"/patients/{patient.pk}").data["name"] == "Asha Varma"


def test_doctor_corrects_details_too(doctor_client, patient):
    body = details(date_of_birth="1985-01-01", dob_approximate=True, gender="other")
    response = doctor_client.put_json(f"/patients/{patient.pk}", body)
    assert response.data["date_of_birth"] == "1985-01-01"
    assert response.data["dob_approximate"] is True
    assert response.data["age"].startswith("~")


@pytest.mark.parametrize(
    "overrides",
    [
        {"name": "  "},
        {"phone": "12345"},
        {"date_of_birth": "2030-01-01"},
        {"gender": "unknown"},
    ],
)
def test_details_are_checked_like_the_join_form(nurse_client, patient, overrides):
    assert nurse_client.put_json(f"/patients/{patient.pk}", details(**overrides)).status_code == 422


def test_clinic_can_keep_corrections_to_the_doctor(nurse_client, doctor_client, patient, clinic):
    clinic.settings = {"permissions": {"edit_patient": "doctor"}}
    clinic.save()
    assert nurse_client.put_json(f"/patients/{patient.pk}", details()).status_code == 403
    extra = {"extra": {"blood_group": "A+"}}
    assert nurse_client.put_json(f"/patients/{patient.pk}/extra", extra).status_code == 403
    assert doctor_client.put_json(f"/patients/{patient.pk}", details()).status_code == 200


def test_nurse_fills_patient_fields_by_default(nurse_client, patient):
    response = nurse_client.put_json(
        f"/patients/{patient.pk}/extra", {"extra": {"blood_group": "A+"}}
    )
    assert response.status_code == 200
    assert response.data["extra"] == {"blood_group": "A+"}


def test_another_clinics_patient_is_not_found(patient):
    other = make_user(make_clinic("other", "Other Clinic"), "other-nurse", Role.NURSE)
    client = ApiClient()
    client.force_login(other)
    assert client.put_json(f"/patients/{patient.pk}", details()).status_code == 404
