"""Prescription sets (requirements §3, D-0013)."""

from io import StringIO

import pytest
from django.core.management import call_command

from accounts.models import Role
from catalogue.models import LabTest, Procedure
from conftest import ApiClient, make_clinic, make_user
from medicines.models import Drug


@pytest.fixture
def tablet(clinic) -> Drug:
    return Drug.objects.create(
        clinic=clinic, name="Paracetamol 500 mg tablet", ingredients=[{"name": "Paracetamol"}]
    )


def fever_set(tablet: Drug | None = None, **overrides) -> dict:
    body = {
        "name": "Fever (adult)",
        "tags": ["Fever", "fever ", "Body ache", ""],
        "medicines": [
            {
                "name": "Paracetamol 500 mg tablet",
                "drug_id": tablet.pk if tablet else None,
                "frequency": "1-1-1",
                "timing": "After food",
                "duration": "3 days",
            }
        ],
        "precautions": [{"name": "Plenty of fluids"}],
        "tests": [{"name": "CBC", "note": "If fever lasts beyond 3 days"}],
    }
    body.update(overrides)
    return body


def test_a_doctor_saves_a_set_and_everyone_sees_it(doctor_client, nurse_client, tablet):
    response = doctor_client.post_json("/sets", fever_set(tablet))
    assert response.status_code == 201
    saved = response.data
    # Tags are kept once each, whatever their case, without empty ones.
    assert saved["tags"] == ["Fever", "Body ache"]
    assert saved["medicines"][0]["drug_id"] == tablet.pk
    assert saved["medicines"][0]["dose"] == ""
    assert saved["procedures"] == []
    assert saved["created_by"] == "doctor"

    [listed] = nurse_client.get_json("/sets").data
    assert listed["name"] == "Fever (adult)"
    assert listed["tests"] == [
        {"name": "CBC", "note": "If fever lasts beyond 3 days", "lab_test_id": None}
    ]


def test_only_a_doctor_changes_sets(doctor_client, nurse_client):
    assert nurse_client.post_json("/sets", fever_set()).status_code == 403
    made = doctor_client.post_json("/sets", fever_set()).data
    assert nurse_client.put_json(f"/sets/{made['id']}", fever_set()).status_code == 403
    assert nurse_client.delete_json(f"/sets/{made['id']}").status_code == 403


def test_names_are_unique_and_a_set_isnt_empty(doctor_client):
    doctor_client.post_json("/sets", fever_set())
    response = doctor_client.post_json("/sets", fever_set(name="FEVER (adult)"))
    assert response.status_code == 409
    empty = fever_set(name="Nothing", medicines=[], precautions=[], tests=[])
    assert doctor_client.post_json("/sets", empty).status_code == 422


def test_change_rename_and_delete_a_set(doctor_client):
    first = doctor_client.post_json("/sets", fever_set()).data
    other = doctor_client.post_json("/sets", fever_set(name="Acidity")).data
    url = f"/sets/{first['id']}"

    changed = doctor_client.put_json(url, fever_set(name="Fever", tags=["Fever"])).data
    assert (changed["name"], changed["tags"]) == ("Fever", ["Fever"])
    # Saving under its own name again is fine; taking another set's name isn't.
    assert doctor_client.put_json(url, fever_set(name="fever")).status_code == 200
    assert doctor_client.put_json(url, fever_set(name="acidity")).status_code == 409

    assert doctor_client.delete_json(url).status_code == 204
    assert [s["id"] for s in doctor_client.get_json("/sets").data] == [other["id"]]


def test_lists_are_the_clinics_own(doctor_client, tablet):
    other = make_clinic("other", "Other Clinic")
    theirs = Drug.objects.create(clinic=other, name="X", ingredients=[{"name": "X"}])
    body = fever_set()
    body["medicines"][0]["drug_id"] = theirs.pk
    assert doctor_client.post_json("/sets", body).status_code == 422
    their_test = LabTest.objects.create(clinic=other, name="CBC")
    body = fever_set(tests=[{"name": "CBC", "lab_test_id": their_test.pk}])
    assert doctor_client.post_json("/sets", body).status_code == 422

    made = doctor_client.post_json("/sets", fever_set(tablet)).data
    client = ApiClient()
    client.force_login(make_user(other, "other-doctor", Role.DOCTOR))
    assert client.get_json("/sets").data == []
    assert client.put_json(f"/sets/{made['id']}", fever_set()).status_code == 404


def test_starter_lists_link_sets_to_the_clinics_lists(doctor_client, clinic):
    call_command("load_starter_lists", clinic.slug, stdout=StringIO())
    sets = {s["name"]: s for s in doctor_client.get_json("/sets").data}
    assert "Fever (child)" in sets
    [syrup] = sets["Fever (child)"]["medicines"]
    assert syrup["drug_id"] is not None and syrup["dose"] == ""
    assert all(t["lab_test_id"] for t in sets["Fever for more than 3 days"]["tests"])

    # Loading again adds nothing.
    call_command("load_starter_lists", clinic.slug, stdout=StringIO())
    assert len(doctor_client.get_json("/sets").data) == len(sets)


def test_a_sets_procedure_points_at_the_clinics_procedure(doctor_client, clinic, tablet):
    dressing = Procedure.objects.create(clinic=clinic, name="Dressing", price=100)
    body = fever_set(tablet, procedures=[{"name": "Dressing", "procedure_id": dressing.pk}])
    saved = doctor_client.post_json("/sets", body).data
    assert saved["procedures"] == [{"name": "Dressing", "note": "", "procedure_id": dressing.pk}]

    theirs = Procedure.objects.create(clinic=make_clinic("other", "Other Clinic"), name="Dressing")
    body = fever_set(
        tablet, name="Other", procedures=[{"name": "Dressing", "procedure_id": theirs.pk}]
    )
    refused = doctor_client.post_json("/sets", body)
    assert refused.status_code == 422
