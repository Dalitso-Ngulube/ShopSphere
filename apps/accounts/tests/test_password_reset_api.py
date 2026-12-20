import hashlib
from datetime import timedelta

import pytest
from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import PasswordResetToken, RefreshTokenSession, User
from apps.accounts.services.tokens import issue_token_pair

EMAIL = "password-reset@example.com"
PASSWORD = "SecureTestPassword2026!"
NEW_PASSWORD = "NewSecurePassword2026!"
IP_ADDRESS = "192.0.2.10"


@pytest.fixture(autouse=True)
def clear_throttle_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def api_client():
    client = APIClient()
    client.defaults["REMOTE_ADDR"] = IP_ADDRESS
    return client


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
def password_reset_url():
    return reverse("accounts:password_reset")


@pytest.fixture
def password_reset_confirm_url():
    return reverse("accounts:password_reset_confirm")


def create_reset_token(user, raw_token="valid-password-reset-token"):
    """Create a reset token using only its digest in the database."""
    return PasswordResetToken.objects.create(
        user=user,
        token_digest=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
        expires_at=timezone.now() + timedelta(minutes=30),
    )


@pytest.mark.django_db
def test_password_reset_request_returns_generic_response_for_existing_and_unknown_accounts(
    api_client,
    password_reset_url,
    verified_user,
):
    existing_response = api_client.post(
        password_reset_url,
        {"email": verified_user.email},
        format="json",
    )

    unknown_response = api_client.post(
        password_reset_url,
        {"email": "unknown@example.com"},
        format="json",
    )

    assert existing_response.status_code == 200
    assert unknown_response.status_code == 200

    assert existing_response.data == unknown_response.data

    assert existing_response.data == {
        "detail": (
            "If an account exists with that email address, "
            "password-reset instructions will be sent."
        )
    }


@pytest.mark.django_db
@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_password_reset_request_sends_email_and_stores_only_token_digest(
    api_client,
    password_reset_url,
    verified_user,
):
    response = api_client.post(
        password_reset_url,
        {"email": verified_user.email},
        format="json",
    )

    assert response.status_code == 200

    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [verified_user.email]
    assert "Reset your ShopSphere password" in mail.outbox[0].subject

    reset_token = PasswordResetToken.objects.get(user=verified_user)

    raw_token = (
        mail.outbox[0]
        .body.split(
            "Use the following link token to reset your password:\n\n",
            maxsplit=1,
        )[1]
        .split("\n\n", maxsplit=1)[0]
    )

    expected_digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    assert reset_token.token_digest == expected_digest
    assert reset_token.token_digest != raw_token
    assert len(reset_token.token_digest) == 64


@pytest.mark.django_db
def test_password_reset_request_does_not_send_email_for_unverified_user(
    api_client,
    password_reset_url,
    db,
):
    user = User.objects.create_user(
        email="unverified@example.com",
        password=PASSWORD,
        is_active=True,
    )

    response = api_client.post(
        password_reset_url,
        {"email": user.email},
        format="json",
    )

    assert response.status_code == 200
    assert len(mail.outbox) == 0
    assert PasswordResetToken.objects.filter(user=user).count() == 0


@pytest.mark.django_db
def test_password_reset_request_rejects_invalid_email(
    api_client,
    password_reset_url,
):
    response = api_client.post(
        password_reset_url,
        {"email": "not-an-email"},
        format="json",
    )

    assert response.status_code == 400


