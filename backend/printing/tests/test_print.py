"""Printed visits: the patient's copy, the full record, earlier visits, receipts (§8)."""

import uuid
from datetime import datetime

import pytest

from accounts.models import Role
from catalogue.models import LabTest
from conftest import IST, ApiClient, make_clinic, make_patient, make_user
from medicines.models import Drug

pytestmark = pytest.mark.usefixtures("opd_time")


@pytest.fixture
def patient(clinic):
    return make_patient(clinic, 1)


def start(doctor_client, nurse_client, patient) -> dict:
    token_id = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data["id"]
    return doctor_client.post_json("/visits", {"token_id": token_id}).data


def row(name, **more) -> dict:
    return {"uid": str(uuid.uuid4()), "name": name, **more}


def save(client, visit, **content) -> dict:
    response = client.put_json(f"/visits/{visit['id']}", {"version": visit["version"], **content})
    assert response.status_code == 200, response.data
    return response.data


@pytest.fixture
def written(doctor_client, nurse_client, patient, clinic) -> dict:
    """A finished visit with something in every part, and the patient's history."""
    syrup = Drug.objects.create(
        clinic=clinic,
        name="Calpol syrup",
        ingredients=[{"name": "Paracetamol", "strength": "250 mg/5 ml"}],
    )
    cbc = LabTest.objects.create(clinic=clinic, name="CBC")
    conditions = f"/patients/{patient.pk}/conditions"
    doctor_client.post_json(conditions, {"key": "drug_allergy", "values": {"allergic_to": "Sulfa"}})
    doctor_client.post_json(
        f"/patients/{patient.pk}/family-history", {"condition": "Diabetes", "relation": "father"}
    )
    doctor_client.put_json(f"/patients/{patient.pk}/extra", {"extra": {"blood_group": "B+"}})
    visit = start(doctor_client, nurse_client, patient)
    saved = save(
        doctor_client,
        visit,
        extra={"weight": {"value": 13, "unit": "kg"}},
        symptoms=[row("Fever", duration="3 days")],
        symptoms_note="Throat congested",
        notes="Likely viral. Watch for dengue.",
        medicines=[
            row(
                "Calpol syrup",
                drug_id=syrup.pk,
                dose="5 ml",
                frequency="1-1-1",
                timing="After food",
                duration="3 days",
                note="Only if fever",
            )
        ],
        precautions=[row("Plenty of fluids")],
        tests=[row("CBC", lab_test_id=cbc.pk, note="No fasting needed")],
    )
    doctor_client.put_json(
        f"/visits/{visit['id']}/tests/{saved['content']['tests'][0]['uid']}/result",
        {"text": "Hb 11.2 g/dL"},
    )
    finished = doctor_client.post_json(f"/visits/{visit['id']}/finish")
    assert finished.status_code == 200, finished.data
    return finished.data


def page(client, visit, **params) -> str:
    query = "&".join(f"{key}={value}" for key, value in {"output": "html", **params}.items())
    response = client.get(f"/api/printing/visits/{visit['id']}?{query}")
    assert response.status_code == 200, response.content
    return response.content.decode()


def test_the_patients_copy_leaves_out_the_notes_and_family_history_by_default(
    nurse_client, written
):
    copy = page(nurse_client, written)
    for shown in (
        "Asha Verma",
        "P-00001",
        "36 y, Female",
        "Drug allergy: Sulfa",
        "Blood group</span> B+",
        "Weight</span> 13 kg",
        "Fever (3 days)",
        "Throat congested",
        "Calpol syrup",
        # The generic name, because the medicine's name doesn't say it (IMC 2002, 1.5).
        "Paracetamol 250 mg/5 ml",
        "After food",
        "Only if fever",
        "Plenty of fluids",
        "CBC",
        "No fasting needed",
        "Hb 11.2 g/dL",
        "data:image/svg+xml",
    ):
        assert shown in copy, shown
    assert "Likely viral" not in copy
    assert "Diabetes" not in copy
    assert "Full record" not in copy
    assert "isn't finished" not in copy


def test_the_full_record_has_every_part(nurse_client, written):
    full = page(nurse_client, written, kind="full_record")
    assert "Full record, for the clinic" in full
    assert "Likely viral. Watch for dengue." in full
    assert "Diabetes (father)" in full


