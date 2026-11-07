"""Hand-offs: to the nurses or the patient on finishing, passing on, and tasks (requirements §6)."""

import uuid
from datetime import timedelta

import pytest

from accounts.models import Role
from catalogue.models import Procedure
from conftest import OPD_MORNING, ApiClient, make_clinic, make_patient, make_user
from medicines.models import Drug

pytestmark = pytest.mark.usefixtures("opd_time")


@pytest.fixture
def visit(doctor_client, nurse_client, clinic) -> dict:
    patient = make_patient(clinic, 1)
    token_id = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data["id"]
    return doctor_client.post_json("/visits", {"token_id": token_id}).data


@pytest.fixture
def written(doctor_client, visit, clinic) -> dict:
    """The visit with a medicine, a procedure, a precaution and a test."""
    syrup = Drug.objects.create(clinic=clinic, name="Paracetamol syrup", price=45)
    dressing = Procedure.objects.create(clinic=clinic, name="Dressing", price=100)
    row = lambda name, **more: {"uid": str(uuid.uuid4()), "name": name, **more}  # noqa: E731
    body = {
        "version": visit["version"],
        "medicines": [row("Paracetamol syrup", drug_id=syrup.pk, dose="5 ml", frequency="1-1-1")],
        "procedures": [row("Dressing", procedure_id=dressing.pk, note="Left knee")],
        "precautions": [row("Plenty of fluids")],
        "tests": [row("CBC")],
    }
    saved = doctor_client.put_json(f"/visits/{visit['id']}", body)
    assert saved.status_code == 200, saved.data
    return saved.data


@pytest.fixture
def rekha(clinic):
    return make_user(clinic, "rekha", Role.NURSE)


def finish(client, visit, **body):
    return client.post_json(f"/visits/{visit['id']}/finish", body)


def uid_of(visit, section, index=0) -> str:
    return visit["content"][section][index]["uid"]


def task(client, visit, uid, done=True):
    return client.put_json(f"/visits/{visit['id']}/tasks/{uid}", {"done": done})


def test_sent_to_the_nurses_the_patient_shows_with_tasks_and_the_bill(
    doctor_client, nurse_client, written
):
    response = finish(doctor_client, written, handoff="nurses", message="Injection first")
    assert response.status_code == 200
    assert response.data["handoff"] == "nurses"
    [handoff] = response.data["handoffs"]
    assert (handoff["to_name"], handoff["at_finish"], handoff["message"]) == (
        "The nurses",
        True,
        "Injection first",
    )

    [item] = nurse_client.get_json("/handoffs").data
    assert (item["patient_name"], item["token_number"], item["for_me"]) == ("Asha Verma", 1, False)
    # What to give, what to do, what to explain. Tests aren't the nurses' tasks.
    assert [(t["kind"], t["name"], t["how"], t["note"]) for t in item["tasks"]] == [
        ("medicine", "Paracetamol syrup", "5 ml · 1-1-1", ""),
        ("procedure", "Dressing", "", "Left knee"),
        ("precaution", "Plenty of fluids", "", ""),
    ]
    assert item["bill"]["total"] == "145.00"

    given = task(nurse_client, written, uid_of(written, "medicines"))
    assert (given.status_code, given.data["done"], given.data["done_by"]) == (200, True, "nurse")
    done = nurse_client.put_json(f"/handoffs/{item['id']}/done", {"done": True}).data
    assert (done["done"], done["done_by"]) == (True, "nurse")
    # A hand-off done today stays on the list, marked done.
    [still] = nurse_client.get_json("/handoffs").data
    assert still["done"] is True
    assert still["tasks"][0]["done"] is True


def test_sent_straight_to_the_patient_nobody_gets_a_hand_off(doctor_client, nurse_client, written):
    response = finish(doctor_client, written, handoff="patient")
    assert (response.data["handoff"], response.data["handoffs"]) == ("patient", [])
    assert nurse_client.get_json("/handoffs").data == []
    [token] = nurse_client.get_json("/queue/today").data["tokens"]
    assert (token["status"], token["handoff"]) == ("done", "patient")


def test_sent_to_one_nurse_it_is_hers_and_nobody_outside_the_clinic_can_get_it(
    doctor_client, written, rekha
):
    outsider = make_user(make_clinic("other", "Other Clinic"), "outsider", Role.NURSE)
    refused = finish(doctor_client, written, handoff="nurses", to_user_id=outsider.pk)
    assert refused.status_code == 422
    assert refused.data["detail"] == "That person isn't on the clinic's staff."
    # Nothing was written: the visit is still in progress.
    assert doctor_client.get_json(f"/visits/{written['id']}").data["status"] == "in_progress"

    finish(doctor_client, written, handoff="nurses", to_user_id=rekha.pk)
    client = ApiClient()
    client.force_login(rekha)
    [item] = client.get_json("/handoffs").data
    assert (item["for_me"], item["to_name"]) == (True, "rekha")


