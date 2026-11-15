"""Which writes tell which screens (D-0016). Heard from Redis, as a stream would hear them."""

import uuid

import pytest
import redis

from conftest import intake, make_patient
from live import events

pytestmark = pytest.mark.usefixtures("opd_time")

QUEUE = ("queue", {"type": "queue"})
HANDOFFS = ("staff", {"type": "handoffs"})
PATIENT = ("staff", {"type": "patient"})
SETTINGS = ("staff", {"type": "settings"})


@pytest.fixture
def after_commit(django_capture_on_commit_callbacks, heard):
    """Runs a write as a real request would: what it publishes goes out when it commits."""

    def run(write):
        heard.read()  # What earlier steps published isn't the question.
        with django_capture_on_commit_callbacks(execute=True):
            response = write()
        assert response.status_code < 300, response.data
        return heard.read()

    return run


@pytest.fixture
def patient(clinic):
    return make_patient(clinic, 1)


@pytest.fixture
def token_id(nurse_client, patient) -> int:
    return nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data["id"]


@pytest.fixture
def visit(doctor_client, token_id) -> dict:
    return doctor_client.post_json("/visits", {"token_id": token_id}).data


def visit_event(visit: dict, version=None):
    return ("staff", {"type": "visit", "id": visit["id"], "version": version})


def row(name: str, **more) -> dict:
    return {"uid": str(uuid.uuid4()), "name": name, **more}


def test_a_patient_joining_by_qr_moves_the_queue(anon, clinic, after_commit, doctor_client):
    code = doctor_client.get_json("/queue/today").data["join_code"]
    heard = after_commit(
        lambda: anon.post_json(
            f"/public/clinics/{clinic.slug}/join",
            {"code": code, "language": "en", "device_key": "phone-1", **intake()},
        )
    )
    assert heard == [QUEUE]


def test_joining_again_with_the_same_name_changes_nothing(
    anon, clinic, after_commit, doctor_client
):
    code = doctor_client.get_json("/queue/today").data["join_code"]
    body = {"code": code, "language": "en", "device_key": "phone-1", **intake()}
    anon.post_json(f"/public/clinics/{clinic.slug}/join", body)
    assert after_commit(lambda: anon.post_json(f"/public/clinics/{clinic.slug}/join", body)) == []


def test_queue_changes_move_the_queue(doctor_client, nurse_client, patient, after_commit):
    made = []

    def add():
        response = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk})
        made.append(response.data["id"])
        return response

    assert after_commit(add) == [QUEUE]
    assert after_commit(lambda: doctor_client.post_json(f"/queue/tokens/{made[0]}/call")) == [QUEUE]
    assert after_commit(lambda: nurse_client.put_json("/queue/joining", {"mode": "closed"})) == [
        QUEUE
    ]


def test_matching_a_token_moves_the_queue(nurse_client, clinic, after_commit):
    # Numbered well past the IDs the clinic gives out itself.
    patient = make_patient(clinic, 500)

    def add():
        return nurse_client.post_json("/queue/tokens", {"intake": intake(name="New Person")})

    first = add().data["id"]
    second = add().data["id"]
    assert after_commit(
        lambda: nurse_client.post_json(f"/queue/tokens/{first}/link", {"patient_id": patient.pk})
    ) == [QUEUE]
    assert after_commit(lambda: nurse_client.post_json(f"/queue/tokens/{second}/new-patient")) == [
        QUEUE
    ]


def test_starting_a_visit_moves_the_queue(doctor_client, token_id, after_commit):
    assert after_commit(lambda: doctor_client.post_json("/visits", {"token_id": token_id})) == [
        QUEUE
    ]


def test_saving_a_visit_tells_its_new_version(doctor_client, visit, after_commit):
    heard = after_commit(
        lambda: doctor_client.put_json(
            f"/visits/{visit['id']}", {"version": visit["version"], "notes": "Fever"}
        )
    )
    # The Tasks screen has nothing to refetch: nothing of this visit is on it.
    assert heard == [visit_event(visit, visit["version"] + 1)]


