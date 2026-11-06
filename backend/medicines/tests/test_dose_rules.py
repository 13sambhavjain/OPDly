"""The clinic's medicines and their dose rules (requirements §4, D-0012)."""

from datetime import date
from decimal import Decimal

import pytest

from accounts.models import Role
from conftest import ApiClient, make_clinic, make_patient, make_user
from medicines.models import BannedCombination, DoseRule, Drug
from patients.models import PatientCondition

pytestmark = pytest.mark.usefixtures("opd_time")

# OPD_MORNING in conftest is 2026-10-26.
CHILD_DOB = date(2021, 3, 1)  # 5 years old
ADULT_DOB = date(1990, 5, 14)


def kg(value):
    return {"value": value, "unit": "kg"}


@pytest.fixture
def syrup(clinic) -> Drug:
    return Drug.objects.create(
        clinic=clinic,
        name="Paracetamol 250 mg/5 ml syrup",
        form=Drug.Form.SYRUP,
        ingredients=[{"name": "Paracetamol", "strength": "250 mg/5 ml"}],
        dose_unit="ml",
        mg_per_unit=Decimal(50),
        round_to=Decimal("0.5"),
        frequency="Every 6 hours if fever",
        timing="After food",
        duration="3 days",
        precautions="Not more than 4 doses a day",
    )


def rule(drug, position=0, status=DoseRule.Status.LIVE, **fields) -> DoseRule:
    made = DoseRule.objects.create(clinic=drug.clinic, drug=drug, position=position, **fields)
    if status == DoseRule.Status.LIVE:
        # Rules start as drafts; this is what making one live does.
        DoseRule.objects.filter(pk=made.pk).update(status=status)
        made.refresh_from_db()
    return made


def start_visit(doctor_client, nurse_client, patient) -> dict:
    token_id = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data["id"]
    return doctor_client.post_json("/visits", {"token_id": token_id}).data


@pytest.fixture
def child_visit(clinic, doctor_client, nurse_client) -> dict:
    child = make_patient(clinic, 1, name="Aarav Verma", date_of_birth=CHILD_DOB, gender="male")
    return start_visit(doctor_client, nurse_client, child)


@pytest.fixture
def adult_visit(clinic, doctor_client, nurse_client) -> dict:
    adult = make_patient(clinic, 2, date_of_birth=ADULT_DOB)
    return start_visit(doctor_client, nurse_client, adult)


def suggest(client, visit, drug, extra=None) -> dict:
    body = {"drug_ids": [drug.pk], "extra": extra or {}}
    response = client.post_json(f"/visits/{visit['id']}/dose-suggestions", body)
    assert response.status_code == 200, response.data
    [suggestion] = response.data
    return suggestion


def test_a_dose_per_kg_is_worked_out_and_rounded(doctor_client, child_visit, syrup):
    rule(
        syrup,
        mg_per_kg=Decimal(15),
        max_mg=Decimal(500),
        conditions=[{"field": "age_years", "op": "<", "value": 12}],
    )
    found = suggest(doctor_client, child_visit, syrup, {"weight": kg(12.5)})
    # 187.5 mg is 3.75 ml, rounded to the nearest half ml.
    assert found["dose"] == "4 ml"
    assert found["explanation"] == "15 mg/kg × 12.5 kg = 187.5 mg → 4 ml (50 mg per ml)"
    assert found["frequency"] == "Every 6 hours if fever"
    assert found["timing"] == "After food"
    assert found["note"] == "Not more than 4 doses a day"
    assert found["rule_position"] == 0


def test_a_dose_per_kg_stops_at_its_maximum(doctor_client, child_visit, syrup):
    rule(syrup, mg_per_kg=Decimal(15), max_mg=Decimal(500))
    found = suggest(doctor_client, child_visit, syrup, {"weight": kg(40)})
    assert found["dose"] == "10 ml"
    assert "600 mg, at most 500 mg" in found["explanation"]


