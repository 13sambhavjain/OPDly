"""The activity log in DynamoDB, the patient's record, logins and the clinic's log (D-0018)."""

import json
from datetime import datetime, timedelta

import pytest

from activity.models import OutboxEntry
from conftest import IST, OPD_MORNING, ApiClient, make_clinic, make_patient

pytestmark = pytest.mark.usefixtures("opd_time")


@pytest.fixture
def patient(clinic):
    return make_patient(clinic, 1)


def walk_in(client, patient):
    return client.post_json("/queue/tokens", {"patient_id": patient.pk})


def patient_log(client, patient) -> dict:
    response = client.get_json(f"/activity/patients/{patient.pk}")
    assert response.status_code == 200, response.data
    return response.data


def clinic_log(client, query: str = "") -> dict:
    response = client.get_json(f"/activity{query}")
    assert response.status_code == 200, response.data
    return response.data


def joining(client, mode: str):
    return client.put_json("/queue/joining", {"mode": mode})


def test_entries_reach_dynamodb_once_their_change_commits(
    cloud, committed, settings, clinic, doctor_client, nurse_client, patient
):
    # Inside the test's transaction nothing commits, so this entry waits...
    token = walk_in(nurse_client, patient).data
    assert cloud.logged() == []
    # ...and goes with the next change that does commit.
    visit = committed(lambda: doctor_client.post_json("/visits", {"token_id": token["id"]})).data

    items = sorted(cloud.logged(), key=lambda item: item["sk"]["S"])
    assert len(items) == 2
    started = items[1]
    assert started["pk"] == {"S": f"{clinic.pk}#2026-10-26"}
    assert started["visit_key"] == {"S": f"{clinic.pk}#{visit['id']}"}
    assert started["patient_key"] == {"S": f"{clinic.pk}#{patient.pk}"}
    assert "visit_key" not in items[0]  # the walk-in belongs to no visit yet
    keep_until = datetime.fromtimestamp(int(started["keep_until"]["N"]), IST)
    assert keep_until.date() == (OPD_MORNING + timedelta(days=settings.ACTIVITY_KEEP_DAYS)).date()
    entry = json.loads(started["entry"]["S"])
    assert entry["action"] == "visit_started" and entry["by_name"] == "doctor"

    found = patient_log(nurse_client, patient)
    assert found["complete"]
    assert [(e["text"], e["pending"]) for e in found["entries"]] == [
        ("Started the visit (token 1)", False),
        ("Added a walk-in, token 1", False),
    ]


def test_an_entry_sent_twice_is_written_once(cloud, committed, doctor_client, patient):
    committed(lambda: walk_in(doctor_client, patient))
    # As if the request had stopped between writing to the log and marking it sent.
    OutboxEntry.objects.update(sent_at=None)
    committed(lambda: joining(doctor_client, "open"))
    assert len(cloud.logged()) == 2
    assert len(patient_log(doctor_client, patient)["entries"]) == 1


def test_entries_wait_while_the_log_is_away(cloud, committed, settings, travel, doctor_client):
    settings.ACTIVITY_TABLE = "a-table-that-isnt-there"
    committed(lambda: joining(doctor_client, "open"))
    away = clinic_log(doctor_client)
    # The log couldn't be read either: the screen says so, and shows what waits.
    assert not away["complete"]
    assert [(e["text"], e["pending"]) for e in away["entries"]] == [
        ("Opened QR joining for the day", True)
    ]

    settings.ACTIVITY_TABLE = cloud.table
    committed(lambda: joining(doctor_client, "closed"))
    # Requests leave the log alone for a while after it failed...
    assert cloud.logged() == []
    travel(OPD_MORNING + timedelta(minutes=1))
    committed(lambda: joining(doctor_client, "auto"))
    # ...then the next change sends everything that waited.
    assert len(cloud.logged()) == 3
    back = clinic_log(doctor_client)
    assert back["complete"]
    assert [(e["text"], e["pending"]) for e in back["entries"]] == [
        ("Put QR joining back on the OPD hours", False),
        ("Closed QR joining for the day", False),
        ("Opened QR joining for the day", False),
    ]


