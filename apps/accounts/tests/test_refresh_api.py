from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken, UntypedToken

from apps.accounts.models import RefreshTokenSession, User
from apps.accounts.services.tokens import (
    issue_token_pair,
    rotate_refresh_token,
)

EMAIL = "refresh@example.com"
PASSWORD = "SecureTestPassword2026!"
IP_ADDRESS = "192.0.2.10"

TRUSTED_ORIGIN = "http://localhost:5173"
UNTRUSTED_ORIGIN = "https://untrusted.example.com"

COOKIE_NAME = "shopsphere_refresh"


@pytest.fixture
def api_client():
    client = APIClient()
    client.defaults["REMOTE_ADDR"] = IP_ADDRESS
    return client


@pytest.fixture
def refresh_url():
    return reverse("accounts:refresh_token")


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
def refresh_request_headers():
    return {
        "HTTP_ORIGIN": TRUSTED_ORIGIN,
        "HTTP_X_REFRESH_CSRF": "1",
    }


@pytest.fixture
def refresh_settings(settings):
    settings.REFRESH_TOKEN_ALLOWED_ORIGINS = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    return settings


def attach_refresh_cookie(client, raw_token):
    client.cookies[COOKIE_NAME] = raw_token


@pytest.mark.django_db
def test_refresh_succeeds_and_rotates_cookie(
    api_client,
    refresh_url,
    verified_user,
    refresh_request_headers,
    refresh_settings,
):
    original_pair = issue_token_pair(verified_user)
    original_refresh = RefreshToken(original_pair.refresh_token)

    attach_refresh_cookie(
        api_client,
        original_pair.refresh_token,
    )

    response = api_client.post(
        refresh_url,
        **refresh_request_headers,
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

    # The refresh token must never appear in the response body.
    assert "refresh" not in response.data
    assert original_pair.refresh_token not in str(response.data)

    refresh_cookie = response.cookies[COOKIE_NAME]

    assert refresh_cookie.value
    assert refresh_cookie.value != original_pair.refresh_token
    assert refresh_cookie["httponly"]
    assert refresh_cookie["samesite"] == "Lax"
    assert refresh_cookie["path"] == "/api/v1/accounts/"
    assert refresh_cookie["max-age"] == 604800

    new_refresh = RefreshToken(refresh_cookie.value)

    assert new_refresh["jti"] != original_refresh["jti"]
    assert new_refresh["family_id"] == original_refresh["family_id"]

    original_session = RefreshTokenSession.objects.get(
        jti=original_refresh["jti"],
    )

    assert original_session.revoked_at is not None
    assert original_session.replaced_by_jti == new_refresh["jti"]


@pytest.mark.django_db
def test_refresh_rejects_missing_cookie(
    api_client,
    refresh_url,
    refresh_request_headers,
    refresh_settings,
):
    response = api_client.post(
        refresh_url,
        **refresh_request_headers,
    )

    assert response.status_code == 401
    assert response.data == {
        "detail": "Authentication session is invalid or expired.",
    }


@pytest.mark.django_db
def test_refresh_rejects_malformed_token_and_clears_cookie(
    api_client,
    refresh_url,
    refresh_request_headers,
    refresh_settings,
):
    attach_refresh_cookie(api_client, "invalid-token")

    response = api_client.post(
        refresh_url,
        **refresh_request_headers,
    )

    assert response.status_code == 401
    assert response.cookies[COOKIE_NAME].value == ""
    assert response.cookies[COOKIE_NAME]["max-age"] == 0


@pytest.mark.django_db
def test_refresh_rejects_expired_token_and_clears_cookie(
    api_client,
    refresh_url,
    verified_user,
    refresh_request_headers,
    refresh_settings,
):
    token_pair = issue_token_pair(verified_user)

    expired_refresh = RefreshToken(token_pair.refresh_token)
    expired_refresh.set_exp(lifetime=timedelta(seconds=-1))

    attach_refresh_cookie(
        api_client,
        str(expired_refresh),
    )

    response = api_client.post(
        refresh_url,
        **refresh_request_headers,
    )

    assert response.status_code == 401
    assert response.cookies[COOKIE_NAME].value == ""


@pytest.mark.django_db
def test_refresh_rejects_untrusted_origin(
    api_client,
    refresh_url,
    verified_user,
    refresh_settings,
):
    token_pair = issue_token_pair(verified_user)

    attach_refresh_cookie(
        api_client,
        token_pair.refresh_token,
    )

    response = api_client.post(
        refresh_url,
        HTTP_ORIGIN=UNTRUSTED_ORIGIN,
        HTTP_X_REFRESH_CSRF="1",
    )

    assert response.status_code == 403

    # A rejected Origin must not rotate or revoke the session.
    session = RefreshTokenSession.objects.get(
        jti=RefreshToken(token_pair.refresh_token)["jti"],
    )

    assert session.revoked_at is None
    assert session.replaced_by_jti is None

    # A rejected Origin must not clear the legitimate cookie.
    assert COOKIE_NAME not in response.cookies


@pytest.mark.django_db
def test_refresh_rejects_missing_csrf_header(
    api_client,
    refresh_url,
    verified_user,
    refresh_settings,
):
    token_pair = issue_token_pair(verified_user)

    attach_refresh_cookie(
        api_client,
        token_pair.refresh_token,
    )

    response = api_client.post(
        refresh_url,
        HTTP_ORIGIN=TRUSTED_ORIGIN,
    )

    assert response.status_code == 403

    session = RefreshTokenSession.objects.get(
        jti=RefreshToken(token_pair.refresh_token)["jti"],
    )

    assert session.revoked_at is None


@pytest.mark.django_db
def test_refresh_rejects_incorrect_csrf_header(
    api_client,
    refresh_url,
    verified_user,
    refresh_settings,
):
    token_pair = issue_token_pair(verified_user)

    attach_refresh_cookie(
        api_client,
        token_pair.refresh_token,
    )

    response = api_client.post(
        refresh_url,
        HTTP_ORIGIN=TRUSTED_ORIGIN,
        HTTP_X_REFRESH_CSRF="incorrect",
    )

    assert response.status_code == 403


@pytest.mark.django_db
def test_refresh_rejects_missing_origin(
    api_client,
    refresh_url,
    verified_user,
    refresh_settings,
):
    token_pair = issue_token_pair(verified_user)

    attach_refresh_cookie(
        api_client,
        token_pair.refresh_token,
    )

    response = api_client.post(
        refresh_url,
        HTTP_X_REFRESH_CSRF="1",
    )

    assert response.status_code == 403


@pytest.mark.django_db
def test_refresh_reuse_revokes_entire_token_family(
    api_client,
    refresh_url,
    verified_user,
    refresh_request_headers,
    refresh_settings,
):
    original_pair = issue_token_pair(verified_user)

    # Rotate once, making the original refresh token obsolete.
    replacement_pair = rotate_refresh_token(
        original_pair.refresh_token,
    )

    attach_refresh_cookie(
        api_client,
        original_pair.refresh_token,
    )

    # Reusing the original token must trigger family revocation.
    response = api_client.post(
        refresh_url,
        **refresh_request_headers,
    )

    assert response.status_code == 401
    assert response.cookies[COOKIE_NAME].value == ""

    # Decode claims without triggering SimpleJWT's blacklist check.
    original_refresh = UntypedToken(original_pair.refresh_token)
    replacement_refresh = UntypedToken(replacement_pair.refresh_token)

    family_sessions = RefreshTokenSession.objects.filter(
        family_id=original_refresh["family_id"],
    )

    assert family_sessions.count() == 2
    assert not family_sessions.filter(
        revoked_at__isnull=True,
    ).exists()

    # Both the original and replacement tokens must be blacklisted.
    blacklisted_jtis = set(
        BlacklistedToken.objects.filter(
            token__jti__in=[
                original_refresh["jti"],
                replacement_refresh["jti"],
            ],
        ).values_list("token__jti", flat=True)
    )

    assert blacklisted_jtis == {
        original_refresh["jti"],
        replacement_refresh["jti"],
    }