def test_weight_in_another_unit_is_converted(doctor_client, child_visit, syrup, clinic):
    clinic.settings = {
        "extra_fields": {
            "visit": [
                {
                    "key": "weight",
                    "label": "Weight",
                    "type": "number",
                    "units": [{"unit": "kg"}, {"unit": "lb"}],
                }
            ]
        }
    }
    clinic.save()
    rule(syrup, mg_per_kg=Decimal(10))
    found = suggest(doctor_client, child_visit, syrup, {"weight": {"value": 44.09, "unit": "lb"}})
    # 44.09 lb is 20 kg: 200 mg is 4 ml.
    assert found["dose"] == "4 ml"


def test_a_missing_weight_asks_for_it_instead_of_guessing(doctor_client, child_visit, syrup):
    rule(syrup, mg_per_kg=Decimal(15))
    found = suggest(doctor_client, child_visit, syrup)
    assert found["dose"] == ""
    assert found["missing"] == ["Weight"]
    assert found["message"] == "Record Weight to get a dose."


def test_an_unknown_condition_doesnt_fall_through_to_a_later_rule(
    doctor_client, child_visit, adult_visit, syrup
):
    weight_under_20 = {"field": "visit.weight", "op": "<", "value": 20, "unit": "kg"}
    child = {"field": "age_years", "op": "<", "value": 12}
    rule(syrup, 0, dose_text="5 ml", conditions=[child, weight_under_20])
    rule(syrup, 1, dose_text="10 ml")

    # The child's weight isn't recorded, so the adult dose must not be offered.
    found = suggest(doctor_client, child_visit, syrup)
    assert found["dose"] == "" and found["missing"] == ["Weight"]
    assert suggest(doctor_client, child_visit, syrup, {"weight": kg(15)})["dose"] == "5 ml"
    assert suggest(doctor_client, child_visit, syrup, {"weight": kg(25)})["dose"] == "10 ml"
    # For the adult, "under 12" is already false, so the missing weight doesn't matter.
    assert suggest(doctor_client, adult_visit, syrup)["dose"] == "10 ml"


def test_an_exception_comes_before_the_general_rule(
    doctor_client, adult_visit, syrup, clinic, doctor
):
    rule(
        syrup,
        0,
        warning="Check with the obstetrician first",
        conditions=[{"field": "condition", "op": "has", "value": "pregnancy"}],
    )
    rule(syrup, 1, dose_text="10 ml", frequency="1-1-1")
    found = suggest(doctor_client, adult_visit, syrup)
    assert (found["dose"], found["frequency"], found["warning"]) == ("10 ml", "1-1-1", "")

    PatientCondition.objects.create(
        clinic=clinic,
        patient_id=adult_visit["patient"]["id"],
        key="pregnancy",
        label="Pregnancy",
        recorded_by=doctor,
    )
    found = suggest(doctor_client, adult_visit, syrup)
    assert found["dose"] == ""
    assert found["warning"] == "Check with the obstetrician first"


def test_fields_genders_and_units_in_conditions(doctor_client, child_visit, syrup):
    fever = {"field": "visit.temperature", "op": ">=", "value": 38, "unit": "°C"}
    boy = {"field": "gender", "op": "is", "value": "male"}
    rule(syrup, 0, dose_text="7.5 ml", conditions=[fever, boy])
    rule(syrup, 1, dose_text="5 ml", conditions=[{"field": "age_months", "op": ">=", "value": 60}])
    # 100.8 °F is 38.2 °C.
    hot = {"temperature": {"value": 100.8, "unit": "°F"}}
    assert suggest(doctor_client, child_visit, syrup, hot)["dose"] == "7.5 ml"
    warm = {"temperature": {"value": 37.2, "unit": "°C"}}
    assert suggest(doctor_client, child_visit, syrup, warm)["dose"] == "5 ml"


