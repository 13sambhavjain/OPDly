"""The doctor edits the queue, fields, lists and medicine settings in the app (slice 10)."""

from datetime import date
from decimal import Decimal

import pytest

from conftest import make_patient
from medicines.models import DoseRule, Drug
from patients.models import PatientCondition

pytestmark = pytest.mark.usefixtures("opd_time")


def clinic_log(client) -> list[dict]:
    return client.get_json("/activity").data["entries"]


# The queue ------------------------------------------------------------------------


def test_everyone_sees_the_queue_settings_with_every_day(nurse_client):
    data = nurse_client.get_json("/clinic/queue").data
    assert list(data["opd_hours"]) == ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    assert data["opd_hours"]["mon"] == [
        {"start": "09:00:00", "end": "13:00:00"},
        {"start": "17:00:00", "end": "20:00:00"},
    ]
    assert data["opd_hours"]["sun"] == []
    assert data["phone_required"] is False


def test_doctor_changes_opd_hours_and_the_form(doctor_client, nurse_client, clinic):
    body = nurse_client.get_json("/clinic/queue").data
    body["opd_hours"]["sun"] = [{"start": "10:00", "end": "12:00"}]
    body["opd_hours"]["mon"] = [
        {"start": "17:00", "end": "20:00"},
        {"start": "08:00", "end": "12:00"},
    ]
    body["reset_times"] = ["14:00"]
    body["phone_required"] = True
    response = doctor_client.put_json("/clinic/queue", body)
    assert response.status_code == 200, response.data
    # Windows are kept in order.
    assert response.data["opd_hours"]["mon"][0]["start"] == "08:00:00"
    settings = clinic.__class__.objects.get(pk=clinic.pk).get_settings()
    assert settings.patient_form.phone_required is True
    assert [str(t) for t in settings.queue.reset_times] == ["14:00:00"]
    assert nurse_client.put_json("/clinic/queue", body).status_code == 403
    entry = clinic_log(doctor_client)[0]
    assert entry["text"] == "Changed the settings for the patient form"
    assert entry["lines"] == ["Phone number required: on"]
    queue_entry = clinic_log(doctor_client)[1]
    assert queue_entry["lines"] == [
        "OPD hours on Monday: changed",
        "OPD hours on Sunday: changed",
        "Token numbers restart: changed",
    ]


def test_overlapping_or_backwards_windows_are_refused(doctor_client):
    body = doctor_client.get_json("/clinic/queue").data
    body["opd_hours"]["mon"] = [
        {"start": "09:00", "end": "13:00"},
        {"start": "12:00", "end": "14:00"},
    ]
    response = doctor_client.put_json("/clinic/queue", body)
    assert response.status_code == 422
    assert "overlap" in response.data["detail"]
    body["opd_hours"]["mon"] = [{"start": "13:00", "end": "09:00"}]
    assert doctor_client.put_json("/clinic/queue", body).status_code == 422


# Fields ---------------------------------------------------------------------------


def test_doctor_adds_and_removes_fields(doctor_client, nurse_client):
    fields = doctor_client.get_json("/clinic/fields").data
    assert [f["key"] for f in fields["visit"]] == ["weight", "temperature", "pulse", "bp", "spo2"]
    fields["visit"] = [f for f in fields["visit"] if f["key"] != "spo2"]
    fields["visit"].append(
        {
            "key": "rbs",
            "label": "Blood sugar (random)",
            "type": "number",
            "units": [{"unit": "mg/dL"}],
        }
    )
    response = doctor_client.put_json("/clinic/fields", fields)
    assert response.status_code == 200, response.data
    form = nurse_client.get_json("/clinic/visit-form").data
    assert [f["key"] for f in form["visit_fields"]][-1] == "rbs"
    assert "spo2" not in [f["key"] for f in form["visit_fields"]]
    entry = clinic_log(doctor_client)[0]
    assert entry["text"] == "Changed the settings for fields"
    assert entry["lines"] == ["Visit fields: changed"]


def test_a_field_keeps_its_type(doctor_client):
    fields = doctor_client.get_json("/clinic/fields").data
    fields["visit"][0]["type"] = "text"
    fields["visit"][0]["units"] = [{"unit": "kg"}]
    response = doctor_client.put_json("/clinic/fields", fields)
    assert response.status_code == 422
    assert "can't change its type" in response.data["detail"]


