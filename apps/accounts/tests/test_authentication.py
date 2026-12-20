import pytest
from django.utils import timezone

from apps.accounts.models import LoginThrottle, User
from apps.accounts.services.authentication import (
    AuthenticationError,
    LoginThrottledError,
    authenticate_customer,
)
from apps.accounts.services.login_throttle import record_failed_login

EMAIL = "customer@example.com"
PASSWORD = "SecureTestPassword2026!"
IP_ADDRESS = "192.0.2.10"


@pytest.fixture
def verified_user(db):
    user = User.objects.create_user(
        email=EMAIL,
        password=PASSWORD,
        is_active=True,
    )
    user.email_verified_at = timezone.now()
    user.save(update_fields=["email_verified_at"])

    return user


@pytest.fixture
def throttle_settings(settings):
    settings.LOGIN_THROTTLE_WINDOW_SECONDS = 900
    settings.LOGIN_THROTTLE_EMAIL_MAX_ATTEMPTS = 5
    settings.LOGIN_THROTTLE_IP_MAX_ATTEMPTS = 20
    settings.LOGIN_THROTTLE_EMAIL_LOCKOUT_SECONDS = 900
    settings.LOGIN_THROTTLE_IP_LOCKOUT_SECONDS = 900

    return settings


@pytest.mark.django_db
def test_customer_can_authenticate_with_valid_credentials(verified_user):
    authenticated_user = authenticate_customer(
        email=EMAIL,
        password=PASSWORD,
        ip_address=IP_ADDRESS,
    )

    assert authenticated_user.pk == verified_user.pk


@pytest.mark.django_db
def test_email_is_normalized_during_authentication(verified_user):
    authenticated_user = authenticate_customer(
        email="  CUSTOMER@EXAMPLE.COM  ",
        password=PASSWORD,
        ip_address=IP_ADDRESS,
    )

    assert authenticated_user.pk == verified_user.pk


@pytest.mark.django_db
def test_incorrect_password_returns_generic_error(verified_user):
    with pytest.raises(AuthenticationError, match="Invalid email or password"):
        authenticate_customer(
            email=EMAIL,
            password="IncorrectPassword123!",
            ip_address=IP_ADDRESS,
        )

    assert LoginThrottle.objects.count() == 2


@pytest.mark.django_db
def test_unknown_email_returns_generic_error():
    with pytest.raises(AuthenticationError, match="Invalid email or password"):
        authenticate_customer(
            email="unknown@example.com",
            password=PASSWORD,
            ip_address=IP_ADDRESS,
        )

    assert LoginThrottle.objects.count() == 2


@pytest.mark.django_db
def test_inactive_user_cannot_authenticate():
    User.objects.create_user(
        email=EMAIL,
        password=PASSWORD,
        is_active=False,
    )

    with pytest.raises(AuthenticationError, match="Invalid email or password"):
        authenticate_customer(
            email=EMAIL,
            password=PASSWORD,
            ip_address=IP_ADDRESS,
        )


@pytest.mark.django_db
def test_unverified_user_cannot_authenticate():
    User.objects.create_user(
        email=EMAIL,
        password=PASSWORD,
        is_active=True,
    )

    with pytest.raises(AuthenticationError, match="Invalid email or password"):
        authenticate_customer(
            email=EMAIL,
            password=PASSWORD,
            ip_address=IP_ADDRESS,
        )

    assert LoginThrottle.objects.count() == 2


@pytest.mark.django_db
def test_throttled_email_is_rejected(throttle_settings):
    for _ in range(5):
        record_failed_login(EMAIL, IP_ADDRESS)

    with pytest.raises(LoginThrottledError):
        authenticate_customer(
            email=EMAIL,
            password=PASSWORD,
            ip_address=IP_ADDRESS,
        )


@pytest.mark.django_db
def test_throttled_ip_is_rejected(throttle_settings):
    for attempt in range(20):
        record_failed_login(
            f"customer{attempt}@example.com",
            IP_ADDRESS,
        )

    with pytest.raises(LoginThrottledError):
        authenticate_customer(
            email=EMAIL,
            password=PASSWORD,
            ip_address=IP_ADDRESS,
        )


@pytest.mark.django_db
def test_successful_authentication_clears_previous_failures(
    verified_user,
):
    record_failed_login(EMAIL, IP_ADDRESS)

    assert LoginThrottle.objects.count() == 2

    authenticate_customer(
        email=EMAIL,
        password=PASSWORD,
        ip_address=IP_ADDRESS,
    )

    assert LoginThrottle.objects.count() == 0


@pytest.mark.django_db
def test_successful_authentication_does_not_leave_throttle_records(
    verified_user,
):
    authenticate_customer(
        email=EMAIL,
        password=PASSWORD,
        ip_address=IP_ADDRESS,
    )

    assert LoginThrottle.objects.count() == 0


def test_invalid_email_type_is_rejected():
    with pytest.raises(AuthenticationError):
        authenticate_customer(
            email=None,
            password=PASSWORD,
            ip_address=IP_ADDRESS,
        )


def test_invalid_ip_is_rejected():
    with pytest.raises(ValueError, match="client IP"):
        authenticate_customer(
            email=EMAIL,
            password=PASSWORD,
            ip_address=" ",
        )


@pytest.mark.django_db
def test_malformed_email_returns_generic_error():
    with pytest.raises(AuthenticationError, match="Invalid email or password"):
        authenticate_customer(
            email="not-an-email",
            password=PASSWORD,
            ip_address=IP_ADDRESS,
        )

    assert LoginThrottle.objects.count() == 0


@pytest.mark.django_db
def test_email_with_different_capitalization_authenticates(
    verified_user,
):
    authenticated_user = authenticate_customer(
        email="CUSTOMER@EXAMPLE.COM",
        password=PASSWORD,
        ip_address=IP_ADDRESS,
    )

    assert authenticated_user.pk == verified_user.pk
