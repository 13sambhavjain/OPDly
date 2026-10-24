"""Who may call an endpoint.

Staff log in with a Django session cookie. Every write needs the CSRF token
as well, which Ninja checks for cookie-based auth.
"""

from django.http import HttpRequest
from ninja.errors import HttpError
from ninja.security import SessionAuth

from .models import Role, User


class RoleAuth(SessionAuth):
    def __init__(self, min_role: Role):
        super().__init__()
        self.min_role = min_role

    def authenticate(self, request: HttpRequest, key: str | None) -> User | None:
        user = request.user
        if not user.is_authenticated:
            return None
        if user.clinic_id is None or not user.has_role(self.min_role):
            raise HttpError(403, "You don't have permission to do this.")
        return user


nurse_auth = RoleAuth(Role.NURSE)
doctor_auth = RoleAuth(Role.DOCTOR)
