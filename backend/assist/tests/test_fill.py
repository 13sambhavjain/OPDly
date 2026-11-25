"""Fill from text (requirements §10) and the extraction service's side of a job (D-0017)."""

from datetime import timedelta

import pytest

from accounts.models import Role
from catalogue.models import LabTest
from conftest import OPD_MORNING, ApiClient, Cloud, make_clinic, make_patient, make_user
from medicines.models import Drug

pytestmark = pytest.mark.usefixtures("opd_time")

TEXT = "fever 3 days, paracetamol twice a day, advise CBC"
SUGGESTED = [
    {
        "section": "symptoms",
        "values": {"name": "Fever", "duration": "3 days"},
        "source": "fever 3 days",
    },
    {
        "section": "medicines",
        "values": {"name": "paracetamol 500 mg tablet", "frequency": "Twice a day"},
    },
    {"section": "medicines", "values": {"name": "Azithral 500"}},
    {"section": "tests", "values": {"name": "CBC"}},
]


@pytest.fixture
def visit(nurse_client, doctor_client, clinic) -> dict:
    patient = make_patient(clinic, 1)
    token = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data
    return doctor_client.post_json("/visits", {"token_id": token["id"]}).data


@pytest.fixture
def lists(clinic):
    Drug.objects.create(clinic=clinic, name="Paracetamol 500 mg tablet", ingredients=[])
    Drug.objects.create(clinic=clinic, name="Old medicine", ingredients=[], is_active=False)
    LabTest.objects.create(clinic=clinic, name="CBC")


@pytest.fixture
def fill(cloud, committed, doctor_client, visit):
    def ask(text: str = TEXT, client=doctor_client):
        body = {"visit_id": visit["id"], "text": text}
        return committed(lambda: client.post_json("/assist/fill", body))

    return ask


@pytest.fixture
def job(fill, cloud) -> dict:
    """A fill-from-text job the service has taken."""
    asked = fill()
    assert asked.status_code == 201, asked.data
    cloud.queued()
    cloud.service.get_json(f"/assist/service/jobs/{asked.data['id']}")
    return asked.data


def test_asking_queues_a_job_by_its_id_alone(fill, cloud):
    asked = fill()
    assert asked.status_code == 201
    assert asked.data["status"] == "queued" and asked.data["suggestions"] == []
    # The text itself never waits in the queue.
    assert cloud.queued() == [{"job_id": asked.data["id"]}]


def test_the_service_is_given_the_text_and_the_clinics_lists_and_no_patient(
    fill, cloud, lists, doctor_client
):
    asked = fill().data
    given = cloud.service.get_json(f"/assist/service/jobs/{asked['id']}")
    assert given.status_code == 200
    assert given.data["kind"] == "text" and given.data["text"] == TEXT
    assert given.data["file"] is None
    # Medicines that are switched off aren't offered.
    assert given.data["hints"]["medicines"] == ["Paracetamol 500 mg tablet"]
    assert given.data["hints"]["tests"] == ["CBC"]
    assert "Asha" not in str(given.data)
    assert doctor_client.get_json(f"/assist/jobs/{asked['id']}").data["status"] == "running"


def test_suggestions_come_back_linked_to_the_clinics_lists_by_name(
    job, cloud, lists, doctor_client
):
    assert cloud.answer(job["id"], SUGGESTED).status_code == 204
    done = doctor_client.get_json(f"/assist/jobs/{job['id']}").data
    assert (done["status"], done["provider"]) == ("done", "test")
    drug = Drug.objects.get(name="Paracetamol 500 mg tablet")
    test = LabTest.objects.get(name="CBC")
    assert [(s["id"], s["section"], s["list_id"]) for s in done["suggestions"]] == [
        (0, "symptoms", None),
        (1, "medicines", drug.pk),
        (2, "medicines", None),
        (3, "tests", test.pk),
    ]
    assert done["suggestions"][0]["source"] == "fever 3 days"
    # Every value of the section is there, as text.
    assert list(done["suggestions"][2]["values"])[0] == "name"
    assert done["suggestions"][2]["values"] == {
        "name": "Azithral 500",
        **dict.fromkeys(("dose", "frequency", "timing", "duration", "note"), ""),
    }


def test_nothing_is_written_in_the_visit(job, cloud, doctor_client, visit):
    cloud.answer(job["id"], SUGGESTED)
    now = doctor_client.get_json(f"/visits/{visit['id']}").data
    assert now["version"] == visit["version"]
    assert now["content"]["symptoms"] == []


def test_fill_from_text_only_suggests_parts_of_a_visit(job, cloud, doctor_client):
    answer = [
        {"section": "date", "values": {"date": "2024-01-01"}},
        {"section": "results", "values": {"name": "Hb", "text": "11"}},
        {"section": "notes", "values": {"text": "Chest clear"}},
    ]
    cloud.answer(job["id"], answer)
    done = doctor_client.get_json(f"/assist/jobs/{job['id']}").data
    assert [s["section"] for s in done["suggestions"]] == ["notes"]


@pytest.mark.parametrize(
    "bad",
    [
        {"section": "diagnosis", "values": {"name": "Flu"}},
        {"section": "symptoms", "values": {"duration": "3 days"}},
        {"section": "symptoms", "values": {"name": 5}},
        {"section": "date", "values": {"date": "14/03/2024"}},
    ],
)
def test_an_answer_that_is_not_in_shape_is_refused_whole(job, cloud, doctor_client, bad):
    refused = cloud.answer(job["id"], [SUGGESTED[0], bad])
    assert refused.status_code == 422
    assert doctor_client.get_json(f"/assist/jobs/{job['id']}").data["status"] == "running"


