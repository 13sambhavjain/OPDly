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
