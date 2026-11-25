import pytest
import requests

from conftest import make_patient

PHOTO = b"\xff\xd8\xff\xe0 made-up photo of a prescription"


@pytest.fixture
def patient(clinic):
    return make_patient(clinic, 1)


@pytest.fixture
def visit(nurse_client, doctor_client, patient, opd_time) -> dict:
    token = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data
    return doctor_client.post_json("/visits", {"token_id": token["id"]}).data


def announce(client, patient, data: bytes = PHOTO, **more):
    body = {
        "patient_id": patient.pk,
        "filename": "old prescription.jpg",
        "content_type": "image/jpeg",
        "size": len(data),
        **more,
    }
    return client.post_json("/scans", body)


@pytest.fixture
def add_scan(cloud, committed, nurse_client, patient, opd_time):
    """Add a scan the way the web app does: announce it, send the file to the
    bucket by the link, and say it is uploaded. Returns the scan."""

    def add(client=nurse_client, data: bytes = PHOTO, **more) -> dict:
        announced = announce(client, patient, data, **more)
        assert announced.status_code == 201, announced.data
        sent = requests.put(
            announced.data["upload_url"], data=data, headers=announced.data["upload_headers"]
        )
        assert sent.status_code == 200, sent.text
        scan_id = announced.data["scan"]["id"]
        done = committed(lambda: client.post_json(f"/scans/{scan_id}/uploaded"))
        assert done.status_code == 200, done.data
        return done.data

    return add
