"""What is read from a scan: suggestions, unverified until a doctor confirms each (D-0004)."""

import pytest
import requests

from .conftest import PHOTO

pytestmark = pytest.mark.usefixtures("opd_time")

READ = [
    {"section": "date", "values": {"date": "2024-03-14"}, "source": "Date: 14/03/2024"},
    {
        "section": "medicines",
        "values": {"name": "Amoxicillin 500 mg", "frequency": "1-1-1", "duration": "5 days"},
        "source": "2. Cap. Amoxicillin 500 mg 1-1-1 x 5 days",
    },
    {"section": "tests", "values": {"name": "CBC"}, "source": "Adv: CBC"},
]


def the_scan(client, scan: dict) -> dict:
    return next(
        s for s in client.get_json(f"/scans?patient_id={scan['patient_id']}").data
        if s["id"] == scan["id"]
    )  # fmt: skip


@pytest.fixture
def read_scan(add_scan, cloud):
    """A stored scan that the extraction service has read."""
    scan = add_scan(kind="prescription")
    (job,) = cloud.queued()
    cloud.service.get_json(f"/assist/service/jobs/{job['job_id']}")
    assert cloud.answer(job["job_id"], READ).status_code == 204
    return scan


def test_an_uploaded_scan_is_sent_for_reading_by_its_job_id_alone(add_scan, cloud, nurse_client):
    scan = add_scan()
    assert scan["reading"] == {"status": "queued", "error": "", "provider": ""}
    (message,) = cloud.queued()
    assert list(message) == ["job_id"]


def test_the_service_is_given_a_link_to_the_file_and_the_clinics_lists(
    add_scan, cloud, nurse_client
):
    scan = add_scan(kind="report")
    (job,) = cloud.queued()
    given = cloud.service.get_json(f"/assist/service/jobs/{job['job_id']}").data
    assert given["kind"] == "scan" and given["text"] == ""
    assert given["file"]["content_type"] == "image/jpeg" and given["file"]["kind"] == "report"
    assert requests.get(given["file"]["url"]).content == PHOTO
    assert "Fever" in given["hints"]["symptoms"]
    assert the_scan(nurse_client, scan)["reading"]["status"] == "running"


def test_what_is_read_shows_as_unverified(read_scan, nurse_client):
    scan = the_scan(nurse_client, read_scan)
    assert scan["reading"] == {"status": "done", "error": "", "provider": "test"}
    assert [(f["section"], f["verified"]) for f in scan["fields"]] == [
        ("date", False),
        ("medicines", False),
        ("tests", False),
    ]
    assert scan["fields"][1]["source"] == "2. Cap. Amoxicillin 500 mg 1-1-1 x 5 days"
    # Every value of the section, in the section's order, whatever order they are stored in.
    assert list(scan["fields"][1]["values"]) == [
        "name", "dose", "frequency", "timing", "duration", "note",
    ]  # fmt: skip
    # Nothing is taken from a suggestion until it is confirmed.
    assert scan["document_date"] is None


def test_only_a_doctor_confirms(read_scan, nurse_client, doctor_client):
    field = the_scan(nurse_client, read_scan)["fields"][1]
    path = f"/scans/{read_scan['id']}/fields/{field['id']}"
    assert nurse_client.put_json(path, {}).status_code == 403
    assert nurse_client.delete_json(path).status_code == 403
    confirmed = doctor_client.put_json(path, {}).data["fields"][1]
    assert confirmed["verified"] is True
    assert confirmed["verified_by"] == "doctor"
    assert confirmed["edited"] is False


def test_a_doctor_corrects_a_misreading_before_confirming(read_scan, doctor_client):
    field = the_scan(doctor_client, read_scan)["fields"][1]
    path = f"/scans/{read_scan['id']}/fields/{field['id']}"
    values = {**field["values"], "name": "Amoxicillin 250 mg", "made_up": "x"}
    confirmed = doctor_client.put_json(path, {"values": values}).data["fields"][1]
    assert confirmed["values"]["name"] == "Amoxicillin 250 mg"
    assert "made_up" not in confirmed["values"]
    assert (confirmed["verified"], confirmed["edited"]) == (True, True)
    refused = doctor_client.put_json(path, {"values": {"name": "  "}})
    assert refused.status_code == 422


def test_a_confirmed_date_becomes_the_documents_date(read_scan, doctor_client):
    field = the_scan(doctor_client, read_scan)["fields"][0]
    path = f"/scans/{read_scan['id']}/fields/{field['id']}"
    refused = doctor_client.put_json(path, {"values": {"date": "2031-01-01"}})
    assert refused.status_code == 422
    assert the_scan(doctor_client, read_scan)["fields"][0]["verified"] is False
    assert doctor_client.put_json(path, {}).data["document_date"] == "2024-03-14"


def test_rejecting_deletes_the_suggestion(read_scan, doctor_client):
    field = the_scan(doctor_client, read_scan)["fields"][2]
    left = doctor_client.delete_json(f"/scans/{read_scan['id']}/fields/{field['id']}").data
    assert [f["section"] for f in left["fields"]] == ["date", "medicines"]


def test_reading_again_keeps_what_was_confirmed(
    read_scan, cloud, committed, nurse_client, doctor_client
):
    medicine = the_scan(doctor_client, read_scan)["fields"][1]
    doctor_client.put_json(f"/scans/{read_scan['id']}/fields/{medicine['id']}", {})
    again = committed(lambda: nurse_client.post_json(f"/scans/{read_scan['id']}/read"))
    assert again.data["reading"]["status"] == "queued"
    (job,) = cloud.queued()
    cloud.service.get_json(f"/assist/service/jobs/{job['job_id']}")
    cloud.answer(job["job_id"], [READ[1], {"section": "tests", "values": {"name": "LFT"}}])
    fields = the_scan(nurse_client, read_scan)["fields"]
    # The confirmed medicine stays and isn't suggested twice; the rest is the new reading.
    assert [(f["section"], f["values"]["name"], f["verified"]) for f in fields] == [
        ("medicines", "Amoxicillin 500 mg", True),
        ("tests", "LFT", False),
    ]


def test_a_scan_that_cannot_be_read_is_still_saved(add_scan, cloud, nurse_client):
    scan = add_scan()
    (job,) = cloud.queued()
    cloud.service.get_json(f"/assist/service/jobs/{job['job_id']}")
    cloud.answer(job["job_id"], error="No printed text was found in this photo.")
    scan = the_scan(nurse_client, scan)
    assert scan["reading"]["status"] == "failed"
    assert scan["reading"]["error"] == "No printed text was found in this photo."
    assert scan["fields"] == []


def test_a_clinic_can_switch_reading_off(add_scan, cloud, nurse_client, doctor_client):
    doctor_client.put_json("/clinic/assist", {"switches": {"read_scans": False}})
    scan = add_scan()
    assert scan["reading"] is None
    assert cloud.queued() == []
    refused = nurse_client.post_json(f"/scans/{scan['id']}/read")
    assert refused.status_code == 409


def test_without_a_queue_scans_are_saved_and_not_read(add_scan, cloud, settings, nurse_client):
    settings.EXTRACTION_QUEUE = ""
    scan = add_scan()
    assert scan["reading"] is None
    assert nurse_client.post_json(f"/scans/{scan['id']}/read").status_code == 503
