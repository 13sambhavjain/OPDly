from typing import Literal

from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.http import HttpRequest, HttpResponse
from django.middleware.csrf import get_token
from ninja import Field, Router, Schema, Status
from ninja.errors import HttpError
from ninja.utils import check_csrf

from activity.log import record, remember_device

from .models import Role, User
from .security import doctor_auth, nurse_auth

router = Router(tags=["auth"])

RoleName = Literal["patient", "nurse", "doctor"]


class ClinicOut(Schema):
    name: str
    slug: str


class MeOut(Schema):
    id: int
    username: str
    display_name: str
    role: RoleName
    clinic: ClinicOut | None


class LoginIn(Schema):
    username: str
    password: str


def role_name(role: int) -> RoleName:
    return Role(role).name.lower()  # type: ignore[return-value]


def me_out(user: User) -> MeOut:
    clinic = user.clinic
    return MeOut(
        id=user.pk,
        username=user.username,
        display_name=user.display_name,
        role=role_name(user.role),
        clinic=ClinicOut(name=clinic.name, slug=clinic.slug) if clinic else None,
    )


@router.get("/me", response=MeOut | None, auth=None)
def me(request: HttpRequest, response: HttpResponse):
    """The logged-in user, or null. Also sets the CSRF cookie the web app sends back,
    and the device's ID for the activity log if a login from before it has none."""
    get_token(request)
    if not request.user.is_authenticated:
        return None
    remember_device(request, response)
    return me_out(request.user)


@router.post("/login", response=MeOut, auth=None)
def login_view(request: HttpRequest, data: LoginIn, response: HttpResponse):
    if check_csrf(request) is not None:
        raise HttpError(403, "CSRF check failed. Reload the page and try again.")
    user = authenticate(request, username=data.username, password=data.password)
    if user is None:
        _failed_login(request, data.username)
        raise HttpError(401, "Wrong username or password.")
    if user.clinic_id is None or not user.has_role(Role.NURSE):
        raise HttpError(403, "This account can't use the clinic app.")
    login(request, user)
    remember_device(request, response)
    record(request, "login", user=user)
    return me_out(user)


def _failed_login(request: HttpRequest, username: str) -> None:
    """A wrong password for a real clinic account goes in the log, to show attempts on it.

    A username nobody has isn't logged: it could be a password typed in the wrong box.
    (Ninja turns the error that follows into a response, so the request still commits.)
    """
    user = User.objects.filter(username=username, clinic__isnull=False, is_active=True).first()
    if user is not None:
        record(request, "login_failed", user=user)


@router.post("/logout", response={204: None}, auth=nurse_auth)
def logout_view(request: HttpRequest):
    # While the login is still there to name who it was.
    record(request, "logout")
    logout(request)
    return Status(204, None)


@router.post("/logout-other-devices", response={204: None}, auth=nurse_auth)
def logout_other_devices(request: HttpRequest):
    """For a lost phone: end every session of this user except the current one."""
    user: User = request.auth
    user.session_epoch += 1
    user.save(update_fields=["session_epoch"])
    update_session_auth_hash(request, user)
    record(request, "logout_others")
    return Status(204, None)


class PrintDetailsOut(Schema):
    """A doctor's details on prescriptions and receipts (requirements §8)."""

    # As typed. Empty: "Dr." and the user's name are printed.
    print_name: str
    # What is printed.
    name_on_prints: str
    qualifications: str
    registration_number: str
    # The doctor's choice. The law requires the number, so it is printed by default.
    print_registration: bool


class PrintDetailsIn(Schema):
    print_name: str = Field(default="", max_length=100)
    qualifications: str = Field(default="", max_length=150)
    registration_number: str = Field(default="", max_length=60)
    print_registration: bool = True


def _print_details(user: User) -> PrintDetailsOut:
    return PrintDetailsOut(
        print_name=user.print_name,
        name_on_prints=user.name_on_prints,
        qualifications=user.qualifications,
        registration_number=user.registration_number,
        print_registration=user.print_registration,
    )


@router.get("/me/print-details", response=PrintDetailsOut, auth=doctor_auth)
def print_details(request: HttpRequest):
    return _print_details(request.auth)


@router.put("/me/print-details", response=PrintDetailsOut, auth=doctor_auth)
def set_print_details(request: HttpRequest, data: PrintDetailsIn):
    """The logged-in doctor's own details. Each doctor fills in their own."""
    user: User = request.auth
    before = _print_details(user).model_dump()
    user.print_name = " ".join(data.print_name.split())
    user.qualifications = " ".join(data.qualifications.split())
    user.registration_number = " ".join(data.registration_number.split())
    user.print_registration = data.print_registration
    user.save(
        update_fields=["print_name", "qualifications", "registration_number", "print_registration"]
    )
    out = _print_details(user)
    fields = [f for f in PrintDetailsIn.model_fields if before[f] != getattr(out, f)]
    if fields:
        record(request, "print_details", fields=fields)
    return out
