"""One device edits a section at a time, and others can ask for it (D-0016)."""

from datetime import timedelta

import pytest
import redis

from accounts.models import Role
from conftest import OPD_MORNING, ApiClient, make_clinic, make_patient, make_user
from live import events
from live.editing import ASKED_IDLE_SECONDS, HOLD_SECONDS

PHONE = "nurse-phone-1"
LAPTOP = "doctor-laptop"
TABLET = "doctor-tablet"


@pytest.fixture
def at(travel):
    """Seconds after the start of the test."""

    def go(seconds: float):
        travel(OPD_MORNING + timedelta(seconds=seconds))

    go(0)
    return go


@pytest.fixture
def writing_nurse(doctor_client):
    """Nurses may write in a visit in this clinic."""
    saved = doctor_client.put_json("/clinic/permissions", {"permissions": {"write_visit": "nurse"}})
    assert saved.status_code == 200


@pytest.fixture
def visit(at, doctor_client, nurse_client, clinic) -> dict:
    patient = make_patient(clinic, 1)
    token_id = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data["id"]
    return doctor_client.post_json("/visits", {"token_id": token_id}).data


class Screen:
    """One open visit screen: a logged-in client and its device ID."""

    def __init__(self, client: ApiClient, visit: dict, device: str):
        self.client, self.device = client, device
        self.url = f"/editing/visits/{visit['id']}"

    def _claims(self, response) -> dict:
        assert response.status_code == 200, response.data
        return {c["section"]: c for c in response.data["claims"]}

    def type_in(self, section: str) -> dict:
        body = {"device": self.device}
        return self._claims(self.client.put_json(f"{self.url}/{section}", body))

    def ask(self, section: str) -> dict:
        body = {"device": self.device}
        return self._claims(self.client.post_json(f"{self.url}/{section}/ask", body))

    def pass_over(self, section: str) -> dict:
        body = {"device": self.device}
        return self._claims(self.client.post_json(f"{self.url}/{section}/pass", body))

    def keep(self, section: str) -> dict:
        body = {"device": self.device}
        return self._claims(self.client.post_json(f"{self.url}/{section}/keep", body))

    def look(self) -> dict:
        return self._claims(self.client.get_json(self.url))

    def leave(self) -> dict:
        response = self.client.delete_json(f"{self.url}?device={self.device}")
        return self._claims(response)


@pytest.fixture
def laptop(doctor_client, visit) -> Screen:
    return Screen(doctor_client, visit, LAPTOP)


@pytest.fixture
def phone(writing_nurse, nurse_client, visit) -> Screen:
    return Screen(nurse_client, visit, PHONE)


def test_the_first_to_type_has_the_section_and_others_see_who(laptop, phone, doctor):
    claims = laptop.type_in("medicines")
    assert claims["medicines"]["device"] == LAPTOP
    assert claims["medicines"]["name"] == doctor.display_name
    assert claims["medicines"]["asked_by"] is None

    seen = phone.look()["medicines"]
    assert seen["device"] == LAPTOP
    assert seen["expires_in"] == HOLD_SECONDS


def test_someone_else_typing_doesnt_take_it(laptop, phone):
    laptop.type_in("medicines")
    claims = phone.type_in("medicines")
    assert claims["medicines"]["device"] == LAPTOP


def test_different_sections_are_held_at_once(laptop, phone):
    laptop.type_in("medicines")
    claims = phone.type_in("details")
    assert claims["medicines"]["device"] == LAPTOP
    assert claims["details"]["device"] == PHONE


def test_one_device_can_hold_several_sections(laptop):
    laptop.type_in("symptoms")
    claims = laptop.type_in("medicines")
    assert set(claims) == {"symptoms", "medicines"}


def test_two_devices_of_one_person_are_two_editors(doctor_client, visit, laptop):
    tablet = Screen(doctor_client, visit, TABLET)
    laptop.type_in("notes")
    assert tablet.type_in("notes")["notes"]["device"] == LAPTOP


def test_a_claim_lapses_when_typing_stops(laptop, phone, at):
    laptop.type_in("medicines")
    at(HOLD_SECONDS - 1)
    assert "medicines" in phone.look()
    at(HOLD_SECONDS)
    assert "medicines" not in phone.look()
    assert phone.type_in("medicines")["medicines"]["device"] == PHONE