def test_the_clinic_chooses_what_the_patients_copy_shows(doctor_client, nurse_client, written):
    settings = doctor_client.get_json("/clinic/printing").data
    parts = {p["part"]: (p["shown"], p["default"]) for p in settings["patient_copy"]}
    assert parts["notes"] == (False, False)
    assert parts["family_history"] == (False, False)
    assert parts["medicines"] == (True, True)

    change = {
        "header_lines": ["12 Station Road, Rampur", "  ", " Phone 98765 43210 "],
        "footer": "Bring this slip to your next visit.",
        "patient_copy": {"notes": True, "section_notes": False, "test_results": False},
    }
    assert nurse_client.put_json("/clinic/printing", change).status_code == 403
    saved = doctor_client.put_json("/clinic/printing", change)
    assert saved.status_code == 200, saved.data
    # Blank lines are dropped and spaces trimmed.
    assert saved.data["header_lines"] == ["12 Station Road, Rampur", "Phone 98765 43210"]

    copy = page(nurse_client, written)
    assert "Likely viral" in copy
    assert "Throat congested" not in copy
    assert "Hb 11.2" not in copy
    assert "12 Station Road, Rampur<br>Phone 98765 43210" in copy
    assert "Bring this slip to your next visit." in copy
    # The full record still has everything.
    assert "Throat congested" in page(nurse_client, written, kind="full_record")

    unknown = doctor_client.put_json("/clinic/printing", {**change, "patient_copy": {"bill": True}})
    assert unknown.status_code == 422


def test_a_field_marked_off_the_patients_copy_is_left_out(
    doctor_client, nurse_client, patient, clinic
):
    clinic.settings = {
        "extra_fields": {
            "visit": [
                {"key": "weight", "label": "Weight", "type": "number"},
                {"key": "referred_by", "label": "Referred by", "on_patient_copy": False},
            ]
        }
    }
    clinic.save()
    visit = start(doctor_client, nurse_client, patient)
    save(doctor_client, visit, extra={"weight": 60, "referred_by": "Dr. Mehta"})
    assert "Weight</span> 60" in page(nurse_client, visit)
    assert "Dr. Mehta" not in page(nurse_client, visit)
    assert "Referred by</span> Dr. Mehta" in page(nurse_client, visit, kind="full_record")


def test_the_doctors_details_are_printed_and_the_registration_number_is_their_choice(
    doctor_client, nurse_client, written
):
    assert nurse_client.get_json("/auth/me/print-details").status_code == 403
    details = doctor_client.get_json("/auth/me/print-details").data
    assert details["name_on_prints"] == "Dr. doctor"
    assert details["print_registration"] is True

    saved = doctor_client.put_json(
        "/auth/me/print-details",
        {
            "print_name": " Dr.  R. K.  Jain ",
            "qualifications": "MBBS, MD (Medicine)",
            "registration_number": "RMC 12345",
            "print_registration": True,
        },
    ).data
    assert saved["name_on_prints"] == "Dr. R. K. Jain"
    copy = page(nurse_client, written)
    assert "Dr. R. K. Jain" in copy
    assert "MBBS, MD (Medicine)" in copy
    assert "Reg. no. RMC 12345" in copy

    doctor_client.put_json(
        "/auth/me/print-details",
        {**saved, "print_registration": False},
    )
    assert "RMC 12345" not in page(nurse_client, written)


def test_earlier_finished_visits_are_added_when_asked_newest_first(
    travel, doctor_client, nurse_client, patient
):
    visits = []
    for day, symptom in ((20, "Cough"), (22, "Rash"), (26, "Fever")):
        travel(datetime(2026, 10, day, 10, 0, tzinfo=IST))
        visit = start(doctor_client, nurse_client, patient)
        save(doctor_client, visit, symptoms=[row(symptom)])
        doctor_client.post_json(f"/visits/{visit['id']}/finish")
        visits.append(visit)
    first, second, third = visits

    assert "Earlier visits" not in page(nurse_client, third)
    last = page(nurse_client, third, earlier="last")
    assert "22 Oct 2026" in last and "Rash" in last
    assert "Cough" not in last
    every = page(nurse_client, third, earlier="all")
    assert every.index("Rash") < every.index("Cough")
    # Only visits before the one printed.
    assert "Fever" not in page(nurse_client, second, earlier="all")
    assert "Cough" in page(nurse_client, second, earlier="last_3")


