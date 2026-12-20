from django.contrib.auth import authenticate
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import User
from apps.accounts.services.login_throttle import (
    clear_login_throttle,
    is_login_throttled,
    record_failed_login,
)


class AuthenticationError(Exception):
    """Raised when customer authentication fails."""


class LoginThrottledError(AuthenticationError):
    """Raised when an email address or IP is locked out."""


GENERIC_AUTHENTICATION_ERROR = _("Invalid email or password.")


def authenticate_customer(
    *,
    email: str,
    password: str,
    ip_address: str,
) -> User:
    """
    Authenticate a customer using email and password.

    Failed attempts are recorded against both the email and IP.
    Successful authentication clears both throttle records.

    Authentication failures deliberately use a generic error message.
    """
    if not isinstance(email, str) or not isinstance(password, str):
        raise AuthenticationError(GENERIC_AUTHENTICATION_ERROR)

    if not isinstance(ip_address, str) or not ip_address.strip():
        raise ValueError("A valid client IP address is required.")

    normalized_email = User.objects.normalize_email(email)

    if not normalized_email or not password:
        raise AuthenticationError(GENERIC_AUTHENTICATION_ERROR)

    try:
        validate_email(normalized_email)
    except ValidationError as exc:
        raise AuthenticationError(GENERIC_AUTHENTICATION_ERROR) from exc

    if is_login_throttled(normalized_email, ip_address):
        raise LoginThrottledError(GENERIC_AUTHENTICATION_ERROR)

    user = authenticate(
        username=normalized_email,
        password=password,
    )

    if user is None or not user.is_active or not user.is_email_verified:
        record_failed_login(normalized_email, ip_address)
        raise AuthenticationError(GENERIC_AUTHENTICATION_ERROR)

    clear_login_throttle(normalized_email, ip_address)

    return user
