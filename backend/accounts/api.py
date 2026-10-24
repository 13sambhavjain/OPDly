from typing import Literal

from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.http import HttpRequest
from django.middleware.csrf import get_token
from ninja import Router, Schema, Status
from ninja.errors import HttpError
from ninja.utils import check_csrf

from .models import Role, User
from .security import nurse_auth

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
def me(request: HttpRequest):
    """The logged-in user, or null. Also sets the CSRF cookie the web app sends back."""
    get_token(request)
    if not request.user.is_authenticated:
        return None
    return me_out(request.user)


@router.post("/login", response=MeOut, auth=None)
def login_view(request: HttpRequest, data: LoginIn):
    if check_csrf(request) is not None:
        raise HttpError(403, "CSRF check failed. Reload the page and try again.")
    user = authenticate(request, username=data.username, password=data.password)
    if user is None:
        raise HttpError(401, "Wrong username or password.")
    if user.clinic_id is None or not user.has_role(Role.NURSE):
        raise HttpError(403, "This account can't use the clinic app.")
    login(request, user)
    return me_out(user)


@router.post("/logout", response={204: None}, auth=nurse_auth)
def logout_view(request: HttpRequest):
    logout(request)
    return Status(204, None)


@router.post("/logout-other-devices", response={204: None}, auth=nurse_auth)
def logout_other_devices(request: HttpRequest):
    """For a lost phone: end every session of this user except the current one."""
    user: User = request.auth
    user.session_epoch += 1
    user.save(update_fields=["session_epoch"])
    update_session_auth_hash(request, user)
    return Status(204, None)
