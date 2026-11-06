"""The patient's history on the visit screen: special conditions, family history, fields."""

import pytest

from accounts.models import Role
from conftest import ApiClient, make_clinic, make_patient, make_user
from patients.models import PatientCondition

# OPD_MORNING in conftest is 2026-10-26.
pytestmark = pytest.mark.usefixtures("opd_time")


@pytest.fixture
def patient(clinic):
    return make_patient(clinic, 1)


@pytest.fixture
def record(doctor_client, nurse_client, patient):
    """The patient as a visit shows them, fetched fresh each call."""
    token_id = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data["id"]
    visit_id = doctor_client.post_json("/visits", {"token_id": token_id}).data["id"]
    return lambda: doctor_client.get_json(f"/visits/{visit_id}").data["patient"]


def add(client, patient, **body):
    return client.post_json(f"/patients/{patient.pk}/conditions", body)


def test_a_condition_from_the_list(doctor_client, patient, record):
    response = add(doctor_client, patient, key="diabetes", note="Since 2019")
    assert response.status_code == 201
    assert response.data["label"] == "Diabetes"
    assert response.data["recorded_by"] == "doctor"
    assert response.data["highlight"] is False

    [condition] = record()["conditions"]
    assert condition["key"] == "diabetes"
    assert condition["note"] == "Since 2019"


def test_a_condition_typed_by_hand(doctor_client, patient):
    response = add(doctor_client, patient, label="  Sickle cell   trait ")
    assert response.status_code == 201
    assert response.data["key"] == ""
    assert response.data["label"] == "Sickle cell trait"
    # The same one again, in other letters.
    assert add(doctor_client, patient, label="sickle cell trait").status_code == 409


def test_unknown_or_empty_conditions_are_refused(doctor_client, patient):
    assert add(doctor_client, patient, key="gout").status_code == 422
    assert add(doctor_client, patient).status_code == 422
    assert add(doctor_client, patient, label="Gout", values={"x": 1}).status_code == 422


def test_a_conditions_own_fields_are_checked(doctor_client, patient):
    response = add(doctor_client, patient, key="drug_allergy")
    assert response.status_code == 422
    assert response.data["detail"] == "Fill in: Allergic to."

    response = add(doctor_client, patient, key="drug_allergy", values={"allergic_to": "Penicillin"})
    assert response.status_code == 201
    assert response.data["values"] == {"allergic_to": "Penicillin"}
    assert response.data["highlight"] is True


def test_pregnancy_shows_weeks_and_due_date(doctor_client, patient):
    # 2026-10-26 is 100 days after 2026-07-18: 14 weeks 2 days.
    response = add(doctor_client, patient, key="pregnancy", values={"lmp": "2026-07-18"})
    assert response.data["pregnancy"] == {
        "lmp": "2026-07-18",
        "weeks": 14,
        "days": 2,
        "due_date": "2027-04-24",
        "warning": "",
    }


@pytest.mark.parametrize(
    "lmp, warning",
    [("2026-11-01", "The LMP date is in the future."), ("2025-12-01", "Over 42 weeks")],
)
def test_an_unlikely_lmp_gets_a_warning(doctor_client, patient, lmp, warning):
    response = add(doctor_client, patient, key="pregnancy", values={"lmp": lmp})
    assert response.status_code == 201
    assert response.data["pregnancy"]["warning"].startswith(warning)


def test_pregnancy_without_lmp_has_no_dates(doctor_client, patient):
    response = add(doctor_client, patient, key="pregnancy")
    assert response.status_code == 201
    assert response.data["pregnancy"] is None


def test_an_ongoing_condition_cant_be_added_twice(doctor_client, patient):
    first = add(doctor_client, patient, key="pregnancy", values={"lmp": "2026-07-18"}).data
    assert add(doctor_client, patient, key="pregnancy").status_code == 409

    # Once it has ended, a new one can be recorded.
    ended = doctor_client.put_json(
        f"/patients/{patient.pk}/conditions/{first['id']}",
        {"values": first["values"], "ended_on": "2026-10-20"},
    )
    assert ended.status_code == 200
    assert ended.data["pregnancy"] is None
    assert add(doctor_client, patient, key="pregnancy").status_code == 201


def test_ongoing_conditions_come_before_ended_ones(doctor_client, patient, record):
    diabetes = add(doctor_client, patient, key="diabetes").data
    add(doctor_client, patient, key="asthma")
    doctor_client.put_json(
        f"/patients/{patient.pk}/conditions/{diabetes['id']}", {"ended_on": "2026-10-01"}
    )
    assert [c["key"] for c in record()["conditions"]] == ["asthma", "diabetes"]