def test_a_field_shape_error_is_readable(doctor_client):
    fields = doctor_client.get_json("/clinic/fields").data
    fields["patient"].append({"key": "job", "label": "Job", "type": "choice"})
    response = doctor_client.put_json("/clinic/fields", fields)
    assert response.status_code == 422
    # The web app shows the first message.
    assert "a choice field needs options" in response.data["detail"][0]["msg"]


def test_a_change_that_breaks_a_live_rule_is_refused(doctor_client, clinic):
    drug = Drug.objects.create(
        clinic=clinic,
        name="Paracetamol syrup",
        form=Drug.Form.SYRUP,
        ingredients=[{"name": "Paracetamol", "strength": "250 mg/5 ml"}],
        dose_unit="ml",
        mg_per_unit=Decimal(50),
    )
    rule = DoseRule.objects.create(clinic=clinic, drug=drug, position=1, mg_per_kg=15)
    DoseRule.objects.filter(pk=rule.pk).update(status=DoseRule.Status.LIVE)
    fields = doctor_client.get_json("/clinic/fields").data
    fields["visit"] = [f for f in fields["visit"] if f["key"] != "weight"]
    response = doctor_client.put_json("/clinic/fields", fields)
    assert response.status_code == 409
    assert "Paracetamol syrup, rule 1" in response.data["detail"]
    # Back in draft, the rule no longer stands in the way.
    DoseRule.objects.filter(pk=rule.pk).update(status=DoseRule.Status.DRAFT)
    assert doctor_client.put_json("/clinic/fields", fields).status_code == 200


# Lists ----------------------------------------------------------------------------


def test_doctor_changes_the_lists(doctor_client, nurse_client):
    lists = doctor_client.get_json("/clinic/lists").data
    lists["symptoms"] = ["Fever", "Cough", "Ear pain"]
    lists["conditions"].append(
        {
            "key": "g6pd",
            "label": "G6PD deficiency",
            "highlight": True,
            "fields": [],
        }
    )
    response = doctor_client.put_json("/clinic/lists", lists)
    assert response.status_code == 200, response.data
    form = nurse_client.get_json("/clinic/visit-form").data
    assert form["symptoms"] == ["Fever", "Cough", "Ear pain"]
    assert form["conditions"][-1]["label"] == "G6PD deficiency"


def test_a_condition_patients_have_stays_on_the_list(doctor_client, doctor, clinic):
    patient = make_patient(clinic, 1)
    PatientCondition.objects.create(
        clinic=clinic,
        patient=patient,
        key="asthma",
        label="Asthma",
        recorded_by=doctor,
    )
    lists = doctor_client.get_json("/clinic/lists").data
    lists["conditions"] = [c for c in lists["conditions"] if c["key"] != "asthma"]
    response = doctor_client.put_json("/clinic/lists", lists)
    assert response.status_code == 422
    assert response.data["detail"].startswith("1 patient has 'Asthma'")
    PatientCondition.objects.update(ended_on=date(2026, 10, 1))
    assert doctor_client.put_json("/clinic/lists", lists).status_code == 200


def test_a_condition_a_sample_patient_has_stays_on_the_list(doctor_client):
    lists = doctor_client.get_json("/clinic/lists").data
    lists["conditions"] = [c for c in lists["conditions"] if c["key"] != "kidney_disease"]
    response = doctor_client.put_json("/clinic/lists", lists)
    assert response.status_code == 422
    assert "Older adult with kidney disease" in response.data["detail"]


# Medicine settings ----------------------------------------------------------------


def test_doctor_changes_the_sample_patients(doctor_client, nurse_client, clinic):
    data = doctor_client.get_json("/clinic/medicines").data
    assert data["banned_combination_warning"] is True
    data["sample_patients"] = [
        {"label": "Newborn", "age_years": 0, "age_months": 1, "gender": "male", "weight_kg": 3.5}
    ]
    data["banned_combination_warning"] = False
    response = doctor_client.put_json("/clinic/medicines", data)
    assert response.status_code == 200, response.data
    clinic.refresh_from_db()
    settings = clinic.get_settings().medicines
    assert [s.label for s in settings.sample_patients] == ["Newborn"]
    assert settings.banned_combination_warning is False
    assert nurse_client.put_json("/clinic/medicines", data).status_code == 403


def test_a_sample_patients_conditions_must_be_on_the_list(doctor_client):
    data = doctor_client.get_json("/clinic/medicines").data
    data["sample_patients"][0]["conditions"] = ["martian_flu"]
    response = doctor_client.put_json("/clinic/medicines", data)
    assert response.status_code == 422
    assert "martian_flu" in response.data["detail"]
