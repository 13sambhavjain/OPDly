"""Scans on a patient's record (requirements §9, D-0017): adding, viewing,
changing, deleting, and attaching one to a test as its result."""

import uuid
from io import StringIO

import pytest
import requests

from accounts.models import Role
from conftest import ApiClient, make_clinic, make_patient, make_user

from .conftest import PHOTO, announce

pytestmark = pytest.mark.usefixtures("opd_time")


def scans_of(client, patient) -> list[dict]:
    return client.get_json(f"/scans?patient_id={patient.pk}").data


def test_a_scan_is_uploaded_to_the_bucket_and_joins_the_record(
    add_scan, cloud, nurse_client, patient
):
    scan = add_scan(kind="prescription", title="Dr Sharma", document_date="2024-03-14")
    assert scan["kind"] == "prescription"
    assert scan["title"] == "Dr Sharma"
    assert scan["document_date"] == "2024-03-14"
    assert scan["uploaded_by"] == "nurse"
    assert scan["fields"] == []
    assert [s["id"] for s in scans_of(nurse_client, patient)] == [scan["id"]]
    # The file is under the clinic and the patient, and not under its own name.
    (key,) = cloud.stored()
    assert key.startswith(f"clinics/{patient.clinic_id}/patients/{patient.pk}/")
    assert key.endswith(".jpg") and "prescription" not in key


def test_a_scan_is_not_on_the_record_until_its_file_arrived(cloud, nurse_client, patient):
    announced = announce(nurse_client, patient)
    scan_id = announced.data["scan"]["id"]
    assert scans_of(nurse_client, patient) == []
    assert nurse_client.get(f"/api/scans/{scan_id}/file").status_code == 404
    refused = nurse_client.post_json(f"/scans/{scan_id}/uploaded")
    assert refused.status_code == 409
    assert "didn't arrive" in refused.data["detail"]


def test_a_file_that_is_not_the_one_announced_is_refused(cloud, nurse_client, patient):
    announced = announce(nurse_client, patient).data
    cloud.s3.put_object(Bucket=cloud.bucket, Key=cloud_key(announced), Body=PHOTO + b"more")
    refused = nurse_client.post_json(f"/scans/{announced['scan']['id']}/uploaded")
    assert refused.status_code == 409
    assert scans_of(nurse_client, patient) == []


def cloud_key(announced: dict) -> str:
    return announced["upload_url"].split("amazonaws.com/")[1].split("?")[0]


@pytest.mark.parametrize(
    ("change", "status", "words"),
    [
        ({"content_type": "application/zip"}, 422, "Only photos"),
        ({"size": 11 * 1024 * 1024}, 422, "larger than 10 MB"),
        ({"document_date": "2030-01-01"}, 422, "future"),
        ({"visit_id": 999999}, 404, ""),
        ({"test_uid": str(uuid.uuid4())}, 422, "needs its visit"),
    ],
)
def test_what_cannot_be_added(cloud, nurse_client, patient, change, status, words):
    refused = announce(nurse_client, patient, **change)
    assert refused.status_code == status
    assert words in str(refused.data)
    assert cloud.stored() == []


def test_scans_need_a_bucket(nurse_client, patient):
    refused = announce(nurse_client, patient)
    assert refused.status_code == 503
    assert scans_of(nurse_client, patient) == []


def test_the_clinic_decides_who_adds_scans(cloud, clinic, nurse_client, doctor_client, patient):
    doctor_client.put_json("/clinic/permissions", {"permissions": {"add_scans": "doctor"}})
    assert announce(nurse_client, patient).status_code == 403
    assert announce(doctor_client, patient).status_code == 201
    assert doctor_client.get_json("/queue/today").data["allowed"]["add_scans"] is True
    assert nurse_client.get_json("/queue/today").data["allowed"]["add_scans"] is False


def test_the_file_opens_by_a_link_that_needs_a_login(add_scan, nurse_client, anon):
    scan = add_scan()
    assert anon.get(f"/api/scans/{scan['id']}/file").status_code == 401
    sent = nurse_client.get(f"/api/scans/{scan['id']}/file")
    assert sent.status_code == 302
    fetched = requests.get(sent["Location"])
    assert fetched.content == PHOTO
    assert fetched.headers["Content-Type"] == "image/jpeg"
    assert "old prescription.jpg" in fetched.headers["Content-Disposition"]


def test_scans_are_listed_by_the_documents_date(add_scan, nurse_client, patient):
    undated = add_scan(title="undated")  # Counts as added today, 2026-10-26.
    old = add_scan(title="old", document_date="2020-01-05")
    recent = add_scan(title="recent", document_date="2026-10-01")
    assert [s["id"] for s in scans_of(nurse_client, patient)] == [
        undated["id"],
        recent["id"],
        old["id"],
    ]


