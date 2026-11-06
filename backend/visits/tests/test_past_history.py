"""Past visits show the patient's history as it stood on their date (D-0011)."""

from datetime import datetime

import pytest

from conftest import IST, make_patient


@pytest.fixture
def patient(clinic):
    return make_patient(clinic, 1)


def visit_on(when, travel, doctor_client, nurse_client, patient, finish=True) -> dict:
    travel(when)
    token_id = nurse_client.post_json("/queue/tokens", {"patient_id": patient.pk}).data["id"]
    visit = doctor_client.post_json("/visits", {"token_id": token_id}).data
    if finish:
        doctor_client.post_json(f"/visits/{visit['id']}/finish")
    return visit


def by_label(entries) -> dict:
    return {c["label"]: c for c in entries}


def test_past_visits_show_the_history_of_their_day(travel, doctor_client, nurse_client, patient):
    conditions = f"/patients/{patient.pk}/conditions"
    family = f"/patients/{patient.pk}/family-history"

    # 26 Oct: diabetes and asthma, and diabetes in the father.
    travel(datetime(2026, 10, 26, 9, 30, tzinfo=IST))
    diabetes = doctor_client.post_json(conditions, {"key": "diabetes"}).data
    asthma = doctor_client.post_json(conditions, {"key": "asthma"}).data
    doctor_client.post_json(family, {"condition": "Diabetes", "relation": "father"})
    first = visit_on(
        datetime(2026, 10, 26, 10, 0, tzinfo=IST), travel, doctor_client, nurse_client, patient
    )

    # 28 Oct: asthma ended the day before; a pregnancy and a mother's hypertension are added.
    travel(datetime(2026, 10, 28, 9, 30, tzinfo=IST))
    doctor_client.put_json(f"{conditions}/{asthma['id']}", {"ended_on": "2026-10-27"})
    pregnancy = doctor_client.post_json(
        conditions, {"key": "pregnancy", "values": {"lmp": "2026-07-18"}}
    ).data
    doctor_client.post_json(family, {"condition": "Hypertension", "relation": "mother"})
    second = visit_on(
        datetime(2026, 10, 28, 10, 0, tzinfo=IST), travel, doctor_client, nurse_client, patient
    )

    # 2 Nov: the pregnancy has ended, diabetes turns out to be a mistake, and the LMP is corrected.
    travel(datetime(2026, 11, 2, 9, 30, tzinfo=IST))
    doctor_client.delete_json(f"{conditions}/{diabetes['id']}")
    doctor_client.put_json(
        f"{conditions}/{pregnancy['id']}",
        {"values": {"lmp": "2026-07-25"}, "ended_on": "2026-11-01"},
    )
    today = visit_on(
        datetime(2026, 11, 2, 10, 0, tzinfo=IST),
        travel,
        doctor_client,
        nurse_client,
        patient,
        finish=False,
    )

    later, earlier = today["past_visits"]
    assert (later["id"], earlier["id"]) == (second["id"], first["id"])

    # On 26 Oct: asthma, still ongoing then. The deleted diabetes is gone everywhere.
    assert by_label(earlier["conditions"]).keys() == {"Asthma"}
    assert earlier["conditions"][0]["ended_on"] is None
    assert [f["condition"] for f in earlier["family_history"]] == ["Diabetes"]

    # On 28 Oct: the pregnancy, counted to that day with the corrected LMP (95 days).
    [on_28th] = later["conditions"]
    assert on_28th["label"] == "Pregnancy"
    assert on_28th["ended_on"] is None
    assert (on_28th["pregnancy"]["weeks"], on_28th["pregnancy"]["days"]) == (13, 4)
    assert [f["condition"] for f in later["family_history"]] == ["Diabetes", "Hypertension"]

    # Today's record has every entry that wasn't deleted, ended ones included.
    current = by_label(today["patient"]["conditions"])
    assert current.keys() == {"Asthma", "Pregnancy"}
    assert current["Pregnancy"]["ended_on"] == "2026-11-01"
    assert current["Pregnancy"]["pregnancy"] is None