def test_without_rules_the_medicines_usual_dose_is_used(doctor_client, adult_visit, clinic):
    tablet = Drug.objects.create(
        clinic=clinic,
        name="Cetirizine 10 mg tablet",
        ingredients=[{"name": "Cetirizine", "strength": "10 mg"}],
        dose_unit="tab",
        dose="1 tab",
        frequency="0-0-1",
    )
    found = suggest(doctor_client, adult_visit, tablet)
    assert (found["dose"], found["frequency"]) == ("1 tab", "0-0-1")
    assert found["rule_id"] is None


def test_when_no_rule_fits_the_usual_dose_applies(doctor_client, adult_visit, syrup):
    rule(syrup, dose_text="5 ml", conditions=[{"field": "age_years", "op": "<", "value": 12}])
    found = suggest(doctor_client, adult_visit, syrup)
    assert found["dose"] == ""
    assert found["message"] == "No rule fits this patient, and the medicine has no usual dose."

    syrup.dose = "10 ml"
    syrup.save()
    found = suggest(doctor_client, adult_visit, syrup)
    assert (found["dose"], found["message"]) == ("10 ml", "")
    assert found["explanation"] == "The medicine's usual dose."


def test_draft_rules_are_tried_on_samples_but_not_used_in_visits(
    doctor_client, nurse_client, child_visit, syrup
):
    draft = rule(syrup, mg_per_kg=Decimal(15), max_mg=Decimal(500), status=DoseRule.Status.DRAFT)
    assert suggest(doctor_client, child_visit, syrup, {"weight": kg(12)})["dose"] == ""

    tried = nurse_client.post_json(f"/medicines/drugs/{syrup.pk}/try", {}).data
    by_label = {t["sample"]["label"]: t["suggestion"] for t in tried}
    assert len(by_label) == 7
    assert by_label["Small child"]["dose"] == "4 ml"  # 14 kg: 210 mg
    assert by_label["Small child"]["rule_status"] == "draft"
    assert by_label["Adult"]["dose"] == "10 ml"
    assert by_label["Child, weight not recorded"]["missing"] == ["Weight"]

    own = {"label": "Twins", "age_years": 1, "gender": "male", "weight_kg": 9}
    [mine] = nurse_client.post_json(f"/medicines/drugs/{syrup.pk}/try", {"samples": [own]}).data
    assert mine["suggestion"]["dose"] == "2.5 ml"  # 135 mg is 2.7 ml

    # Only a doctor makes a rule live.
    url = f"/medicines/rules/{draft.pk}/status"
    assert nurse_client.put_json(url, {"status": "live"}).status_code == 403
    live = doctor_client.put_json(url, {"status": "live"})
    assert live.status_code == 200 and live.data["status"] == "live"
    assert suggest(doctor_client, child_visit, syrup, {"weight": kg(12)})["dose"] == "3.5 ml"


def test_a_changed_rule_goes_back_to_draft(doctor_client, syrup):
    made = rule(syrup, dose_text="5 ml")
    made.note = "From the hospital formulary"
    made.save()
    assert DoseRule.objects.get(pk=made.pk).status == "live"
    made.dose_text = "7.5 ml"
    made.save()
    assert DoseRule.objects.get(pk=made.pk).status == "draft"


def test_rules_in_words(nurse_client, syrup):
    rule(
        syrup,
        0,
        warning="Avoid",
        conditions=[{"field": "condition", "op": "has", "value": "liver_disease"}],
    )
    rule(
        syrup,
        1,
        mg_per_kg=Decimal(15),
        max_mg=Decimal(500),
        conditions=[
            {"field": "age_years", "op": "<", "value": 12},
            {"field": "visit.weight", "op": ">=", "value": 5, "unit": "kg"},
        ],
    )
    rule(syrup, 2, dose_text="10 ml", status=DoseRule.Status.DRAFT)
    drug = nurse_client.get_json(f"/medicines/drugs/{syrup.pk}").data
    assert [(r["when"], r["then"], r["status"]) for r in drug["rules"]] == [
        ("If has Liver disease", "no dose. Warning: Avoid", "live"),
        ("If age under 12 years and Weight at least 5 kg", "15 mg/kg, at most 500 mg", "live"),
        ("Everyone else", "10 ml", "draft"),
    ]
    assert (drug["live_rules"], drug["draft_rules"]) == (2, 1)
    assert all(r["problem"] == "" for r in drug["rules"])