def test_saving_a_visit_on_the_tasks_screen_tells_the_tasks_screen(
    doctor_client, nurse_client, visit, after_commit
):
    doctor_client.post_json(
        "/handoffs", {"visit_id": visit["id"], "section": "medicines", "to_user_id": None}
    )
    heard = after_commit(
        lambda: doctor_client.put_json(
            f"/visits/{visit['id']}", {"version": visit["version"], "notes": "Fever"}
        )
    )
    assert visit_event(visit, visit["version"] + 1) in heard
    assert HANDOFFS in heard


def test_a_refused_save_tells_nobody(doctor_client, visit, after_commit, heard):
    with_old_version = {"version": visit["version"] + 5, "notes": "Fever"}
    response = doctor_client.put_json(f"/visits/{visit['id']}", with_old_version)
    assert response.status_code == 409
    assert heard.read() == []


def test_finishing_and_reopening_tell_every_screen(doctor_client, visit, after_commit):
    url = f"/visits/{visit['id']}"
    finished = after_commit(lambda: doctor_client.post_json(f"{url}/finish", {"handoff": "nurses"}))
    reopened = after_commit(lambda: doctor_client.post_json(f"{url}/reopen"))
    for heard in (finished, reopened):
        assert len(heard) == 3
        assert QUEUE in heard and HANDOFFS in heard and visit_event(visit) in heard


def test_discarding_a_visit_tells_the_queue_and_the_visit(doctor_client, visit, after_commit):
    heard = after_commit(lambda: doctor_client.delete_json(f"/visits/{visit['id']}"))
    assert QUEUE in heard
    assert visit_event(visit) in heard


def test_a_test_result_and_a_task_tell_the_visit(doctor_client, nurse_client, visit, after_commit):
    url = f"/visits/{visit['id']}"
    test, medicine = row("CBC"), row("Zinc")
    saved = doctor_client.put_json(
        url, {"version": visit["version"], "tests": [test], "medicines": [medicine]}
    )
    assert saved.status_code == 200, saved.data
    heard = after_commit(
        lambda: doctor_client.put_json(f"{url}/tests/{test['uid']}/result", {"text": "Normal"})
    )
    assert heard == [visit_event(visit)]
    heard = after_commit(
        lambda: nurse_client.put_json(f"{url}/tasks/{medicine['uid']}", {"done": True})
    )
    assert visit_event(visit) in heard
    assert HANDOFFS in heard


def test_a_bill_change_tells_the_visit_and_the_tasks_screen(doctor_client, visit, after_commit):
    url = f"/billing/visits/{visit['id']}"
    for write in (
        lambda: doctor_client.put_json(f"{url}/total", {"amount": "300.00"}),
        lambda: doctor_client.put_json(f"{url}/lock", {"locked": True}),
        lambda: doctor_client.put_json(f"{url}/collected", {"collected": True}),
    ):
        heard = after_commit(write)
        assert visit_event(visit) in heard
        assert HANDOFFS in heard


def test_passing_on_and_marking_done_tell_the_tasks_screen(
    doctor_client, nurse_client, visit, after_commit
):
    handoff = {}

    def passing():
        response = doctor_client.post_json(
            "/handoffs", {"visit_id": visit["id"], "section": "notes", "to_user_id": None}
        )
        handoff.update(response.data)
        return response

    heard = after_commit(passing)
    assert visit_event(visit) in heard and HANDOFFS in heard
    # A section passed on says nothing to the patient's status page.
    assert QUEUE not in heard
    heard = after_commit(
        lambda: nurse_client.put_json(f"/handoffs/{handoff['id']}/done", {"done": True})
    )
    assert visit_event(visit) in heard and HANDOFFS in heard
    assert QUEUE not in heard


def test_the_nurses_finishing_a_patient_tells_the_status_page(
    doctor_client, nurse_client, visit, after_commit
):
    doctor_client.post_json(f"/visits/{visit['id']}/finish", {"handoff": "nurses"})
    handoff = nurse_client.get_json("/handoffs").data[0]
    heard = after_commit(
        lambda: nurse_client.put_json(f"/handoffs/{handoff['id']}/done", {"done": True})
    )
    assert QUEUE in heard