def test_without_a_table_entries_stay_in_postgresql(committed, doctor_client, patient):
    committed(lambda: walk_in(doctor_client, patient))
    found = patient_log(doctor_client, patient)
    assert found["complete"]
    assert [(e["text"], e["pending"]) for e in found["entries"]] == [
        ("Added a walk-in, token 1", True)
    ]


def test_sent_entries_leave_postgresql_after_a_while(
    cloud, committed, travel, doctor_client, patient
):
    committed(lambda: walk_in(doctor_client, patient))
    assert OutboxEntry.objects.count() == 1
    travel(OPD_MORNING + timedelta(minutes=11))
    committed(lambda: joining(doctor_client, "auto"))
    # The first one is only in the log now, and still shows.
    assert OutboxEntry.objects.count() == 1
    assert [e["text"] for e in patient_log(doctor_client, patient)["entries"]] == [
        "Added a walk-in, token 1"
    ]


def test_a_deleted_entry_leaves_no_trace_of_what_it_said(cloud, committed, doctor_client, patient):
    base = f"/patients/{patient.pk}"
    condition = committed(
        lambda: doctor_client.post_json(f"{base}/conditions", {"label": "Penicillin allergy"})
    ).data
    family = committed(
        lambda: doctor_client.post_json(
            f"{base}/family-history", {"condition": "Glaucoma", "relation": "father"}
        )
    ).data
    assert [e["text"] for e in patient_log(doctor_client, patient)["entries"]] == [
        "Added family history: Glaucoma (father)",
        "Added the special condition Penicillin allergy",
    ]

    committed(lambda: doctor_client.delete_json(f"{base}/conditions/{condition['id']}"))
    committed(lambda: doctor_client.delete_json(f"{base}/family-history/{family['id']}"))
    assert [e["text"] for e in patient_log(doctor_client, patient)["entries"]] == [
        "Deleted a family history entry",
        "Deleted a special condition",
        "Added family history, since deleted",
        "Added a special condition, since deleted",
    ]
    stored = json.dumps(cloud.logged()) + json.dumps(
        list(OutboxEntry.objects.values_list("data", flat=True))
    )
    assert "Penicillin" not in stored and "Glaucoma" not in stored


def test_corrections_name_the_fields_not_the_values(doctor_client, nurse_client, patient):
    details = {
        "name": "Asha Verma",
        "date_of_birth": "1990-05-14",
        "dob_approximate": False,
        "gender": "female",
        "place": "Rampur",
        "phone": "9000000001",
    }
    nurse_client.put_json(f"/patients/{patient.pk}", {**details, "name": "Asha Varma"})
    nurse_client.put_json(f"/patients/{patient.pk}/extra", {"extra": {"blood_group": "B+"}})
    added = doctor_client.post_json(f"/patients/{patient.pk}/conditions", {"label": "Asthma"}).data
    doctor_client.put_json(
        f"/patients/{patient.pk}/conditions/{added['id']}",
        {"values": {}, "note": "", "ended_on": "2026-10-20"},
    )

    entries = patient_log(doctor_client, patient)["entries"]
    assert [e["text"] for e in entries] == [
        "Marked Asthma ended",
        "Added the special condition Asthma",
        "Changed the patient's Blood group",
        "Corrected the patient's name and phone",
    ]
    assert entries[-1]["by_name"] == "nurse"
    assert "9000000001" not in str(list(OutboxEntry.objects.values_list("data", flat=True)))