def test_typing_keeps_a_claim_going(laptop, phone, at):
    laptop.type_in("medicines")
    at(HOLD_SECONDS - 1)
    laptop.type_in("medicines")
    at(HOLD_SECONDS + 5)
    assert phone.look()["medicines"]["device"] == LAPTOP


def test_asking_passes_over_when_the_editor_agrees(laptop, phone):
    laptop.type_in("medicines")
    claims = phone.ask("medicines")
    assert claims["medicines"]["device"] == LAPTOP
    assert claims["medicines"]["asked_by"]["device"] == PHONE

    # The editor's screen shows who is asking.
    assert laptop.look()["medicines"]["asked_by"]["device"] == PHONE
    claims = laptop.pass_over("medicines")
    assert claims["medicines"]["device"] == PHONE
    assert claims["medicines"]["asked_by"] is None


def test_asking_passes_over_when_the_editor_stops_typing(laptop, phone, at):
    laptop.type_in("medicines")
    phone.ask("medicines")
    at(ASKED_IDLE_SECONDS - 1)
    assert phone.look()["medicines"]["asked_by"]["passes_in"] == 1
    # Too soon: the editor might still be typing.
    assert phone.type_in("medicines")["medicines"]["device"] == LAPTOP
    at(ASKED_IDLE_SECONDS)
    assert phone.type_in("medicines")["medicines"]["device"] == PHONE


def test_typing_on_holds_on_to_a_section_someone_asked_for(laptop, phone, at):
    laptop.type_in("medicines")
    phone.ask("medicines")
    at(ASKED_IDLE_SECONDS - 1)
    laptop.type_in("medicines")
    at(ASKED_IDLE_SECONDS + 1)
    assert phone.type_in("medicines")["medicines"]["device"] == LAPTOP


def test_only_the_one_who_asked_gets_it_when_the_editor_stops(
    laptop, phone, doctor_client, visit, at
):
    tablet = Screen(doctor_client, visit, TABLET)
    laptop.type_in("medicines")
    phone.ask("medicines")
    at(ASKED_IDLE_SECONDS)
    assert tablet.type_in("medicines")["medicines"]["device"] == LAPTOP
    assert phone.type_in("medicines")["medicines"]["device"] == PHONE


def test_the_editor_can_keep_it_and_they_can_ask_again(laptop, phone, at):
    laptop.type_in("medicines")
    phone.ask("medicines")
    at(ASKED_IDLE_SECONDS - 1)
    claims = laptop.keep("medicines")
    assert claims["medicines"]["device"] == LAPTOP
    assert claims["medicines"]["asked_by"] is None
    # Keeping counts as still being there: the section isn't about to lapse.
    at(HOLD_SECONDS)
    assert phone.look()["medicines"]["device"] == LAPTOP
    assert phone.ask("medicines")["medicines"]["asked_by"]["device"] == PHONE


def test_the_first_to_ask_stays_first(laptop, phone, doctor_client, visit):
    tablet = Screen(doctor_client, visit, TABLET)
    laptop.type_in("medicines")
    phone.ask("medicines")
    assert tablet.ask("medicines")["medicines"]["asked_by"]["device"] == PHONE


def test_asking_for_a_free_section_gets_it(phone):
    assert phone.ask("notes")["notes"]["device"] == PHONE


def test_only_the_editor_answers(laptop, phone, doctor_client, visit):
    tablet = Screen(doctor_client, visit, TABLET)
    laptop.type_in("medicines")
    phone.ask("medicines")
    # Another device of the same person isn't the one typing.
    assert tablet.pass_over("medicines")["medicines"]["device"] == LAPTOP
    assert phone.pass_over("medicines")["medicines"]["device"] == LAPTOP
    assert phone.keep("medicines")["medicines"]["asked_by"]["device"] == PHONE


def test_a_device_id_alone_doesnt_make_someone_the_editor(
    laptop, writing_nurse, nurse_client, visit
):
    laptop.type_in("medicines")
    pretending = Screen(nurse_client, visit, LAPTOP)
    assert pretending.leave()["medicines"]["device"] == LAPTOP
    assert pretending.type_in("medicines")["medicines"]["name"] != "Nurse"


def test_leaving_frees_what_a_device_held(laptop, phone):
    laptop.type_in("medicines")
    laptop.type_in("notes")
    assert laptop.leave() == {}
    assert phone.look() == {}


def test_leaving_passes_a_section_to_whoever_asked(laptop, phone):
    laptop.type_in("medicines")
    phone.ask("medicines")
    assert laptop.leave()["medicines"]["device"] == PHONE