def test_anyone_passes_a_section_on_with_a_message(doctor_client, nurse_client, written, doctor):
    response = doctor_client.post_json(
        "/handoffs",
        {"visit_id": written["id"], "section": "procedures", "message": "  Dressing   now "},
    )
    assert response.status_code == 201
    passed = response.data
    assert (passed["section_label"], passed["message"], passed["at_finish"]) == (
        "Procedures",
        "Dressing now",
        False,
    )
    assert [t["name"] for t in passed["tasks"]] == ["Dressing"]

    # The nurse marks it while the doctor is still writing; the next save keeps the mark.
    task(nurse_client, written, uid_of(written, "procedures"))
    body = {**written["content"], "version": written["version"], "notes": "Wound clean"}
    saved = doctor_client.put_json(f"/visits/{written['id']}", body).data
    [still] = saved["handoffs"]
    assert still["tasks"][0]["done"] is True

    # A nurse asks the doctor to look at something.
    back = nurse_client.post_json(
        "/handoffs", {"visit_id": written["id"], "section": "details", "to_user_id": doctor.pk}
    )
    assert back.status_code == 201
    assert back.data["tasks"] == []
    [mine] = [h for h in doctor_client.get_json("/handoffs").data if h["for_me"]]
    assert mine["section"] == "details"
    yourself = doctor_client.post_json(
        "/handoffs", {"visit_id": written["id"], "to_user_id": doctor.pk}
    )
    assert yourself.status_code == 422


def test_only_medicines_procedures_and_precautions_are_tasks(nurse_client, written):
    assert task(nurse_client, written, uid_of(written, "tests")).status_code == 404
    assert task(nurse_client, written, str(uuid.uuid4())).status_code == 404
    undone = task(nurse_client, written, uid_of(written, "precautions"), done=False)
    assert (undone.status_code, undone.data["done"]) == (200, False)


def test_staff_to_pass_to(nurse_client, clinic, doctor, nurse, rekha):
    make_user(clinic, "gone", Role.NURSE).__class__.objects.filter(username="gone").update(
        is_active=False
    )
    staff = nurse_client.get_json("/clinic/staff").data
    assert [(s["name"], s["role"]) for s in staff] == [
        ("doctor", "doctor"),
        ("nurse", "nurse"),
        ("rekha", "nurse"),
    ]


def test_done_hand_offs_leave_the_list_the_next_day(doctor_client, nurse_client, written, travel):
    finish(doctor_client, written, handoff="nurses")
    [item] = nurse_client.get_json("/handoffs").data
    nurse_client.put_json(f"/handoffs/{item['id']}/done", {"done": True})
    travel(OPD_MORNING + timedelta(days=1))
    assert nurse_client.get_json("/handoffs").data == []


def test_a_task_changed_after_it_was_done_is_to_do_again(doctor_client, nurse_client, written):
    finish(doctor_client, written, handoff="nurses")
    procedures = doctor_client.post_json(
        "/handoffs", {"visit_id": written["id"], "section": "procedures"}
    ).data
    [at_finish] = [h for h in nurse_client.get_json("/handoffs").data if h["at_finish"]]
    medicine = uid_of(written, "medicines")
    task(nurse_client, written, medicine)
    task(nurse_client, written, uid_of(written, "precautions"))
    for handoff in (at_finish, procedures):
        nurse_client.put_json(f"/handoffs/{handoff['id']}/done", {"done": True})

    # The patient is back; the doctor reopens the visit and changes the dose.
    reopened = doctor_client.post_json(f"/visits/{written['id']}/reopen").data
    content = reopened["content"]
    content["medicines"][0]["dose"] = "7.5 ml"
    saved = doctor_client.put_json(
        f"/visits/{written['id']}", {**content, "version": reopened["version"]}
    )
    assert saved.status_code == 200

    found = {h["id"]: h for h in nurse_client.get_json("/handoffs").data}
    # The hand-off with the changed medicine is back on the list; the other stays done.
    assert (found[at_finish["id"]]["done"], found[procedures["id"]]["done"]) == (False, True)
    tasks = {t["name"]: t for t in found[at_finish["id"]]["tasks"]}
    syrup = tasks["Paracetamol syrup"]
    assert (syrup["done"], syrup["changed_after_done"], syrup["how"]) == (
        False,
        True,
        "7.5 ml · 1-1-1",
    )
    # A task whose row didn't change keeps its mark.
    assert tasks["Plenty of fluids"]["done"] is True

    ticked = task(nurse_client, written, medicine).data
    assert (ticked["done"], ticked["changed_after_done"]) == (True, False)