def test_a_patients_details_and_history_tell_everything_showing_a_patient(
    doctor_client, patient, after_commit
):
    url = f"/patients/{patient.pk}"
    details = {
        "name": "Asha V",
        "date_of_birth": "1990-05-14",
        "dob_approximate": False,
        "gender": "female",
        "place": "Rampur",
        "phone": "9876543210",
    }
    assert after_commit(lambda: doctor_client.put_json(url, details)) == [PATIENT]
    assert after_commit(
        lambda: doctor_client.put_json(f"{url}/extra", {"extra": {"blood_group": "A+"}})
    ) == [PATIENT]
    made = {}

    def add_condition():
        response = doctor_client.post_json(f"{url}/conditions", {"label": "Asthma"})
        made["condition"] = response.data["id"]
        return response

    def add_family():
        response = doctor_client.post_json(
            f"{url}/family-history", {"condition": "Diabetes", "relation": "father"}
        )
        made["family"] = response.data["id"]
        return response

    assert after_commit(add_condition) == [PATIENT]
    assert after_commit(
        lambda: doctor_client.put_json(
            f"{url}/conditions/{made['condition']}", {"note": "Mild", "ended_on": None}
        )
    ) == [PATIENT]
    assert after_commit(
        lambda: doctor_client.delete_json(f"{url}/conditions/{made['condition']}")
    ) == [PATIENT]
    assert after_commit(add_family) == [PATIENT]
    assert after_commit(
        lambda: doctor_client.delete_json(f"{url}/family-history/{made['family']}")
    ) == [PATIENT]


def test_clinic_settings_tell_every_screen(doctor_client, after_commit):
    permissions = {"permissions": {"write_visit": "nurse"}}
    assert after_commit(lambda: doctor_client.put_json("/clinic/permissions", permissions)) == [
        SETTINGS
    ]
    billing = {"nurses_see_cost": False, "consultation_fee": None}
    assert after_commit(lambda: doctor_client.put_json("/clinic/billing", billing)) == [SETTINGS]
    printing = {"header_lines": [], "footer": "", "patient_copy": {}}
    assert after_commit(lambda: doctor_client.put_json("/clinic/printing", printing)) == [SETTINGS]


def test_no_event_says_anything_about_a_patient(
    doctor_client, nurse_client, patient, visit, after_commit
):
    """An event names what changed, never what it changed to."""
    heard = after_commit(
        lambda: doctor_client.put_json(
            f"/visits/{visit['id']}",
            {
                "version": visit["version"],
                "notes": "A very private note",
                "medicines": [row("Zinc")],
            },
        )
    )
    heard += after_commit(
        lambda: doctor_client.post_json(f"/visits/{visit['id']}/finish", {"handoff": "nurses"})
    )
    text = str(heard)
    for private in ("private", "Zinc", patient.name, patient.clinic_patient_id, patient.phone):
        assert private not in text


def test_events_wait_for_the_commit(doctor_client, visit, heard):
    """Published too early, a screen would refetch and find the old copy."""
    heard.read()
    response = doctor_client.put_json(
        f"/visits/{visit['id']}", {"version": visit["version"], "notes": "Fever"}
    )
    assert response.status_code == 200
    # The test's transaction hasn't committed, so nothing has gone out.
    assert heard.read() == []


def test_without_redis_a_write_still_works(
    doctor_client, visit, monkeypatch, django_capture_on_commit_callbacks
):
    away = redis.Redis.from_url("redis://localhost:1/0", socket_connect_timeout=0.25)
    monkeypatch.setattr(events, "client", lambda: away)
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        response = doctor_client.put_json(
            f"/visits/{visit['id']}", {"version": visit["version"], "notes": "Fever"}
        )
    assert response.status_code == 200
    assert callbacks  # It did try to publish.
