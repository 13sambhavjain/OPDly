"""What the pattern reader finds in dictated text and in a document's text."""

from datetime import date

import pytest

from opdly_extraction.parsing import find_date, find_duration, parse_document, parse_text
from opdly_extraction.schemas import Hints

HINTS = Hints(
    symptoms=["Fever", "Cough", "Cold / runny nose", "Headache", "Loose motions", "Vomiting"],
    medicines=[
        "Paracetamol 500 mg tablet",
        "Paracetamol 250 mg/5 ml syrup",
        "Cetirizine 10 mg tablet",
        "Amoxicillin 500 mg capsule",
        "ORS sachet",
    ],
    tests=[
        "Complete blood count (CBC)",
        "Blood sugar (fasting)",
        "Blood sugar (PP)",
        "X-ray chest",
    ],
    procedures=["Dressing", "Nebulisation"],
)


def found(text: str, hints: Hints = HINTS) -> list[tuple[str, dict]]:
    return [(s.section, {k: v for k, v in s.values.items() if v}) for s in parse_text(text, hints)]


@pytest.mark.parametrize(
    ("text", "duration"),
    [
        ("fever for 3 days", "3 days"),
        ("since two weeks", "2 weeks"),
        ("cough x 1 day", "1 day"),
        ("for a week", "1 week"),
        ("pain for the last 2-3 days", "2-3 days"),
        ("a few days", "A few days"),
        ("since yesterday", "Since yesterday"),
        ("do din se bukhar", "2 days"),
        ("kal se", "Since yesterday"),
        ("6 months ago", "6 months"),
    ],
)
def test_durations_are_read_and_tidied(text, duration):
    assert find_duration(text)[0] == duration


@pytest.mark.parametrize("text", ["twice a day", "500 mg", "1-0-1", "fever"])
def test_what_is_not_a_duration(text):
    assert find_duration(text) is None


def test_symptoms_with_durations_take_the_clinics_spelling():
    assert found("fever for 3 days, cough since 2 days, headache") == [
        ("symptoms", {"name": "Fever", "duration": "3 days"}),
        ("symptoms", {"name": "Cough", "duration": "2 days"}),
        ("symptoms", {"name": "Headache"}),
    ]


def test_a_symptom_said_differently_keeps_the_doctors_words():
    assert found("patient has dry cough for 2 days, runny nose, loose motion since yesterday") == [
        ("symptoms", {"name": "Dry cough", "duration": "2 days"}),
        ("symptoms", {"name": "Cold / runny nose"}),
        ("symptoms", {"name": "Loose motions", "duration": "Since yesterday"}),
    ]


def test_dictation_without_commas_is_cut_after_each_duration():
    assert found("fever for 3 days cough for 2 days") == [
        ("symptoms", {"name": "Fever", "duration": "3 days"}),
        ("symptoms", {"name": "Cough", "duration": "2 days"}),
    ]


def test_a_duration_said_once_covers_the_symptoms_joined_by_and():
    assert found("fever and vomiting for 2 days") == [
        ("symptoms", {"name": "Fever", "duration": "2 days"}),
        ("symptoms", {"name": "Vomiting", "duration": "2 days"}),
    ]


def test_something_with_a_duration_that_is_not_on_the_list_is_a_symptom():
    assert found("burning in the eyes for 2 days") == [
        ("symptoms", {"name": "Burning in the eyes", "duration": "2 days"})
    ]


def test_a_medicine_is_named_from_the_list_when_the_text_says_which():
    assert found("cetirizine at night for 5 days") == [
        (
            "medicines",
            {"name": "Cetirizine 10 mg tablet", "frequency": "At night", "duration": "5 days"},
        )
    ]
    assert found("paracetamol 500 1 tab twice a day after food for 3 days") == [
        (
            "medicines",
            {
                "name": "Paracetamol 500 mg tablet",
                "dose": "1 tab",
                "frequency": "Twice a day",
                "timing": "After food",
                "duration": "3 days",
            },
        )
    ]
    assert found("paracetamol syrup 5 ml tds")[0][1] == {
        "name": "Paracetamol 250 mg/5 ml syrup",
        "dose": "5 ml",
        "frequency": "TDS",
    }


def test_between_two_strengths_it_does_not_guess():
    assert found("paracetamol twice a day") == [
        ("medicines", {"name": "Paracetamol", "frequency": "Twice a day"})
    ]


def test_a_medicine_that_is_not_on_the_list_is_known_by_its_marker():
    assert found("tab azithral 500 1-0-0 x 3 days") == [
        ("medicines", {"name": "Tab azithral 500", "frequency": "1-0-0", "duration": "3 days"})
    ]


def test_how_and_how_long_said_after_a_comma_join_the_medicine_before():
    assert found("amoxicillin, three times a day, for 5 days") == [
        (
            "medicines",
            {
                "name": "Amoxicillin 500 mg capsule",
                "frequency": "Three times a day",
                "duration": "5 days",
            },
        )
    ]


def test_two_medicines_said_in_one_breath_are_two_rows():
    rows = found("cetirizine at night amoxicillin 1-1-1")
    assert [r[1]["name"] for r in rows] == ["Cetirizine 10 mg tablet", "Amoxicillin 500 mg capsule"]


def test_tests_by_name_by_acronym_and_by_how_they_sound():
    assert found("advise CBC and x-ray chest, do urine test") == [
        ("tests", {"name": "Complete blood count (CBC)"}),
        ("tests", {"name": "X-ray chest"}),
        ("tests", {"name": "Urine test"}),
    ]