def test_leaving_forgets_what_a_device_asked_for(laptop, phone):
    laptop.type_in("medicines")
    phone.ask("medicines")
    assert phone.leave()["medicines"]["asked_by"] is None


def test_finishing_a_visit_ends_all_claims(
    laptop, phone, doctor_client, visit, django_capture_on_commit_callbacks
):
    laptop.type_in("medicines")
    with django_capture_on_commit_callbacks(execute=True):
        finished = doctor_client.post_json(f"/visits/{visit['id']}/finish", {"handoff": "patient"})
    assert finished.status_code == 200
    assert phone.look() == {}


def test_a_finished_visit_cant_be_claimed(laptop, doctor_client, visit):
    doctor_client.post_json(f"/visits/{visit['id']}/finish", {"handoff": "patient"})
    response = doctor_client.put_json(f"/editing/visits/{visit['id']}/notes", {"device": LAPTOP})
    assert response.status_code == 409


def test_who_may_write_decides_who_may_claim(nurse_client, visit):
    """Nurses can't write in a visit by default."""
    url = f"/editing/visits/{visit['id']}"
    assert nurse_client.put_json(f"{url}/notes", {"device": PHONE}).status_code == 403
    assert nurse_client.post_json(f"{url}/notes/ask", {"device": PHONE}).status_code == 403
    # Seeing who is editing is fine.
    assert nurse_client.get_json(url).status_code == 200


def test_anothers_clinics_visit_isnt_visible(visit, db):
    other = make_clinic("other", "Other Clinic")
    client = ApiClient()
    client.force_login(make_user(other, "other-doctor", Role.DOCTOR))
    url = f"/editing/visits/{visit['id']}"
    assert client.get_json(url).status_code == 404
    assert client.put_json(f"{url}/notes", {"device": PHONE}).status_code == 404


def test_login_is_needed(anon, visit):
    assert anon.get_json(f"/editing/visits/{visit['id']}").status_code == 401


def test_an_unknown_section_is_refused(doctor_client, visit):
    response = doctor_client.put_json(f"/editing/visits/{visit['id']}/nope", {"device": LAPTOP})
    assert response.status_code == 422


def test_without_redis_nothing_is_locked(doctor_client, visit, monkeypatch):
    away = redis.Redis.from_url("redis://localhost:1/0", socket_connect_timeout=0.25)
    monkeypatch.setattr(events, "client", lambda: away)
    url = f"/editing/visits/{visit['id']}"
    for response in (
        doctor_client.get_json(url),
        doctor_client.put_json(f"{url}/notes", {"device": LAPTOP}),
    ):
        assert response.status_code == 200
        assert response.data == {"available": False, "claims": []}


def test_a_claim_doesnt_stop_a_save(laptop, phone, doctor_client, nurse_client, visit):
    """A courtesy, not a guarantee: the version check is what protects the record."""
    laptop.type_in("notes")
    saved = nurse_client.put_json(
        f"/visits/{visit['id']}", {"version": visit["version"], "notes": "From the nurse"}
    )
    assert saved.status_code == 200
    stale = doctor_client.put_json(
        f"/visits/{visit['id']}", {"version": visit["version"], "notes": "From the doctor"}
    )
    assert stale.status_code == 409


@pytest.fixture
def editing_events(heard, clinic, visit, django_capture_on_commit_callbacks):
    def run(action):
        heard.read()
        with django_capture_on_commit_callbacks(execute=True):
            action()
        return heard.read()

    return run


def test_other_screens_hear_who_has_a_section_but_not_every_keystroke(
    laptop, phone, visit, at, editing_events
):
    changed = [("staff", {"type": "editing", "visit_id": visit["id"]})]
    assert editing_events(lambda: laptop.type_in("medicines")) == changed
    # Renewing changes nothing another screen shows.
    at(5)
    assert editing_events(lambda: laptop.type_in("medicines")) == []
    assert editing_events(lambda: phone.type_in("medicines")) == []
    assert editing_events(lambda: phone.ask("medicines")) == changed
    assert editing_events(lambda: laptop.keep("medicines")) == changed
    assert editing_events(lambda: phone.ask("medicines")) == changed
    assert editing_events(lambda: laptop.pass_over("medicines")) == changed
    assert editing_events(lambda: phone.leave()) == changed
    assert editing_events(lambda: phone.look()) == []
