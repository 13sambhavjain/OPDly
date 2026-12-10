"""The doctor edits medicines and their dose rules in the app (slice 10, D-0012)."""

import pytest

from medicines.models import DoseRule

pytestmark = pytest.mark.usefixtures("opd_time")

SYRUP = {
    "name": "Paracetamol 250 mg/5 ml syrup",
    "form": "syrup",
    "ingredients": [{"name": "Paracetamol", "strength": "250 mg/5 ml"}],
    "dose_unit": "ml",
    "mg_per_unit": "50",
    "round_to": "0.5",
    "frequency": "Every 6 hours if fever",
    "duration": "3 days",
    "price": "45",
}
UNDER_12 = {"field": "age_years", "op": "<", "value": 12}


def clinic_log(client) -> list[dict]:
    return client.get_json("/activity").data["entries"]


@pytest.fixture
def drug(doctor_client) -> dict:
    response = doctor_client.post_json("/medicines/drugs", SYRUP)
    assert response.status_code == 200, response.data
    return response.data


def add_rule(client, drug: dict, **rule) -> dict:
    response = client.post_json(f"/medicines/drugs/{drug['id']}/rules", rule)
    assert response.status_code == 200, response.data
    return response.data


def make_live(client, rule: dict) -> None:
    response = client.put_json(f"/medicines/rules/{rule['id']}/status", {"status": "live"})
    assert response.status_code == 200, response.data


def test_doctor_adds_a_medicine(doctor_client, nurse_client, drug):
    assert drug["name"] == SYRUP["name"]
    assert drug["mg_per_unit"] == 50
    assert drug["price"] == "45.00"
    assert drug["rules"] == []
    names = [d["name"] for d in nurse_client.get_json("/medicines/drugs").data]
    assert names == [SYRUP["name"]]
    assert clinic_log(doctor_client)[0]["text"] == f"Added the medicine {SYRUP['name']}"


def test_only_a_doctor_edits_medicines(nurse_client, drug):
    assert nurse_client.post_json("/medicines/drugs", {**SYRUP, "name": "X"}).status_code == 403
    assert nurse_client.put_json(f"/medicines/drugs/{drug['id']}", SYRUP).status_code == 403
    body = {"dose_text": "5 ml"}
    assert nurse_client.post_json(f"/medicines/drugs/{drug['id']}/rules", body).status_code == 403


def test_names_are_unique_whatever_the_case(doctor_client, drug):
    response = doctor_client.post_json("/medicines/drugs", {**SYRUP, "name": SYRUP["name"].upper()})
    assert response.status_code == 409


def test_a_medicine_needs_a_generic_name(doctor_client):
    response = doctor_client.post_json("/medicines/drugs", {**SYRUP, "ingredients": []})
    assert response.status_code == 422


def test_turning_a_medicine_off_takes_it_out_of_visits(doctor_client, drug):
    response = doctor_client.put_json(
        f"/medicines/drugs/{drug['id']}", {**SYRUP, "is_active": False, "price": "50"}
    )
    assert response.status_code == 200
    assert doctor_client.get_json("/medicines/drugs").data == []
    entry = clinic_log(doctor_client)[0]
    assert entry["text"] == f"Changed the medicine {SYRUP['name']}"
    assert entry["lines"] == ["In use: off", "Price: ₹50"]


def test_a_new_rule_is_a_draft_at_the_end(doctor_client, drug):
    first = add_rule(doctor_client, drug, conditions=[UNDER_12], mg_per_kg="15", max_mg="500")
    second = add_rule(doctor_client, drug, dose_text="10 ml")
    assert (first["status"], first["position"]) == ("draft", 1)
    assert second["position"] == 2
    assert first["when"] == "If age under 12 years"
    assert first["back_to_draft"] is False


def test_a_rule_that_cant_work_is_refused(doctor_client, drug):
    response = doctor_client.post_json(
        f"/medicines/drugs/{drug['id']}/rules",
        {"conditions": [{"field": "visit.height", "op": ">", "value": 100}], "dose_text": "5 ml"},
    )
    assert response.status_code == 422
    assert "no such field" in response.data["detail"]
    response = doctor_client.post_json(f"/medicines/drugs/{drug['id']}/rules", {})
    assert response.status_code == 422
    assert "doesn't do anything" in response.data["detail"]