def test_long_or_untidy_values_are_cut_to_fit(job, cloud, doctor_client):
    long = [{"section": "symptoms", "values": {"name": "  very   " + "long " * 60, "x": "y"}}]
    assert cloud.answer(job["id"], long).status_code == 204
    (suggestion,) = doctor_client.get_json(f"/assist/jobs/{job['id']}").data["suggestions"]
    assert suggestion["values"]["name"].startswith("very long long")
    assert len(suggestion["values"]["name"]) <= 100
    assert set(suggestion["values"]) == {"name", "duration"}


def test_a_job_that_could_not_be_read_says_why(job, cloud, doctor_client):
    cloud.answer(job["id"], error="This couldn't be read.")
    failed = doctor_client.get_json(f"/assist/jobs/{job['id']}").data
    assert (failed["status"], failed["error"]) == ("failed", "This couldn't be read.")


def test_a_job_is_answered_once(job, cloud):
    assert cloud.answer(job["id"], SUGGESTED).status_code == 204
    assert cloud.answer(job["id"], []).status_code == 409
    assert cloud.service.get_json(f"/assist/service/jobs/{job['id']}").status_code == 409
    assert cloud.service.get_json("/assist/service/jobs/999999").status_code == 404


def test_only_the_service_reaches_the_services_endpoints(job, anon, doctor_client, settings):
    path = f"/assist/service/jobs/{job['id']}"
    assert anon.get_json(path).status_code == 401
    assert doctor_client.get_json(path).status_code == 401
    wrong = ApiClient(headers={"Authorization": "Bearer wrong"})
    assert wrong.get_json(path).status_code == 401
    assert wrong.post_json(f"{path}/result", {"suggestions": []}).status_code == 401
    # With no token set, nobody gets in, not even with an empty one.
    settings.EXTRACTION_SERVICE_TOKEN = ""
    for token in ("", Cloud.TOKEN):
        client = ApiClient(headers={"Authorization": f"Bearer {token}"})
        assert client.get_json(path).status_code == 401


def test_who_may_fill_from_text(fill, cloud, nurse_client, doctor_client, visit):
    # Writing in a visit is the doctor's by default (D-0010).
    assert fill(client=nurse_client).status_code == 403
    assert fill(text="   ").status_code == 422
    doctor_client.put_json("/clinic/assist", {"switches": {"fill_from_text": False}})
    refused = fill()
    assert refused.status_code == 409 and "switched off" in refused.data["detail"]
    doctor_client.put_json("/clinic/assist", {"switches": {"fill_from_text": True}})
    doctor_client.post_json(f"/visits/{visit['id']}/finish", {"handoff": "patient"})
    assert fill().status_code == 409
    assert cloud.queued() == []


def test_without_a_queue_fill_from_text_is_not_offered(doctor_client, visit):
    assert doctor_client.get_json("/clinic/visit-form").data["fill_from_text"] is False
    refused = doctor_client.post_json("/assist/fill", {"visit_id": visit["id"], "text": TEXT})
    assert refused.status_code == 503


def test_a_job_nobody_answers_fails_after_a_while(fill, cloud, doctor_client, travel):
    asked = fill().data
    travel(OPD_MORNING + timedelta(minutes=2))
    assert doctor_client.get_json(f"/assist/jobs/{asked['id']}").data["status"] == "queued"
    travel(OPD_MORNING + timedelta(minutes=4))
    failed = doctor_client.get_json(f"/assist/jobs/{asked['id']}").data
    assert failed["status"] == "failed" and "didn't answer" in failed["error"]
    # An answer that turns up later is too late.
    assert cloud.answer(asked["id"], SUGGESTED).status_code == 409


def test_a_queue_that_is_away_fails_the_job_and_not_the_request(fill, cloud, doctor_client):
    cloud.sqs.delete_queue(QueueUrl=cloud.queue_url)
    asked = fill()
    assert asked.status_code == 201
    failed = doctor_client.get_json(f"/assist/jobs/{asked.data['id']}").data
    assert failed["status"] == "failed" and "can't be reached" in failed["error"]


def test_another_clinic_cannot_see_the_job_or_fill_the_visit(job, visit, cloud):
    stranger = ApiClient()
    stranger.force_login(make_user(make_clinic("other", "Other"), "stranger", Role.DOCTOR))
    assert stranger.get_json(f"/assist/jobs/{job['id']}").status_code == 404
    refused = stranger.post_json("/assist/fill", {"visit_id": visit["id"], "text": TEXT})
    assert refused.status_code == 404
    assert cloud.queued() == []


def test_a_doctor_switches_each_kind_of_help(cloud, doctor_client, nurse_client):
    switches = doctor_client.get_json("/clinic/assist").data
    assert [(s["switch"], s["on"], s["default"]) for s in switches] == [
        ("read_scans", True, True),
        ("fill_from_text", True, True),
    ]
    assert doctor_client.get_json("/clinic/visit-form").data["fill_from_text"] is True
    assert nurse_client.put_json("/clinic/assist", {"switches": {}}).status_code == 403
    changed = doctor_client.put_json("/clinic/assist", {"switches": {"fill_from_text": False}}).data
    assert [(s["switch"], s["on"]) for s in changed] == [
        ("read_scans", True),
        ("fill_from_text", False),
    ]
    assert doctor_client.get_json("/clinic/visit-form").data["fill_from_text"] is False
