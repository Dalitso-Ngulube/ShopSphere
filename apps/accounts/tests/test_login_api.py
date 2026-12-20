import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import LoginThrottle, User
from apps.accounts.services.login_throttle import record_failed_login

EMAIL = "customer@example.com"
PASSWORD = "SecureTestPassword2026!"
IP_ADDRESS = "192.0.2.10"


@pytest.fixture
def api_client():
    client = APIClient()
    client.defaults["REMOTE_ADDR"] = IP_ADDRESS
    client.defaults["HTTP_ORIGIN"] = "http://localhost:5173"
    client.defaults["HTTP_X_REFRESH_CSRF"] = "1"
    return client


@pytest.fixture
def login_url():
    return reverse("accounts:login")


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
def test_login_succeeds_with_valid_credentials(
    api_client,
    login_url,
    verified_user,
):
    response = api_client.post(
        login_url,
        {
            "email": EMAIL,
            "password": PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 200

    assert set(response.data) == {
        "access",
        "expires_in",
        "token_type",
    }
    assert response.data["access"]
    assert response.data["expires_in"] == 600
    assert response.data["token_type"] == "Bearer"

    refresh_cookie = response.cookies["shopsphere_refresh"]
    assert refresh_cookie.value
    assert refresh_cookie["httponly"]
    assert refresh_cookie["samesite"] == "Lax"
    assert refresh_cookie["path"] == "/api/v1/accounts/"
    assert refresh_cookie["max-age"] == 604800


@pytest.mark.django_db
def test_login_normalizes_email(
    api_client,
    login_url,
    verified_user,
):
    response = api_client.post(
        login_url,
        {
            "email": " CUSTOMER@EXAMPLE.COM ",
            "password": PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 200


@pytest.mark.django_db
@pytest.mark.parametrize(
    "email",
    [
        EMAIL,
        "unknown@example.com",
    ],
)
def test_invalid_credentials_have_same_generic_response(
    api_client,
    login_url,
    verified_user,
    email,
):
    response = api_client.post(
        login_url,
        {
            "email": email,
            "password": "IncorrectPassword123!",
        },
        format="json",
    )

    assert response.status_code == 401
    assert response.data == {
        "detail": "Invalid email or password.",
    }


@pytest.mark.django_db
def test_unverified_account_cannot_login(
    api_client,
    login_url,
):
    User.objects.create_user(
        email=EMAIL,
        password=PASSWORD,
        is_active=False,
    )

    response = api_client.post(
        login_url,
        {
            "email": EMAIL,
            "password": PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 401
    assert response.data == {
        "detail": "Invalid email or password.",
    }


@pytest.mark.django_db
def test_inactive_account_cannot_login(
    api_client,
    login_url,
):
    user = User.objects.create_user(
        email=EMAIL,
        password=PASSWORD,
        is_active=True,
    )

    user.email_verified_at = timezone.now()
    user.is_active = False
    user.save(update_fields=["email_verified_at", "is_active"])

    response = api_client.post(
        login_url,
        {
            "email": EMAIL,
            "password": PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 401


@pytest.mark.django_db
def test_login_records_failed_attempt(
    api_client,
    login_url,
):
    response = api_client.post(
        login_url,
        {
            "email": EMAIL,
            "password": "IncorrectPassword123!",
        },
        format="json",
    )

    assert response.status_code == 401
    assert LoginThrottle.objects.count() == 2


@pytest.mark.django_db
def test_login_rejects_throttled_email(
    api_client,
    login_url,
    throttle_settings,
):
    for _ in range(5):
        record_failed_login(EMAIL, IP_ADDRESS)

    response = api_client.post(
        login_url,
        {
            "email": EMAIL,
            "password": PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 429
    assert response.data == {
        "detail": "Invalid email or password.",
    }


@pytest.mark.django_db
def test_login_rejects_throttled_ip(
    api_client,
    login_url,
    throttle_settings,
):
    for attempt in range(20):
        record_failed_login(
            f"customer{attempt}@example.com",
            IP_ADDRESS,
        )

    response = api_client.post(
        login_url,
        {
            "email": EMAIL,
            "password": PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 429


@pytest.mark.django_db
def test_successful_login_clears_throttle_records(
    api_client,
    login_url,
    verified_user,
):
    record_failed_login(EMAIL, IP_ADDRESS)

    assert LoginThrottle.objects.count() == 2

    response = api_client.post(
        login_url,
        {
            "email": EMAIL,
            "password": PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 200
    assert LoginThrottle.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"email": EMAIL},
        {"password": PASSWORD},
        {"email": "invalid-email", "password": PASSWORD},
        {"email": EMAIL, "password": ""},
    ],
)
def test_login_rejects_invalid_payload(
    api_client,
    login_url,
    payload,
):
    response = api_client.post(
        login_url,
        payload,
        format="json",
    )

    assert response.status_code == 400


@pytest.mark.django_db
def test_login_does_not_trust_forwarded_ip_header(
    api_client,
    login_url,
):
    api_client.defaults["HTTP_X_FORWARDED_FOR"] = "203.0.113.99"

    response = api_client.post(
        login_url,
        {
            "email": EMAIL,
            "password": "IncorrectPassword123!",
        },
        format="json",
    )

    assert response.status_code == 401

    ip_throttle = LoginThrottle.objects.get(
        scope=LoginThrottle.Scope.IP,
    )

    assert ip_throttle.key_digest != "203.0.113.99"


@pytest.mark.django_db
def test_login_rejects_untrusted_origin(
    api_client,
    login_url,
    verified_user,
):
    response = api_client.post(
        login_url,
        {
            "email": EMAIL,
            "password": PASSWORD,
        },
        format="json",
        HTTP_ORIGIN="https://untrusted.example.com",
    )

    assert response.status_code == 403
    assert not response.cookies
    assert LoginThrottle.objects.count() == 0


@pytest.mark.django_db
def test_login_rejects_missing_csrf_header(
    api_client,
    login_url,
    verified_user,
):
    response = api_client.post(
        login_url,
        {
            "email": EMAIL,
            "password": PASSWORD,
        },
        format="json",
        HTTP_X_REFRESH_CSRF="",
    )

    assert response.status_code == 403
    assert not response.cookies
    assert LoginThrottle.objects.count() == 0


@pytest.mark.django_db
def test_login_rejects_missing_origin(
    api_client,
    login_url,
    verified_user,
):
    response = api_client.post(
        login_url,
        {
            "email": EMAIL,
            "password": PASSWORD,
        },
        format="json",
        HTTP_ORIGIN="",
    )

    assert response.status_code == 403
    assert not response.cookies
    assert LoginThrottle.objects.count() == 0