def test_update_a_condition(doctor_client, patient):
    entry = add(doctor_client, patient, key="pregnancy", values={"lmp": "2026-07-18"}).data
    url = f"/patients/{patient.pk}/conditions/{entry['id']}"
    response = doctor_client.put_json(url, {"values": {"lmp": "2026-07-25"}, "note": "Twins"})
    assert response.data["values"] == {"lmp": "2026-07-25"}
    assert response.data["note"] == "Twins"
    assert response.data["pregnancy"]["weeks"] == 13

    assert doctor_client.put_json(url, {"ended_on": "2026-10-27"}).status_code == 422
    assert doctor_client.put_json(url, {"values": {"lmp": "soon"}}).status_code == 422


def test_a_deleted_condition_is_gone_for_good(doctor_client, patient, record):
    entry = add(doctor_client, patient, key="asthma").data
    url = f"/patients/{patient.pk}/conditions/{entry['id']}"
    assert doctor_client.delete_json(url).status_code == 204
    assert record()["conditions"] == []
    assert doctor_client.delete_json(url).status_code == 404
    assert not PatientCondition.objects.filter(pk=entry["id"]).exists()


def test_an_ended_condition_stays_on_the_record(doctor_client, patient, record):
    entry = add(doctor_client, patient, key="asthma").data
    url = f"/patients/{patient.pk}/conditions/{entry['id']}"
    doctor_client.put_json(url, {"ended_on": "2026-10-26"})
    [condition] = record()["conditions"]
    assert condition["ended_on"] == "2026-10-26"


def test_a_condition_shows_the_lists_current_name(doctor_client, patient, clinic, record):
    entry = add(doctor_client, patient, key="thyroid").data
    assert entry["label"] == "Thyroid disorder"
    renamed = {"key": "thyroid", "label": "Hypothyroidism"}
    clinic.settings = {"lists": {"conditions": [renamed]}}
    clinic.save()
    [condition] = record()["conditions"]
    assert condition["label"] == "Hypothyroidism"

    # Saving the condition keeps its stored name in step with the list...
    url = f"/patients/{patient.pk}/conditions/{entry['id']}"
    doctor_client.put_json(url, {"note": "On thyroxine"})
    # ...which it shows once the clinic removes the item from the list.
    clinic.settings = {"lists": {"conditions": [{"key": "asthma", "label": "Asthma"}]}}
    clinic.save()
    [condition] = record()["conditions"]
    assert condition["label"] == "Hypothyroidism"
    assert condition["highlight"] is False


def test_family_history(doctor_client, patient, record):
    url = f"/patients/{patient.pk}/family-history"
    response = doctor_client.post_json(url, {"condition": "Diabetes", "relation": "father"})
    assert response.status_code == 201
    assert response.data["relation_label"] == "Father"
    doctor_client.post_json(
        url, {"condition": "Hypertension", "relation": "mother", "note": "On meds"}
    )
    assert (
        doctor_client.post_json(url, {"condition": "diabetes", "relation": "father"}).status_code
        == 409
    )
    assert (
        doctor_client.post_json(url, {"condition": "Diabetes", "relation": "uncle"}).status_code
        == 422
    )

    history = record()["family_history"]
    assert [(f["condition"], f["relation"]) for f in history] == [
        ("Diabetes", "father"),
        ("Hypertension", "mother"),
    ]
    assert doctor_client.delete_json(f"{url}/{history[0]['id']}").status_code == 204
    assert [f["condition"] for f in record()["family_history"]] == ["Hypertension"]
    # Deleted for good: the same entry can be recorded again.
    body = {"condition": "Diabetes", "relation": "father"}
    assert doctor_client.post_json(url, body).status_code == 201


def test_patient_fields(doctor_client, patient, record):
    url = f"/patients/{patient.pk}/extra"
    response = doctor_client.put_json(url, {"extra": {"blood_group": "O+"}})
    assert response.status_code == 200
    assert response.data["extra"] == {"blood_group": "O+"}
    assert record()["extra"] == {"blood_group": "O+"}
    assert doctor_client.put_json(url, {"extra": {"blood_group": "Z"}}).status_code == 422


def test_by_default_nurses_read_history_but_dont_write_it(nurse_client, patient, record):
    assert add(nurse_client, patient, key="asthma").status_code == 403
    url = f"/patients/{patient.pk}/family-history"
    body = {"condition": "Diabetes", "relation": "father"}
    assert nurse_client.post_json(url, body).status_code == 403


def test_clinic_can_let_nurses_write_history(nurse_client, patient, clinic, record):
    clinic.settings = {"permissions": {"write_history": "nurse"}}
    clinic.save()
    assert add(nurse_client, patient, key="asthma").status_code == 201
    url = f"/patients/{patient.pk}/family-history"
    body = {"condition": "Diabetes", "relation": "father"}
    assert nurse_client.post_json(url, body).status_code == 201
    assert record()["conditions"][0]["recorded_by"] == "nurse"


def test_another_clinics_patient_is_not_found(patient):
    other = make_user(make_clinic("other", "Other Clinic"), "other-doctor", Role.DOCTOR)
    client = ApiClient()
    client.force_login(other)
    assert add(client, patient, key="asthma").status_code == 404
    assert client.put_json(f"/patients/{patient.pk}/extra", {"extra": {}}).status_code == 404
