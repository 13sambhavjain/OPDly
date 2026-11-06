"""Writing the visit: sections, clinic fields, saving and finishing."""

import uuid

import pytest

from accounts.models import Role
from conftest import ApiClient, make_clinic, make_patient, make_user
from visits.models import Visit

pytestmark = pytest.mark.usefixtures("opd_time")


@pytest.fixture
def visit(doctor_client, nurse_client, clinic) -> dict:
    patient = make_patient(clinic, 1)
    token_id = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data["id"]
    return doctor_client.post_json("/visits", {"token_id": token_id}).data


def uid() -> str:
    return str(uuid.uuid4())


def save(client, visit: dict, **content):
    return client.put_json(f"/visits/{visit['id']}", {"version": visit["version"], **content})


def kg(value):
    return {"value": value, "unit": "kg"}


def test_a_new_visit_is_empty(visit):
    content = visit["content"]
    assert visit["version"] == 0
    assert content["symptoms"] == [] and content["medicines"] == []
    assert content["extra"] == {}
    assert content["notes"] == ""


def test_doctor_saves_every_section(doctor_client, visit):
    medicine = {
        "uid": uid(),
        "name": "Paracetamol 500 mg",
        "dose": "1 tab",
        "frequency": "1-0-1",
        "timing": "After food",
        "duration": "3 days",
    }
    response = save(
        doctor_client,
        visit,
        extra={"weight": kg(62.5), "bp": "130/85"},
        symptoms=[{"uid": uid(), "name": "Fever", "duration": "2 days"}],
        symptoms_note="Worse at night",
        notes="Viral fever likely.",
        medicines=[medicine],
        precautions=[{"uid": uid(), "name": "Plenty of fluids"}],
        procedures=[{"uid": uid(), "name": "Tepid sponging", "note": "In the clinic"}],
        tests=[{"uid": uid(), "name": "CBC"}],
        tests_note="If fever lasts beyond 3 days",
    )
    assert response.status_code == 200
    assert response.data["version"] == 1

    content = doctor_client.get_json(f"/visits/{visit['id']}").data["content"]
    assert content["extra"] == {"weight": kg(62.5), "bp": "130/85"}
    assert content["symptoms"][0]["name"] == "Fever"
    assert content["symptoms_note"] == "Worse at night"
    assert content["notes"] == "Viral fever likely."
    assert content["medicines"] == [{**medicine, "note": "", "drug_id": None}]
    assert content["precautions"][0]["name"] == "Plenty of fluids"
    assert content["procedures"][0]["note"] == "In the clinic"
    assert content["tests"][0]["name"] == "CBC"
    assert content["tests_note"] == "If fever lasts beyond 3 days"


def test_extra_spaces_are_removed_from_rows(doctor_client, visit):
    response = save(doctor_client, visit, tests=[{"uid": uid(), "name": "  Blood   sugar "}])
    assert response.data["content"]["tests"][0]["name"] == "Blood sugar"


def test_a_row_needs_a_name(doctor_client, visit):
    response = save(doctor_client, visit, tests=[{"uid": uid(), "name": "   "}])
    assert response.status_code == 422


def test_rows_keep_their_id_and_order_across_saves(doctor_client, visit):
    a, b, c = uid(), uid(), uid()
    first = save(
        doctor_client,
        visit,
        tests=[{"uid": a, "name": "CBC"}, {"uid": b, "name": "ESR"}, {"uid": c, "name": "LFT"}],
    ).data
    # Drop ESR, edit CBC, move LFT first.
    second = save(
        doctor_client,
        first,
        tests=[{"uid": c, "name": "LFT"}, {"uid": a, "name": "CBC with ESR"}],
    ).data
    assert [(t["uid"], t["name"]) for t in second["content"]["tests"]] == [
        (c, "LFT"),
        (a, "CBC with ESR"),
    ]


def test_the_same_row_id_twice_is_refused(doctor_client, visit):
    same = uid()
    response = save(
        doctor_client,
        visit,
        tests=[{"uid": same, "name": "CBC"}],
        precautions=[{"uid": same, "name": "Rest"}],
    )
    assert response.status_code == 422


def test_a_save_from_an_older_version_is_refused(doctor_client, visit):
    assert save(doctor_client, visit, notes="From the laptop").status_code == 200
    # The tablet still has version 0.
    response = save(doctor_client, visit, notes="From the tablet")
    assert response.status_code == 409
    assert "another device" in response.data["detail"]
    content = doctor_client.get_json(f"/visits/{visit['id']}").data["content"]
    assert content["notes"] == "From the laptop"