def test_the_receipt_lists_the_bill_for_staff_who_see_the_cost(
    doctor_client, nurse_client, patient, clinic
):
    clinic.settings = {"billing": {"consultation_fee": "200"}}
    clinic.save()
    syrup = Drug.objects.create(clinic=clinic, name="Paracetamol syrup", price=45)
    visit = start(doctor_client, nurse_client, patient)
    save(doctor_client, visit, medicines=[row("Paracetamol syrup", drug_id=syrup.pk)])
    doctor_client.post_json(f"/visits/{visit['id']}/finish")

    receipt = page(nurse_client, visit, prescription="false", receipt="true")
    assert "Receipt" in receipt
    assert "Consultation" in receipt and "₹200" in receipt and "₹245" in receipt
    assert "Not paid yet" in receipt
    assert "Medicines" not in receipt

    doctor_client.put_json(f"/billing/visits/{visit['id']}/total", {"amount": "1200"})
    doctor_client.put_json(f"/billing/visits/{visit['id']}/collected", {"collected": True})
    receipt = page(nurse_client, visit, receipt="true")
    assert 'Adjustment</td><td class="amount">₹955' in receipt
    assert "₹1,200" in receipt
    assert "Paid on 26 Oct 2026" in receipt
    # With the prescription first.
    assert receipt.index("Medicines") < receipt.index("Receipt</h2>")

    clinic.settings = {"billing": {"nurses_see_cost": False}}
    clinic.save()
    hidden = nurse_client.get(f"/api/printing/visits/{visit['id']}?receipt=true&output=html")
    assert hidden.status_code == 403
    nothing = doctor_client.get(
        f"/api/printing/visits/{visit['id']}?prescription=false&output=html"
    )
    assert nothing.status_code == 422


def test_the_pdf_opens_in_the_browser_or_downloads(nurse_client, written):
    response = nurse_client.get(f"/api/printing/visits/{written['id']}")
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response.content.startswith(b"%PDF-")
    assert response["Content-Disposition"] == 'inline; filename="P-00001 2026-10-26.pdf"'
    assert response["Cache-Control"] == "no-store"
    download = nurse_client.get(f"/api/printing/visits/{written['id']}?download=true")
    assert download["Content-Disposition"].startswith("attachment;")


def test_an_unfinished_visit_says_so_and_other_clinics_cant_print_it(
    doctor_client, nurse_client, patient, db
):
    visit = start(doctor_client, nurse_client, patient)
    assert "This visit isn't finished yet" in page(nurse_client, visit)
    assert "Nothing was written." in page(nurse_client, visit)

    other = ApiClient()
    other.force_login(make_user(make_clinic("other", "Other"), "other-doctor", Role.DOCTOR))
    assert other.get(f"/api/printing/visits/{visit['id']}?output=html").status_code == 404
    assert ApiClient().get(f"/api/printing/visits/{visit['id']}").status_code == 401


def test_text_typed_into_a_visit_is_printed_as_text(doctor_client, nurse_client, patient):
    visit = start(doctor_client, nurse_client, patient)
    save(doctor_client, visit, notes='<img src="http://example.com/x.png"> & more')
    full = page(nurse_client, visit, kind="full_record")
    assert "&lt;img src=&quot;http://example.com/x.png&quot;&gt; &amp; more" in full
    assert '<img src="http' not in full


def test_the_doctors_choice_of_a_copy_is_kept_and_shown_to_the_nurses(
    doctor_client, nurse_client, patient
):
    visit = start(doctor_client, nurse_client, patient)
    save(doctor_client, visit, precautions=[row("Rest")])
    finished = doctor_client.post_json(
        f"/visits/{visit['id']}/finish", {"handoff": "nurses", "patient_copy": "last_3"}
    ).data
    assert finished["patient_copy"] == "last_3"
    [listed] = nurse_client.get_json("/handoffs").data
    assert listed["patient_copy"] == "last_3"

    # Reopening clears it: finishing again chooses again.
    reopened = doctor_client.post_json(f"/visits/{visit['id']}/reopen").data
    assert reopened["patient_copy"] == ""
    bad = doctor_client.post_json(f"/visits/{visit['id']}/finish", {"patient_copy": "some"})
    assert bad.status_code == 422
    again = doctor_client.post_json(f"/visits/{visit['id']}/finish", {"patient_copy": "none"})
    assert again.data["patient_copy"] == "none"