@pytest.mark.django_db
def test_password_reset_confirmation_changes_password(
    api_client,
    password_reset_confirm_url,
    verified_user,
):
    raw_token = "valid-password-reset-token"
    reset_token = create_reset_token(verified_user, raw_token)

    response = api_client.post(
        password_reset_confirm_url,
        {
            "token": raw_token,
            "new_password": NEW_PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 200

    verified_user.refresh_from_db()

    assert verified_user.check_password(NEW_PASSWORD)
    assert not verified_user.check_password(PASSWORD)

    reset_token.refresh_from_db()
    assert reset_token.consumed_at is not None


@pytest.mark.django_db
def test_password_reset_confirmation_rejects_invalid_token(
    api_client,
    password_reset_confirm_url,
):
    response = api_client.post(
        password_reset_confirm_url,
        {
            "token": "invalid-token",
            "new_password": NEW_PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 400


@pytest.mark.django_db
def test_password_reset_confirmation_rejects_expired_token(
    api_client,
    password_reset_confirm_url,
    verified_user,
):
    raw_token = "expired-password-reset-token"

    reset_token = PasswordResetToken.objects.create(
        user=verified_user,
        token_digest=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
        expires_at=timezone.now() - timedelta(seconds=1),
    )

    response = api_client.post(
        password_reset_confirm_url,
        {
            "token": raw_token,
            "new_password": NEW_PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 400

    verified_user.refresh_from_db()
    reset_token.refresh_from_db()

    assert verified_user.check_password(PASSWORD)
    assert reset_token.consumed_at is None


@pytest.mark.django_db
def test_password_reset_confirmation_rejects_reused_token(
    api_client,
    password_reset_confirm_url,
    verified_user,
):
    raw_token = "reusable-password-reset-token"
    create_reset_token(verified_user, raw_token)

    first_response = api_client.post(
        password_reset_confirm_url,
        {
            "token": raw_token,
            "new_password": NEW_PASSWORD,
        },
        format="json",
    )

    second_response = api_client.post(
        password_reset_confirm_url,
        {
            "token": raw_token,
            "new_password": "AnotherSecurePassword2026!",
        },
        format="json",
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 400

    verified_user.refresh_from_db()

    assert verified_user.check_password(NEW_PASSWORD)


@pytest.mark.django_db
def test_password_reset_confirmation_rejects_weak_password(
    api_client,
    password_reset_confirm_url,
    verified_user,
):
    raw_token = "weak-password-reset-token"
    create_reset_token(verified_user, raw_token)

    response = api_client.post(
        password_reset_confirm_url,
        {
            "token": raw_token,
            "new_password": "password",
        },
        format="json",
    )

    assert response.status_code == 400

    verified_user.refresh_from_db()

    assert verified_user.check_password(PASSWORD)


@pytest.mark.django_db
def test_password_reset_confirmation_revokes_all_refresh_sessions(
    api_client,
    password_reset_confirm_url,
    verified_user,
):
    first_pair = issue_token_pair(verified_user)
    second_pair = issue_token_pair(verified_user)

    first_refresh = RefreshToken(first_pair.refresh_token)
    second_refresh = RefreshToken(second_pair.refresh_token)

    create_reset_token(
        verified_user,
        "session-revocation-reset-token",
    )

    response = api_client.post(
        password_reset_confirm_url,
        {
            "token": "session-revocation-reset-token",
            "new_password": NEW_PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 200

    sessions = RefreshTokenSession.objects.filter(
        user=verified_user,
    )

    assert sessions.count() == 2
    assert not sessions.filter(revoked_at__isnull=True).exists()

    blacklisted_jtis = set(
        BlacklistedToken.objects.filter(
            token__jti__in=[
                first_refresh["jti"],
                second_refresh["jti"],
            ],
        ).values_list("token__jti", flat=True)
    )

    assert blacklisted_jtis == {
        first_refresh["jti"],
        second_refresh["jti"],
    }


@pytest.mark.django_db
def test_password_reset_request_endpoint_enforces_throttle(
    api_client,
    password_reset_url,
):
    payload = {"email": "unknown@example.com"}

    for _ in range(5):
        response = api_client.post(
            password_reset_url,
            payload,
            format="json",
        )
        assert response.status_code == 200

    response = api_client.post(
        password_reset_url,
        payload,
        format="json",
    )

    assert response.status_code == 429


@pytest.mark.django_db
def test_password_reset_confirmation_endpoint_enforces_throttle(
    api_client,
    password_reset_confirm_url,
):
    payload = {
        "token": "invalid-token",
        "new_password": NEW_PASSWORD,
    }

    for _ in range(10):
        response = api_client.post(
            password_reset_confirm_url,
            payload,
            format="json",
        )
        assert response.status_code == 400

    response = api_client.post(
        password_reset_confirm_url,
        payload,
        format="json",
    )

    assert response.status_code == 429