def test_nurse_can_read_but_not_write(nurse_client, visit):
    assert save(nurse_client, visit, notes="x").status_code == 403
    assert nurse_client.get_json(f"/visits/{visit['id']}").status_code == 200


def test_another_clinics_visit_is_not_found(visit):
    other = make_user(make_clinic("other", "Other Clinic"), "other-doctor", Role.DOCTOR)
    client = ApiClient()
    client.force_login(other)
    assert client.get_json(f"/visits/{visit['id']}").status_code == 404
    assert save(client, visit, notes="x").status_code == 404


def test_temperature_is_in_celsius_or_fahrenheit(doctor_client, visit, nurse_client):
    form = nurse_client.get_json("/clinic/visit-form").data
    [temperature] = [f for f in form["visit_fields"] if f["key"] == "temperature"]
    # The first unit is the default, and each unit has its own range.
    assert [u["unit"] for u in temperature["units"]] == ["°C", "°F"]

    celsius = save(doctor_client, visit, extra={"temperature": {"value": 38.2, "unit": "°C"}})
    assert celsius.data["content"]["extra"]["temperature"] == {"value": 38.2, "unit": "°C"}
    fahrenheit = {"value": 100.8, "unit": "°F"}
    saved = save(doctor_client, celsius.data, extra={"temperature": fahrenheit}).data
    assert saved["content"]["extra"]["temperature"] == fahrenheit

    # 100 is a fever in °F, but not a temperature in °C.
    response = save(doctor_client, saved, extra={"temperature": {"value": 100, "unit": "°C"}})
    assert response.status_code == 422
    assert response.data["detail"] == "Temperature must be between 32 and 43 °C."


def test_old_values_keep_their_unit_when_the_default_changes(doctor_client, visit, clinic):
    saved = save(doctor_client, visit, extra={"temperature": {"value": 38.2, "unit": "°C"}}).data
    clinic.settings = {
        "extra_fields": {
            "visit": [
                {
                    "key": "temperature",
                    "label": "Temperature",
                    "type": "number",
                    "units": [{"unit": "°F"}, {"unit": "°C"}],
                }
            ]
        }
    }
    clinic.save()
    content = doctor_client.get_json(f"/visits/{visit['id']}").data["content"]
    assert content["extra"]["temperature"] == {"value": 38.2, "unit": "°C"}
    assert save(doctor_client, saved, extra=content["extra"]).status_code == 200


@pytest.mark.parametrize(
    "extra, message",
    [
        ({"height": 160}, "Unknown field: height."),
        ({"weight": 62}, "Weight needs a unit."),
        ({"weight": "heavy"}, "Weight needs a unit."),
        ({"weight": kg(900)}, "Weight must be between 0.3 and 300 kg."),
        ({"weight": {"value": 62, "unit": "lb"}}, "Weight must be in kg."),
        ({"bp": 120}, "BP must be text."),
        ({"bp": kg(1)}, "BP must be text."),
    ],
)
def test_field_values_are_checked(doctor_client, visit, extra, message):
    response = save(doctor_client, visit, extra=extra)
    assert response.status_code == 422
    assert response.data["detail"] == message


def test_an_empty_value_clears_the_field(doctor_client, visit):
    first = save(doctor_client, visit, extra={"weight": kg(60), "bp": "120/80"}).data
    second = save(doctor_client, first, extra={"weight": kg(61), "bp": ""}).data
    assert second["content"]["extra"] == {"weight": kg(61)}


def test_values_of_a_retired_field_are_kept(doctor_client, visit, clinic):
    spo2 = {"value": 98, "unit": "%"}
    first = save(doctor_client, visit, extra={"weight": kg(60), "spo2": spo2}).data
    clinic.settings = {
        "extra_fields": {
            "visit": [
                {"key": "weight", "label": "Weight", "type": "number", "units": [{"unit": "kg"}]}
            ]
        }
    }
    clinic.save()
    second = save(doctor_client, first, extra={"weight": kg(59)}).data
    assert second["content"]["extra"] == {"weight": kg(59), "spo2": spo2}