def test_a_name_two_tests_share_is_not_linked_to_either():
    assert found("advise blood sugar") == [("tests", {"name": "Blood sugar"})]
    assert found("advise blood sugar fasting") == [("tests", {"name": "Blood sugar fasting"})]


def test_procedures_and_precautions():
    assert found("dressing, avoid oily food, drink plenty of water, review after 5 days") == [
        ("procedures", {"name": "Dressing"}),
        ("precautions", {"name": "Avoid oily food"}),
        ("precautions", {"name": "Drink plenty of water"}),
        ("precautions", {"name": "Review after 5 days"}),
    ]


def test_lifestyle_advice_is_a_precaution():
    assert found("BP still high. less salt, daily walk 30 minutes, stop smoking") == [
        ("precautions", {"name": "Less salt"}),
        ("precautions", {"name": "Daily walk 30 minutes"}),
        ("precautions", {"name": "Stop smoking"}),
        ("notes", {"text": "BP still high"}),
    ]


def test_what_is_not_recognised_comes_back_as_a_note():
    assert found("fever 2 days, throat congested, chest clear") == [
        ("symptoms", {"name": "Fever", "duration": "2 days"}),
        ("notes", {"text": "Throat congested. Chest clear"}),
    ]


def test_do_followed_by_days_is_hindi_for_two_not_an_order():
    assert found("do din se fever") == [("symptoms", {"name": "Fever", "duration": "2 days"})]


def test_a_duration_said_first_belongs_to_what_follows():
    assert found("do din se fever teen din se cough") == [
        ("symptoms", {"name": "Fever", "duration": "2 days"}),
        ("symptoms", {"name": "Cough", "duration": "3 days"}),
    ]


def test_each_suggestion_carries_the_text_it_came_from():
    suggestion = parse_text("fever for 3 days, cough", HINTS)[0]
    assert suggestion.source == "fever for 3 days"


def test_nothing_to_read():
    assert parse_text("   ", HINTS) == []


TODAY = date(2026, 11, 16)


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Date: 14/03/2024", date(2024, 3, 14)),
        ("14-3-24", date(2024, 3, 14)),
        ("12 Oct 2025", date(2025, 10, 12)),
        ("October 12, 2025", date(2025, 10, 12)),
        ("2025-10-12", date(2025, 10, 12)),
    ],
)
def test_dates_are_read_day_first(line, expected):
    assert find_date([line], TODAY)[0] == expected


def test_a_birth_date_or_a_date_to_come_is_not_the_documents_date():
    assert find_date(["DOB: 14/03/1994", "Next visit 14/03/2030"], TODAY) is None
    assert find_date(["Seen 01/02/2024", "Date 05/02/2024"], TODAY)[0] == date(2024, 2, 5)


PRESCRIPTION = """
City Clinic, 12 MG Road
Dr R. Sharma  MBBS                 Date: 14/03/2024
Name: Asha Verma    Age 34 F
C/O: fever 3 days, cough, giddiness
Diagnosis: Viral URTI
Rx
1. Tab Paracetamol 500 mg 1-0-1 x 3 days after food
2. Cap. Amoxicillin 500 mg 1-1-1 x 5 days
3. Syp Ambrodil 5 ml BD x 5 days
Adv: CBC, steam inhalation
Less salt, daily walk
"""


def test_a_typed_prescription():
    rows = [(s.section, {k: v for k, v in s.values.items() if v})
            for s in parse_document(PRESCRIPTION, "prescription", HINTS)]  # fmt: skip
    assert rows == [
        ("date", {"date": "2024-03-14"}),
        ("symptoms", {"name": "Fever", "duration": "3 days"}),
        ("symptoms", {"name": "Cough"}),
        ("symptoms", {"name": "Giddiness"}),
        ("notes", {"text": "Diagnosis: Viral URTI"}),
        (
            "medicines",
            {
                "name": "Paracetamol 500 mg tablet",
                "frequency": "1-0-1",
                "timing": "After food",
                "duration": "3 days",
            },
        ),
        (
            "medicines",
            {"name": "Amoxicillin 500 mg capsule", "frequency": "1-1-1", "duration": "5 days"},
        ),
        (
            "medicines",
            {"name": "Syp Ambrodil", "dose": "5 ml", "frequency": "BD", "duration": "5 days"},
        ),
        ("tests", {"name": "Complete blood count (CBC)"}),
        ("precautions", {"name": "Steam inhalation"}),
        ("precautions", {"name": "Less salt"}),
        ("precautions", {"name": "Daily walk"}),
    ]


REPORT = """
Sunrise Diagnostics                       Reported: 02/11/2026
Patient: Asha Verma   Age: 34 Y   Sex: F
Test                     Result    Unit     Reference
Haemoglobin (Hb)         11.2      g/dL     12.0 - 15.0
Total WBC count          7,800     /cumm    4000 - 11000
Platelets: 2.4 lakh/cumm
Remarks: mild anaemia
"""


def test_a_typed_report_gives_its_date_and_each_result():
    rows = [(s.section, s.values) for s in parse_document(REPORT, "report", HINTS)]
    assert rows == [
        ("date", {"date": "2026-11-02"}),
        ("results", {"name": "Haemoglobin (Hb)", "text": "11.2 g/dL 12.0 - 15.0"}),
        ("results", {"name": "Total WBC count", "text": "7,800 /cumm 4000 - 11000"}),
        ("results", {"name": "Platelets", "text": "2.4 lakh/cumm"}),
    ]


def test_a_document_with_nothing_recognised_gives_nothing():
    assert parse_document("Thank you for visiting.\nGet well soon.", "other", HINTS) == []