def test_changing_a_live_rule_puts_it_back_to_draft(doctor_client, drug):
    rule = add_rule(doctor_client, drug, conditions=[UNDER_12], mg_per_kg="15", max_mg="500")
    make_live(doctor_client, rule)
    # The same rule sent back, numbers written differently, stays live.
    same = {"conditions": [UNDER_12], "mg_per_kg": "15.000", "max_mg": "500", "note": "BNF"}
    response = doctor_client.put_json(f"/medicines/rules/{rule['id']}", same)
    assert (response.data["status"], response.data["back_to_draft"]) == ("live", False)
    changed = {**same, "max_mg": "400"}
    response = doctor_client.put_json(f"/medicines/rules/{rule['id']}", changed)
    assert (response.data["status"], response.data["back_to_draft"]) == ("draft", True)
    entry = clinic_log(doctor_client)[0]
    assert entry["text"] == f"Changed a live dose rule of {SYRUP['name']}: back to draft"


def test_a_new_strength_puts_live_per_kg_rules_back_to_draft(doctor_client, drug):
    per_kg = add_rule(doctor_client, drug, conditions=[UNDER_12], mg_per_kg="15")
    fixed = add_rule(doctor_client, drug, dose_text="10 ml")
    make_live(doctor_client, per_kg)
    make_live(doctor_client, fixed)
    response = doctor_client.put_json(
        f"/medicines/drugs/{drug['id']}", {**SYRUP, "mg_per_unit": "25"}
    )
    statuses = [r["status"] for r in response.data["rules"]]
    assert statuses == ["draft", "live"]
    assert clinic_log(doctor_client)[0]["lines"] == [
        "mg per dose unit: 25",
        "Its strength changed: 1 live rule back to draft",
    ]


def test_rules_are_put_in_a_new_order(doctor_client, drug):
    adult = add_rule(doctor_client, drug, dose_text="10 ml")
    child = add_rule(doctor_client, drug, conditions=[UNDER_12], dose_text="5 ml")
    make_live(doctor_client, adult)
    url = f"/medicines/drugs/{drug['id']}/rule-order"
    response = doctor_client.put_json(url, {"rule_ids": [child["id"], adult["id"]]})
    assert response.status_code == 200
    assert [(r["id"], r["status"]) for r in response.data["rules"]] == [
        (child["id"], "draft"),
        (adult["id"], "draft"),
    ]
    assert doctor_client.put_json(url, {"rule_ids": [child["id"]]}).status_code == 422


def test_doctor_deletes_a_rule(doctor_client, drug):
    rule = add_rule(doctor_client, drug, dose_text="10 ml")
    make_live(doctor_client, rule)
    assert doctor_client.delete_json(f"/medicines/rules/{rule['id']}").status_code == 204
    assert not DoseRule.objects.filter(pk=rule["id"]).exists()
    assert clinic_log(doctor_client)[0]["text"] == f"Deleted a live dose rule of {SYRUP['name']}"


def test_another_clinics_medicine_isnt_found(drug, other_doctor_client):
    url = f"/medicines/drugs/{drug['id']}"
    assert other_doctor_client.put_json(url, SYRUP).status_code == 404
    assert other_doctor_client.post_json(f"{url}/rules", {"dose_text": "5 ml"}).status_code == 404


# Tests and procedures --------------------------------------------------------------


def test_doctor_adds_and_changes_a_test(doctor_client, nurse_client):
    response = doctor_client.post_json(
        "/catalogue/tests", {"name": "CBC", "instructions": "", "price": "300"}
    )
    assert response.status_code == 200, response.data
    test = response.data
    assert (test["name"], test["price"], test["is_active"]) == ("CBC", "300.00", True)
    changed = {"name": "CBC", "instructions": "No fasting needed", "price": "350"}
    response = doctor_client.put_json(f"/catalogue/tests/{test['id']}", changed)
    assert response.data["price"] == "350.00"
    assert nurse_client.post_json("/catalogue/tests", {"name": "LFT"}).status_code == 403
    assert doctor_client.post_json("/catalogue/tests", {"name": "cbc"}).status_code == 409
    entry = clinic_log(doctor_client)[0]
    assert entry["text"] == "Changed the test CBC"
    assert entry["lines"] == ["Instructions: No fasting needed", "Price: ₹350"]


def test_a_procedure_turned_off_leaves_the_list(doctor_client):
    made = doctor_client.post_json("/catalogue/procedures", {"name": "Dressing", "price": None})
    assert made.status_code == 200
    body = {"name": "Dressing", "is_active": False}
    response = doctor_client.put_json(f"/catalogue/procedures/{made.data['id']}", body)
    assert response.data["is_active"] is False
    assert doctor_client.get_json("/catalogue/procedures").data == []
    everything = doctor_client.get_json("/catalogue/procedures?include_inactive=true").data
    assert [p["name"] for p in everything] == ["Dressing"]


@pytest.fixture
def other_doctor_client(db):
    from accounts.models import Role
    from conftest import ApiClient, make_clinic, make_user

    client = ApiClient()
    client.force_login(make_user(make_clinic("other", "Other Clinic"), "other-doc", Role.DOCTOR))
    return client