def test_choice_and_yes_no_and_date_fields(doctor_client, visit, clinic):
    clinic.settings = {
        "extra_fields": {
            "visit": [
                {"key": "smoker", "label": "Smoker", "type": "yes_no"},
                {"key": "diet", "label": "Diet", "type": "choice", "options": ["Veg", "Non-veg"]},
                {"key": "review_on", "label": "Review on", "type": "date"},
            ]
        }
    }
    clinic.save()
    good = {"smoker": False, "diet": "Veg", "review_on": "2026-11-02"}
    saved = save(doctor_client, visit, extra=good).data
    assert saved["content"]["extra"] == good
    assert save(doctor_client, saved, extra={"diet": "Vegan"}).status_code == 422
    assert save(doctor_client, saved, extra={"smoker": "no"}).status_code == 422
    assert save(doctor_client, saved, extra={"review_on": "next week"}).status_code == 422


def test_required_fields_must_be_filled_before_finishing(doctor_client, visit, clinic):
    clinic.settings = {
        "extra_fields": {
            "visit": [{"key": "weight", "label": "Weight", "type": "number", "required": True}],
            "patient": [
                {
                    "key": "blood_group",
                    "label": "Blood group",
                    "type": "choice",
                    "options": ["A+", "B+"],
                    "required": True,
                }
            ],
        }
    }
    clinic.save()
    # Saving a draft never needs them.
    saved = save(doctor_client, visit, notes="Draft").data

    response = doctor_client.post_json(f"/visits/{visit['id']}/finish")
    assert response.status_code == 409
    assert response.data["detail"] == "Fill in before finishing: Weight, Blood group."

    save(doctor_client, saved, extra={"weight": 70})  # This clinic's weight has no unit.
    patient_id = visit["patient"]["id"]
    doctor_client.put_json(f"/patients/{patient_id}/extra", {"extra": {"blood_group": "B+"}})
    assert doctor_client.post_json(f"/visits/{visit['id']}/finish").status_code == 200


def test_past_visits_carry_their_sections(doctor_client, nurse_client, visit, clinic):
    save(
        doctor_client,
        visit,
        symptoms=[{"uid": uid(), "name": "Cough", "duration": "1 week"}],
        medicines=[{"uid": uid(), "name": "Cough syrup", "frequency": "1-1-1"}],
    )
    doctor_client.post_json(f"/visits/{visit['id']}/finish")

    token_id = nurse_client.post_json("/queue/tokens", {"patient_id": visit["patient"]["id"]}).data[
        "id"
    ]
    second = doctor_client.post_json("/visits", {"token_id": token_id}).data
    [past] = second["past_visits"]
    assert past["id"] == visit["id"]
    assert past["content"]["symptoms"][0]["name"] == "Cough"
    assert past["content"]["medicines"][0]["frequency"] == "1-1-1"


def test_visit_form_lists_the_clinics_fields(nurse_client, clinic):
    form = nurse_client.get_json("/clinic/visit-form").data
    assert [f["key"] for f in form["visit_fields"]] == [
        "weight",
        "temperature",
        "pulse",
        "bp",
        "spo2",
    ]
    assert form["patient_fields"][0]["key"] == "blood_group"
    assert "Fever" in form["symptoms"]
    assert form["conditions"][0]["key"] == "pregnancy"
    assert {"value": "mother", "label": "Mother"} in form["relations"]

    clinic.settings = {"lists": {"symptoms": ["Itching"]}}
    clinic.save()
    form = nurse_client.get_json("/clinic/visit-form").data
    assert form["symptoms"] == ["Itching"]
    # Other lists keep their defaults.
    assert "Diabetes" in form["family_conditions"]


def test_clinic_can_let_nurses_write_in_a_visit(nurse_client, doctor_client, clinic):
    patient = make_patient(clinic, 2)
    token_id = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data["id"]
    clinic.settings = {"permissions": {"write_visit": "nurse", "start_visit": "nurse"}}
    clinic.save()
    visit = nurse_client.post_json("/visits", {"token_id": token_id}).data
    response = save(nurse_client, visit, extra={"weight": kg(58)})
    assert response.status_code == 200
    # A nurse writing doesn't make the visit hers; only a doctor becomes its doctor.
    assert Visit.objects.get(pk=visit["id"]).doctor is None
    # Finishing stays with the doctor.
    assert nurse_client.post_json(f"/visits/{visit['id']}/finish").status_code == 403
    assert doctor_client.post_json(f"/visits/{visit['id']}/finish").status_code == 200
