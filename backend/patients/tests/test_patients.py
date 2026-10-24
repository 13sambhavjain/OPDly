from datetime import date

import pytest
from django.db import transaction

from conftest import make_clinic, make_patient
from patients.services import (
    MatchQuery,
    age_display,
    find_candidates,
    next_clinic_patient_id,
    normalize_phone,
)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("98765 43210", "9876543210"),
        ("+91 98765-43210", "9876543210"),
        ("09876543210", "9876543210"),
        ("", ""),
        ("12345", "12345"),
    ],
)
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


@pytest.mark.parametrize(
    "dob, today, approximate, expected",
    [
        (date(1990, 5, 14), date(2026, 10, 26), False, "36 y"),
        (date(1990, 10, 27), date(2026, 10, 26), False, "35 y"),
        (date(2024, 6, 1), date(2026, 10, 26), False, "2 y 4 m"),
        (date(2025, 10, 26), date(2026, 10, 26), False, "1 y"),
        (date(2026, 2, 28), date(2026, 10, 26), False, "7 m"),
        (date(2026, 10, 14), date(2026, 10, 26), False, "12 d"),
        (date(1980, 1, 1), date(2026, 10, 26), True, "~46 y"),
    ],
)
def test_age_display(dob, today, approximate, expected):
    assert age_display(dob, today, approximate) == expected


def test_patient_ids_are_sequential_per_clinic(db):
    first, second = make_clinic("one"), make_clinic("two")
    second.settings = {"patient_id_prefix": "RJ"}
    second.save()
    with transaction.atomic():
        assert next_clinic_patient_id(first) == "P-00001"
        assert next_clinic_patient_id(first) == "P-00002"
        assert next_clinic_patient_id(second) == "RJ-00001"


class TestFindCandidates:
    @pytest.fixture
    def asha(self, clinic):
        return make_patient(clinic, 1)

    def test_same_phone_and_name(self, clinic, asha):
        query = MatchQuery(
            name="Asha Verma",
            date_of_birth=date(1990, 5, 14),
            gender="female",
            phone="98765 43210",
        )
        [match] = find_candidates(clinic, query)
        assert match.patient == asha
        assert {"Same phone", "Same name", "Same date of birth"} <= set(match.reasons)

    def test_spelling_variant_without_phone(self, clinic, asha):
        query = MatchQuery(name="Aasha Varma", date_of_birth=date(1991, 1, 1), gender="female")
        [match] = find_candidates(clinic, query)
        assert match.patient == asha
        assert "Similar age" in match.reasons

    def test_entered_patient_id(self, clinic, asha):
        query = MatchQuery(name="Someone Else", clinic_patient_id="p-00001")
        [match] = find_candidates(clinic, query)
        assert match.patient == asha
        assert "Patient ID entered" in match.reasons

    def test_family_member_on_shared_phone_ranks_below_the_person(self, clinic, asha):
        son = make_patient(
            clinic, 2, name="Rohan Verma", date_of_birth=date(2015, 3, 2), gender="male"
        )
        query = MatchQuery(
            name="Rohan Verma", date_of_birth=date(2015, 3, 2), gender="male", phone="9876543210"
        )
        candidates = find_candidates(clinic, query)
        assert candidates[0].patient == son
        assert all(c.score < candidates[0].score for c in candidates[1:])

    def test_different_person_is_not_a_candidate(self, clinic, asha):
        query = MatchQuery(
            name="Mohit Sharma", date_of_birth=date(1970, 1, 1), gender="male", phone="9123456780"
        )
        assert find_candidates(clinic, query) == []

    def test_other_clinics_records_are_never_candidates(self, clinic, asha):
        other = make_clinic("other")
        query = MatchQuery(name="Asha Verma", phone="9876543210")
        assert find_candidates(other, query) == []


class TestSearchApi:
    @pytest.fixture(autouse=True)
    def patients(self, clinic):
        make_patient(clinic, 1)
        make_patient(clinic, 2, name="Ramesh Kumar", phone="9988776655", gender="male")
        make_patient(make_clinic("other"), 1, name="Ramesh Kumar", phone="9988776655")

    def test_by_name(self, nurse_client):
        response = nurse_client.get_json("/patients?q=ramesh")
        assert [p["clinic_patient_id"] for p in response.data] == ["P-00002"]

    def test_by_misspelt_name(self, nurse_client):
        response = nurse_client.get_json("/patients?q=Ramesh Kumaar")
        assert response.data[0]["name"] == "Ramesh Kumar"

    def test_by_phone(self, nurse_client):
        response = nurse_client.get_json("/patients?q=99887")
        assert [p["name"] for p in response.data] == ["Ramesh Kumar"]

    def test_by_patient_id(self, nurse_client):
        response = nurse_client.get_json("/patients?q=p-00001")
        assert [p["name"] for p in response.data] == ["Asha Verma"]

    def test_detail_is_limited_to_own_clinic(self, nurse_client, clinic):
        from patients.models import Patient

        own = Patient.objects.get(clinic=clinic, clinic_patient_id="P-00001")
        other = Patient.objects.exclude(clinic=clinic).get()
        assert nurse_client.get_json(f"/patients/{own.pk}").status_code == 200
        assert nurse_client.get_json(f"/patients/{other.pk}").status_code == 404