def test_details_and_a_note_can_be_changed(add_scan, nurse_client):
    scan = add_scan()
    changed = nurse_client.put_json(
        f"/scans/{scan['id']}",
        {
            "kind": "report",
            "title": " City  Lab ",
            "note": "Hb low.\n",
            "document_date": "2026-10-20",
        },
    ).data
    assert (changed["kind"], changed["title"], changed["note"]) == ("report", "City Lab", "Hb low.")
    assert changed["document_date"] == "2026-10-20"
    refused = nurse_client.put_json(f"/scans/{scan['id']}", {"kind": "letter"})
    assert refused.status_code == 422


def test_deleting_a_scan_deletes_its_file(add_scan, cloud, nurse_client, patient):
    scan = add_scan()
    assert scan["can_delete"] is True
    assert nurse_client.delete_json(f"/scans/{scan['id']}").status_code == 204
    assert scans_of(nurse_client, patient) == []
    assert cloud.stored() == []


def test_only_a_doctor_deletes_a_scan_with_confirmed_fields(
    add_scan, cloud, nurse_client, doctor_client
):
    scan = add_scan()
    (job,) = cloud.queued()
    cloud.service.get_json(f"/assist/service/jobs/{job['job_id']}")
    cloud.answer(job["job_id"], [{"section": "tests", "values": {"name": "CBC"}}])
    field = nurse_client.get_json(f"/scans?patient_id={scan['patient_id']}").data[0]["fields"][0]
    doctor_client.put_json(f"/scans/{scan['id']}/fields/{field['id']}", {})
    listed = nurse_client.get_json(f"/scans?patient_id={scan['patient_id']}").data[0]
    assert listed["can_delete"] is False
    assert nurse_client.delete_json(f"/scans/{scan['id']}").status_code == 403
    assert doctor_client.delete_json(f"/scans/{scan['id']}").status_code == 204
    assert cloud.stored() == []


def test_a_scan_can_be_a_tests_result(add_scan, doctor_client, visit):
    uid = str(uuid.uuid4())
    content = {"version": visit["version"], "tests": [{"uid": uid, "name": "CBC"}]}
    saved = doctor_client.put_json(f"/visits/{visit['id']}", content).data
    scan = add_scan(kind="report", visit_id=visit["id"], test_uid=uid)
    assert scan["test"] == {"visit_id": visit["id"], "uid": uid, "name": "CBC"}
    assert scan["visit_id"] == visit["id"]
    # Taking the test out of the visit keeps the scan on the patient's record.
    doctor_client.put_json(f"/visits/{visit['id']}", {"version": saved["version"], "tests": []})
    (kept,) = doctor_client.get_json(f"/scans?patient_id={scan['patient_id']}").data
    assert kept["test"] is None


def test_a_test_must_be_saved_in_the_visit_first(cloud, nurse_client, patient, visit):
    refused = announce(nurse_client, patient, visit_id=visit["id"], test_uid=str(uuid.uuid4()))
    assert refused.status_code == 404


def test_discarding_the_visit_keeps_the_scan(add_scan, doctor_client, visit):
    scan = add_scan(visit_id=visit["id"])
    assert doctor_client.delete_json(f"/visits/{visit['id']}").status_code == 204
    (kept,) = doctor_client.get_json(f"/scans?patient_id={scan['patient_id']}").data
    assert kept["visit_id"] is None


def test_another_clinic_sees_nothing(add_scan, db):
    scan = add_scan()
    other = make_clinic("other", "Other Clinic")
    stranger = ApiClient()
    stranger.force_login(make_user(other, "stranger", Role.DOCTOR))
    assert stranger.get_json(f"/scans?patient_id={scan['patient_id']}").data == []
    assert stranger.get(f"/api/scans/{scan['id']}/file").status_code == 404
    assert stranger.delete_json(f"/scans/{scan['id']}").status_code == 404
    theirs = make_patient(other, 7)
    assert announce(stranger, theirs, visit_id=None).status_code == 201


def test_uploads_abandoned_for_a_day_are_cleaned_up(cloud, add_scan, nurse_client, patient, travel):
    from datetime import timedelta

    from django.core.management import call_command

    from conftest import OPD_MORNING
    from scans.models import Scan

    kept = add_scan()
    abandoned = announce(nurse_client, patient).data
    requests.put(abandoned["upload_url"], data=PHOTO, headers=abandoned["upload_headers"])
    started = announce(nurse_client, patient).data
    assert len(cloud.stored()) == 2
    travel(OPD_MORNING + timedelta(hours=25))
    # One started just now is left alone.
    Scan.objects.filter(pk=started["scan"]["id"]).update(
        created_at=OPD_MORNING + timedelta(hours=24)
    )
    call_command("clean_pending_scans", stdout=StringIO())
    assert set(Scan.objects.values_list("pk", flat=True)) == {kept["id"], started["scan"]["id"]}
    assert len(cloud.stored()) == 1
