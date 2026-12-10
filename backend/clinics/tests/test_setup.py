"""Setting up a server: the health check, the first clinic, and keeping demo logins off it."""

from io import StringIO

import pytest
from django.core.management import CommandError, call_command

from accounts.models import Role, User
from clinics.models import Clinic
from medicines.models import Drug
from queues.models import Queue


def test_health_says_the_database_answers(anon):
    response = anon.get_json("/health")
    assert response.status_code == 200
    assert response.data["database"] is True


@pytest.fixture
def password(monkeypatch):
    answers = iter(["a-long-clinic-password-42", "a-long-clinic-password-42"])
    monkeypatch.setattr(
        "clinics.management.commands.setup_clinic.getpass", lambda prompt: next(answers)
    )


def test_setup_clinic_makes_a_clinic_a_queue_and_a_doctor(db, password, anon):
    out = StringIO()
    call_command(
        "setup_clinic",
        name="Sharma Clinic",
        doctor="drsharma",
        doctor_name="Anil Sharma",
        prefix="SC",
        starter_lists=True,
        stdout=out,
    )
    clinic = Clinic.objects.get(slug="sharma-clinic")
    assert clinic.get_settings().patient_id_prefix == "SC"
    assert Queue.objects.filter(clinic=clinic, service="OPD").exists()
    doctor = User.objects.get(username="drsharma")
    assert (doctor.clinic, doctor.role, doctor.first_name) == (clinic, Role.DOCTOR, "Anil")
    assert not doctor.is_staff and not doctor.is_superuser
    assert Drug.objects.filter(clinic=clinic).exists()
    assert "/join/sharma-clinic" in out.getvalue()
    response = anon.post_json(
        "/auth/login", {"username": "drsharma", "password": "a-long-clinic-password-42"}
    )
    assert response.status_code == 200


def test_setup_clinic_refuses_a_slug_or_username_in_use(db, password, clinic, doctor):
    with pytest.raises(CommandError, match="slug"):
        call_command("setup_clinic", name="Again", slug=clinic.slug, doctor="someone")
    with pytest.raises(CommandError, match="taken"):
        call_command("setup_clinic", name="New", doctor=doctor.username)


def test_setup_clinic_refuses_a_weak_password(db, monkeypatch):
    monkeypatch.setattr(
        "clinics.management.commands.setup_clinic.getpass", lambda prompt: "12345678"
    )
    with pytest.raises(CommandError, match="No password"):
        call_command("setup_clinic", name="Weak", doctor="weak", stderr=StringIO())
    assert not Clinic.objects.filter(slug="weak").exists()


def test_seed_demo_doesnt_run_without_debug(db, settings):
    settings.DEBUG = False
    with pytest.raises(CommandError, match="DJANGO_DEBUG"):
        call_command("seed_demo")
    assert not User.objects.filter(username="admin").exists()