def test_a_rule_that_no_longer_fits_cant_go_live(doctor_client, syrup, clinic):
    made = rule(
        syrup,
        dose_text="5 ml",
        status=DoseRule.Status.DRAFT,
        conditions=[{"field": "visit.height", "op": ">", "value": 100, "unit": "cm"}],
    )
    drug = doctor_client.get_json(f"/medicines/drugs/{syrup.pk}").data
    assert "no such field" in drug["rules"][0]["problem"]
    response = doctor_client.put_json(f"/medicines/rules/{made.pk}/status", {"status": "live"})
    assert response.status_code == 422

    per_kg_without_strength = Drug.objects.create(
        clinic=clinic, name="Ointment", ingredients=[{"name": "Mupirocin"}], dose_unit="g"
    )
    made = rule(per_kg_without_strength, mg_per_kg=Decimal(1), status=DoseRule.Status.DRAFT)
    response = doctor_client.put_json(f"/medicines/rules/{made.pk}/status", {"status": "live"})
    assert response.status_code == 422
    assert "mg per dose unit" in response.data["detail"]


def test_banned_combinations_are_flagged_loudly_but_never_block(
    doctor_client, nurse_client, adult_visit, clinic
):
    BannedCombination.objects.create(
        ingredients=["paracetamol", "Chlorpheniramine "],
        notification="S.O. 0000(E)",
        notified_on=date(2024, 8, 12),
    )
    combination = Drug.objects.create(
        clinic=clinic,
        name="Cold tablet",
        ingredients=[{"name": "Chlorpheniramine"}, {"name": "Paracetamol"}],
        dose="1 tab",
    )
    [listed] = nurse_client.get_json("/medicines/drugs").data
    assert listed["banned_warning"].startswith("Same ingredients as a combination banned by S.O.")
    found = suggest(doctor_client, adult_visit, combination)
    assert found["dose"] == "1 tab"
    assert "banned" in found["banned_warning"]

    clinic.settings = {"medicines": {"banned_combination_warning": False}}
    clinic.save()
    assert suggest(doctor_client, adult_visit, combination)["banned_warning"] == ""


def test_medicine_rows_remember_the_medicine_on_the_list(doctor_client, adult_visit, syrup, clinic):
    row = {"uid": "0b8a3f0e-34a7-4f3c-9d55-4d8f6f0a1b2c", "name": syrup.name, "drug_id": syrup.pk}
    url = f"/visits/{adult_visit['id']}"
    saved = doctor_client.put_json(url, {"version": 0, "medicines": [row]})
    assert saved.data["content"]["medicines"][0]["drug_id"] == syrup.pk

    other = make_clinic("other", "Other Clinic")
    theirs = Drug.objects.create(clinic=other, name="Theirs", ingredients=[{"name": "X"}])
    body = {"version": 1, "medicines": [{**row, "drug_id": theirs.pk}]}
    assert doctor_client.put_json(url, body).status_code == 422


def test_the_list_offers_active_medicines(nurse_client, syrup, clinic):
    Drug.objects.create(
        clinic=clinic, name="Old syrup", ingredients=[{"name": "X"}], is_active=False
    )
    assert [d["name"] for d in nurse_client.get_json("/medicines/drugs").data] == [syrup.name]
    every = nurse_client.get_json("/medicines/drugs?include_inactive=true").data
    assert [d["name"] for d in every] == ["Old syrup", syrup.name]


def test_another_clinics_medicines_are_not_found(syrup):
    other = make_user(make_clinic("other", "Other Clinic"), "other-doctor", Role.DOCTOR)
    client = ApiClient()
    client.force_login(other)
    assert client.get_json(f"/medicines/drugs/{syrup.pk}").status_code == 404
    assert client.get_json("/medicines/drugs").data == []
