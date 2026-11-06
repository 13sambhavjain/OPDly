from datetime import time

import pytest
from django.core.exceptions import ValidationError

from clinics.models import Clinic


def test_empty_settings_use_defaults():
    settings = Clinic(name="A", slug="a").get_settings()
    assert settings.patient_form.phone_required is False
    assert settings.patient_id_prefix == "P"
    assert settings.queue.opd_hours["mon"][0].start == time(9, 0)
    assert settings.queue.opd_hours["sun"] == []
    assert settings.queue.reset_times == []


def test_partial_override_keeps_other_defaults():
    clinic = Clinic(name="A", slug="a", settings={"queue": {"reset_times": ["14:00"]}})
    settings = clinic.get_settings()
    assert settings.queue.reset_times == [time(14, 0)]
    assert settings.queue.opd_hours["mon"][0].start == time(9, 0)
    assert settings.patient_form.phone_required is False


def test_invalid_settings_fail_validation():
    clinic = Clinic(
        name="A",
        slug="a",
        settings={"queue": {"opd_hours": {"mon": [{"start": "13:00", "end": "09:00"}]}}},
    )
    with pytest.raises(ValidationError):
        clinic.clean()


def test_unknown_weekday_fails_validation():
    clinic = Clinic(name="A", slug="a", settings={"queue": {"opd_hours": {"monday": []}}})
    with pytest.raises(ValidationError):
        clinic.clean()


def test_default_fields_and_lists():
    settings = Clinic(name="A", slug="a").get_settings()
    assert [f.key for f in settings.extra_fields.visit] == [
        "weight",
        "temperature",
        "pulse",
        "bp",
        "spo2",
    ]
    pregnancy = settings.lists.condition("pregnancy")
    assert pregnancy.fields[0].calculation == "pregnancy"
    assert settings.lists.condition("") is None


def _number(key: str, units: list[dict]) -> dict:
    return {"key": key, "label": key.upper(), "type": "number", "units": units}


def test_units_that_convert_can_be_offered_together():
    field = _number("a", [{"unit": "kg"}, {"unit": "lb"}, {"unit": "g"}])
    settings = Clinic(name="A", slug="a", settings={"extra_fields": {"visit": [field]}})
    assert [u.unit for u in settings.get_settings().extra_fields.visit[0].units] == [
        "kg",
        "lb",
        "g",
    ]


@pytest.mark.parametrize(
    "overrides",
    [
        # Two fields with one key.
        {"extra_fields": {"visit": [{"key": "a", "label": "A"}, {"key": "a", "label": "B"}]}},
        # Keys are lower-case words, so they can be stored safely.
        {"extra_fields": {"visit": [{"key": "Weight", "label": "Weight"}]}},
        # A choice field without options.
        {"extra_fields": {"patient": [{"key": "a", "label": "A", "type": "choice"}]}},
        # A range on a text field, or an upside-down range.
        {"extra_fields": {"visit": [{"key": "a", "label": "A", "min_value": 1}]}},
        {
            "extra_fields": {
                "visit": [
                    {"key": "a", "label": "A", "type": "number", "min_value": 5, "max_value": 1}
                ]
            }
        },
        # The pregnancy calculation needs a date, and belongs on a condition.
        {
            "lists": {
                "conditions": [
                    {
                        "key": "p",
                        "label": "P",
                        "fields": [{"key": "lmp", "label": "LMP", "calculation": "pregnancy"}],
                    }
                ]
            }
        },
        {
            "extra_fields": {
                "visit": [
                    {"key": "lmp", "label": "LMP", "type": "date", "calculation": "pregnancy"}
                ]
            }
        },
        # Two conditions with one key.
        {"lists": {"conditions": [{"key": "a", "label": "A"}, {"key": "a", "label": "B"}]}},
        # Units that OPDly can't convert between, or one listed twice.
        {"extra_fields": {"visit": [_number("a", [{"unit": "kg"}, {"unit": "/min"}])]}},
        {"extra_fields": {"visit": [_number("a", [{"unit": "kg"}, {"unit": "kg"}])]}},
        # With units, each unit has its own range.
        {"extra_fields": {"visit": [{**_number("a", [{"unit": "kg"}]), "min_value": 1}]}},
        {
            "extra_fields": {
                "visit": [_number("a", [{"unit": "kg", "min_value": 5, "max_value": 1}])]
            }
        },
        # A text field shows at most one unit, without a range.
        {
            "extra_fields": {
                "visit": [{"key": "a", "label": "A", "units": [{"unit": "a"}, {"unit": "b"}]}]
            }
        },
        {
            "extra_fields": {
                "visit": [{"key": "a", "label": "A", "units": [{"unit": "a", "max_value": 1}]}]
            }
        },
    ],
)
def test_invalid_fields_and_lists_fail_validation(overrides):
    with pytest.raises(ValidationError):
        Clinic(name="A", slug="a", settings=overrides).clean()
