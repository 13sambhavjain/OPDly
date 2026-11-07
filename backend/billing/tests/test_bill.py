"""A visit's bill: worked out, changed, locked, collected (requirements §7, D-0014)."""

import uuid
from decimal import Decimal

import pytest

from catalogue.models import LabTest, Procedure
from clinics.models import Clinic
from conftest import make_clinic, make_patient
from medicines.models import Drug

pytestmark = pytest.mark.usefixtures("opd_time")


@pytest.fixture
def visit(doctor_client, nurse_client, clinic) -> dict:
    patient = make_patient(clinic, 1)
    token_id = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data["id"]
    return doctor_client.post_json("/visits", {"token_id": token_id}).data


@pytest.fixture
def lists(clinic) -> dict:
    return {
        "syrup": Drug.objects.create(clinic=clinic, name="Paracetamol syrup", price=45),
        "tablet": Drug.objects.create(clinic=clinic, name="Cetirizine 10 mg"),
        "dressing": Procedure.objects.create(clinic=clinic, name="Dressing", price=100),
        "cbc": LabTest.objects.create(clinic=clinic, name="CBC", price=250),
    }


def set_fee(clinic: Clinic, fee):
    clinic.settings = {**clinic.settings, "billing": {"consultation_fee": fee}}
    clinic.save()


def save(client, visit, **rows) -> dict:
    """Save the visit with these rows, each given as (name, list item or None)."""
    keys = {"medicines": "drug_id", "procedures": "procedure_id", "tests": "lab_test_id"}
    body = {"version": visit["version"]}
    for section, items in rows.items():
        body[section] = [
            {"uid": str(uuid.uuid4()), "name": name, keys[section]: item.pk if item else None}
            for name, item in items
        ]
    response = client.put_json(f"/visits/{visit['id']}", body)
    assert response.status_code == 200, response.data
    return response.data


def full_visit(client, visit, lists) -> dict:
    return save(
        client,
        visit,
        medicines=[("Paracetamol syrup", lists["syrup"]), ("Cetirizine 10 mg", lists["tablet"])],
        procedures=[("Dressing", lists["dressing"]), ("Ear syringing", None)],
        tests=[("CBC", lists["cbc"])],
    )


def bill(client, visit) -> dict:
    return client.get_json(f"/visits/{visit['id']}").data["bill"]


def total(client, visit, amount):
    return client.put_json(f"/billing/visits/{visit['id']}/total", {"amount": amount})


def test_the_bill_adds_up_priced_medicines_procedures_tests_and_the_fee(
    doctor_client, visit, lists, clinic
):
    set_fee(clinic, "200")
    saved = full_visit(doctor_client, visit, lists)
    found = saved["bill"]
    assert [(line["kind"], line["name"], line["price"]) for line in found["lines"]] == [
        ("consultation", "Consultation", "200.00"),
        ("medicine", "Paracetamol syrup", "45.00"),
        ("procedure", "Dressing", "100.00"),
        ("test", "CBC", "250.00"),
    ]
    # Without a price on the list, or typed by hand: named, so nothing is missed silently.
    assert found["unpriced"] == ["Cetirizine 10 mg", "Ear syringing"]
    assert found["calculated"] == found["total"] == "595.00"
    assert (found["locked"], found["collected"], found["changed_by"]) == (False, False, "")


def test_a_nurse_changes_an_unlocked_total_and_only_a_doctor_a_locked_one(
    doctor_client, nurse_client, visit, lists
):
    full_visit(doctor_client, visit, lists)
    changed = total(nurse_client, visit, "350")
    assert changed.status_code == 200
    assert (changed.data["total"], changed.data["calculated"]) == ("350.00", "395.00")
    assert changed.data["changed_by"] == "nurse"

    assert (
        nurse_client.put_json(f"/billing/visits/{visit['id']}/lock", {"locked": True}).status_code
        == 403
    )
    locked = doctor_client.put_json(f"/billing/visits/{visit['id']}/lock", {"locked": True}).data
    assert (locked["locked"], locked["locked_by"], locked["total"]) == (True, "doctor", "350.00")

    refused = total(nurse_client, visit, "300")
    assert refused.status_code == 403
    assert refused.data["detail"] == "The doctor has locked the cost."
    assert bill(nurse_client, visit)["can_change"] is False
    assert total(doctor_client, visit, "300").data["total"] == "300.00"