def test_logins_are_logged_with_their_device(doctor_client, nurse, doctor):
    phone, tablet = ApiClient(), ApiClient()
    wrong = phone.post_json("/auth/login", {"username": "nurse", "password": "not-it"})
    assert wrong.status_code == 401
    phone.post_json("/auth/login", {"username": "nobody", "password": "x"})
    phone.post_json("/auth/login", {"username": "nurse", "password": "test-password-123"})
    tablet.post_json("/auth/login", {"username": "nurse", "password": "test-password-123"})
    tablet.post_json("/auth/logout-other-devices")
    tablet.post_json("/auth/logout")

    entries = clinic_log(doctor_client, f"?user_id={nurse.pk}")["entries"]
    assert [e["text"] for e in entries] == [
        "Logged out",
        "Logged out their other devices",
        "Logged in",
        "Logged in",
        "Failed to log in: wrong password",
    ]
    # One account, two devices: each has its own code, the same for all it does,
    # and after logging out. The first try was before the phone had one.
    logged_out, others, tablet_in, phone_in, failed = entries
    assert tablet_in["device"] and phone_in["device"]
    assert tablet_in["device"] != phone_in["device"]
    assert logged_out["device"] == others["device"] == tablet_in["device"]
    assert failed["device"] == ""
    phone.post_json("/auth/login", {"username": "nurse", "password": "test-password-123"})
    again = clinic_log(doctor_client, f"?user_id={nurse.pk}")["entries"][0]
    assert again["text"] == "Logged in" and again["device"] == phone_in["device"]
    # A username nobody has isn't logged, nor anything of the password.
    everything = str(doctor_client.get_json("/activity").data)
    assert "nobody" not in everything and "not-it" not in everything


def test_the_clinic_log_is_a_doctors_one_day_at_a_time(
    travel, doctor_client, nurse_client, doctor, patient
):
    walk_in(nurse_client, patient)
    travel(OPD_MORNING + timedelta(days=1))
    joining(doctor_client, "closed")

    today = doctor_client.get_json("/activity").data["entries"]
    assert [(e["text"], e["by_name"]) for e in today] == [
        ("Closed QR joining for the day", "doctor")
    ]
    yesterday = doctor_client.get_json("/activity?day=2026-10-26").data["entries"]
    assert [e["text"] for e in yesterday] == ["Added a walk-in, token 1"]
    assert yesterday[0]["patient"]["name"] == "Asha Verma"
    assert (
        doctor_client.get_json(f"/activity?day=2026-10-26&user_id={doctor.pk}").data["entries"]
        == []
    )
    assert nurse_client.get_json("/activity").status_code == 403


def test_another_clinics_log_is_its_own(doctor_client, nurse_client, patient):
    walk_in(nurse_client, patient)
    other = ApiClient()
    from accounts.models import Role
    from conftest import make_user

    other.force_login(make_user(make_clinic("other", "Other Clinic"), "other-doc", Role.DOCTOR))
    assert other.get_json("/activity").data["entries"] == []
    assert other.get_json(f"/activity/patients/{patient.pk}").status_code == 404


def test_settings_changes_say_what_changed(doctor_client):
    doctor_client.put_json("/clinic/permissions", {"permissions": {"write_visit": "nurse"}})
    doctor_client.put_json("/clinic/billing", {"nurses_see_cost": False, "consultation_fee": "200"})
    doctor_client.put_json("/clinic/assist", {"switches": {"read_scans": False}})
    doctor_client.put_json(
        "/clinic/printing",
        {"header_lines": ["12 Main Road"], "footer": "", "patient_copy": {"notes": True}},
    )
    # Saved as it was: nothing to log.
    doctor_client.put_json("/clinic/assist", {"switches": {"read_scans": False}})
    doctor_client.put_json(
        "/auth/me/print-details", {"registration_number": "RMC 12345", "print_registration": True}
    )

    entries = doctor_client.get_json("/activity").data["entries"]
    assert [(e["text"], e["lines"]) for e in entries] == [
        ("Changed their details on prints: registration number", []),
        (
            "Changed the settings for printing",
            [
                "Lines under the clinic's name: changed",
                "Patient's copy shows Analysis and notes: yes",
            ],
        ),
        (
            "Changed the settings for automatic help",
            ["Read scans automatically and suggest what they say: off"],
        ),
        (
            "Changed the settings for billing",
            ["Consultation fee: ₹200", "Nurses see the cost: off"],
        ),
        (
            "Changed the settings for who may do what",
            ["Write in a visit: its sections and visit fields: nurse"],
        ),
    ]
