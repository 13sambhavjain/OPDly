"""Scans in the activity log: added, read, confirmed and deleted, without what they say (D-0018)."""

import json

import pytest

from activity.models import OutboxEntry

from .test_reading import READ

pytestmark = pytest.mark.usefixtures("opd_time")


def patient_log(client, patient) -> list[str]:
    return [e["text"] for e in client.get_json(f"/activity/patients/{patient.pk}").data["entries"]]


def test_a_scans_life_is_logged(add_scan, cloud, committed, nurse_client, doctor_client, patient):
    scan = add_scan(kind="prescription", title="Dr Sharma")
    (job,) = cloud.queued()
    cloud.answer(job["job_id"], READ)
    fields = {f["section"]: f for f in scan_fields(nurse_client, scan)}
    base = f"/scans/{scan['id']}/fields"
    doctor_client.put_json(f"{base}/{fields['date']['id']}", {})
    doctor_client.put_json(
        f"{base}/{fields['medicines']['id']}",
        {"values": {**fields["medicines"]["values"], "duration": "7 days"}},
    )
    doctor_client.delete_json(f"{base}/{fields['tests']['id']}")

    assert patient_log(doctor_client, patient) == [
        "Rejected tests read from a scan: Prescription from Dr Sharma",
        "Corrected medicines read from a scan: Prescription from Dr Sharma",
        "Confirmed the document's date read from a scan: Prescription from Dr Sharma",
        "Added a scan: Prescription from Dr Sharma",
    ]


def scan_fields(client, scan: dict) -> list[dict]:
    found = client.get_json(f"/scans?patient_id={scan['patient_id']}").data
    return next(s for s in found if s["id"] == scan["id"])["fields"]


def test_a_deleted_scan_is_logged_without_what_it_was(
    add_scan, cloud, committed, nurse_client, patient
):
    scan = add_scan(kind="report", title="City Lab")
    committed(lambda: nurse_client.delete_json(f"/scans/{scan['id']}"))
    assert patient_log(nurse_client, patient) == [
        "Deleted a scan",
        "Added a scan, since deleted",
    ]
    stored = json.dumps(cloud.logged()) + json.dumps(
        list(OutboxEntry.objects.values_list("data", flat=True))
    )
    assert "City Lab" not in stored