def test_locking_fixes_the_total_and_unlocking_lets_it_follow_the_rows_again(
    doctor_client, visit, lists
):
    saved = save(doctor_client, visit, medicines=[("Paracetamol syrup", lists["syrup"])])
    doctor_client.put_json(f"/billing/visits/{visit['id']}/lock", {"locked": True})
    more = save(
        doctor_client,
        saved,
        medicines=[("Paracetamol syrup", lists["syrup"])],
        tests=[("CBC", lists["cbc"])],
    )
    # The rows now add up to more, but the locked total stays as agreed.
    assert (more["bill"]["total"], more["bill"]["calculated"]) == ("45.00", "295.00")
    unlocked = doctor_client.put_json(f"/billing/visits/{visit['id']}/lock", {"locked": False}).data
    assert (unlocked["locked"], unlocked["total"]) == (False, "295.00")


def test_marking_the_cash_collected_fixes_the_total_until_undone(
    doctor_client, nurse_client, visit, lists
):
    full_visit(doctor_client, visit, lists)
    collected = nurse_client.put_json(
        f"/billing/visits/{visit['id']}/collected", {"collected": True}
    ).data
    assert (collected["collected"], collected["collected_by"]) == (True, "nurse")
    assert collected["can_change"] is False
    refused = total(doctor_client, visit, "100")
    assert refused.status_code == 409
    assert refused.data["detail"] == (
        "The cash is marked collected. Undo that first to change the total."
    )
    undone = doctor_client.put_json(
        f"/billing/visits/{visit['id']}/collected", {"collected": False}
    ).data
    assert (undone["collected"], undone["can_change"]) == (False, True)
    assert total(doctor_client, visit, None).data["total"] == "395.00"


def test_finishing_copies_the_prices_so_later_list_changes_leave_the_bill_alone(
    doctor_client, visit, lists, clinic
):
    set_fee(clinic, "200")
    full_visit(doctor_client, visit, lists)
    doctor_client.post_json(f"/visits/{visit['id']}/finish", {"handoff": "patient"})
    Drug.objects.filter(pk=lists["syrup"].pk).update(price=Decimal(60))
    Drug.objects.filter(pk=lists["tablet"].pk).update(price=Decimal(30))
    set_fee(clinic, "300")
    after = bill(doctor_client, visit)
    assert after["calculated"] == "595.00"
    # A medicine without a price when the visit was finished stays off its bill.
    assert after["unpriced"] == ["Cetirizine 10 mg", "Ear syringing"]


def test_nurses_see_no_cost_when_the_clinic_says_so(doctor_client, nurse_client, visit, lists):
    doctor_client.put_json("/clinic/billing", {"nurses_see_cost": False, "consultation_fee": "150"})
    full_visit(doctor_client, visit, lists)
    assert bill(nurse_client, visit) is None
    assert bill(doctor_client, visit)["total"] == "545.00"
    assert total(nurse_client, visit, "10").status_code == 403
    refused = nurse_client.put_json(f"/billing/visits/{visit['id']}/collected", {"collected": True})
    assert refused.status_code == 403
    # The lists don't show prices to them either.
    assert nurse_client.get_json("/catalogue/tests").data[0]["price"] is None
    assert nurse_client.get_json("/catalogue/procedures").data[0]["price"] is None
    assert {d["price"] for d in nurse_client.get_json("/medicines/drugs").data} == {None}
    assert nurse_client.get_json("/clinic/billing").data == {
        "nurses_see_cost": False,
        "consultation_fee": None,
        "fee_hidden": True,
    }
    assert doctor_client.get_json("/catalogue/procedures").data[0]["price"] == "100.00"


def test_only_a_doctor_changes_the_billing_settings(doctor_client, nurse_client, clinic):
    body = {"nurses_see_cost": True, "consultation_fee": "250.50"}
    assert nurse_client.put_json("/clinic/billing", body).status_code == 403
    saved = doctor_client.put_json("/clinic/billing", body).data
    assert saved == {"nurses_see_cost": True, "consultation_fee": "250.50", "fee_hidden": False}
    cleared = doctor_client.put_json("/clinic/billing", {"nurses_see_cost": True}).data
    assert cleared["consultation_fee"] is None
    assert (
        doctor_client.put_json(
            "/clinic/billing", {"nurses_see_cost": True, "consultation_fee": "-5"}
        ).status_code
        == 422
    )


def test_a_procedure_on_the_list_is_linked_and_another_clinics_is_refused(
    doctor_client, visit, lists
):
    saved = save(doctor_client, visit, procedures=[("Dressing", lists["dressing"])])
    assert saved["content"]["procedures"][0]["procedure_id"] == lists["dressing"].pk
    theirs = Procedure.objects.create(clinic=make_clinic("other", "Other Clinic"), name="Dressing")
    row = {"uid": str(uuid.uuid4()), "name": "Dressing", "procedure_id": theirs.pk}
    response = doctor_client.put_json(
        f"/visits/{visit['id']}", {"version": saved["version"], "procedures": [row]}
    )
    assert response.status_code == 422
    assert response.data["detail"] == "A procedure isn't on the clinic's list. Reload the page."
