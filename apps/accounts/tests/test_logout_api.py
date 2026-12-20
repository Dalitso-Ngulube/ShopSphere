from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken, UntypedToken

from apps.accounts.models import RefreshTokenSession, User
from apps.accounts.services.tokens import issue_token_pair, rotate_refresh_token

EMAIL = "logout@example.com"
PASSWORD = "SecureTestPassword2026!"
IP_ADDRESS = "192.0.2.20"

TRUSTED_ORIGIN = "http://localhost:5173"
UNTRUSTED_ORIGIN = "https://untrusted.example.com"

COOKIE_NAME = "shopsphere_refresh"


@pytest.fixture
def api_client():
    client = APIClient()
    client.defaults["REMOTE_ADDR"] = IP_ADDRESS
    return client


@pytest.fixture
def logout_url():
    return reverse("accounts:logout")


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
def logout_request_headers():
    return {
        "HTTP_ORIGIN": TRUSTED_ORIGIN,
        "HTTP_X_REFRESH_CSRF": "1",
    }


@pytest.fixture
def logout_settings(settings):
    settings.REFRESH_TOKEN_ALLOWED_ORIGINS = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    return settings


def attach_refresh_cookie(client, raw_token):
    client.cookies[COOKIE_NAME] = raw_token


@pytest.mark.django_db
def test_logout_succeeds_and_clears_refresh_cookie(
    api_client,
    logout_url,
    verified_user,
    logout_request_headers,
    logout_settings,
):
    token_pair = issue_token_pair(verified_user)
    refresh_token = RefreshToken(token_pair.refresh_token)

    attach_refresh_cookie(
        api_client,
        token_pair.refresh_token,
    )

    response = api_client.post(
        logout_url,
        **logout_request_headers,
    )

    assert response.status_code == 200
    assert response.data == {
        "detail": "Logged out successfully.",
    }

    refresh_cookie = response.cookies[COOKIE_NAME]

    assert refresh_cookie.value == ""
    assert refresh_cookie["max-age"] == 0
    assert refresh_cookie["httponly"]
    assert refresh_cookie["samesite"] == "Lax"
    assert refresh_cookie["path"] == "/api/v1/accounts/"

    session = RefreshTokenSession.objects.get(
        jti=refresh_token["jti"],
    )

    assert session.revoked_at is not None

    assert BlacklistedToken.objects.filter(
        token__jti=refresh_token["jti"],
    ).exists()


@pytest.mark.django_db
def test_logout_prevents_refreshing_revoked_session(
    api_client,
    logout_url,
    refresh_url,
    verified_user,
    logout_request_headers,
    logout_settings,
):
    token_pair = issue_token_pair(verified_user)

    attach_refresh_cookie(
        api_client,
        token_pair.refresh_token,
    )

    logout_response = api_client.post(
        logout_url,
        **logout_request_headers,
    )

    assert logout_response.status_code == 200

    # Attempt to reuse the original token after logout.
    attach_refresh_cookie(
        api_client,
        token_pair.refresh_token,
    )

    refresh_response = api_client.post(
        refresh_url,
        **logout_request_headers,
    )

    assert refresh_response.status_code == 401
    assert refresh_response.cookies[COOKIE_NAME].value == ""


@pytest.mark.django_db
def test_logout_is_idempotent(
    api_client,
    logout_url,
    verified_user,
    logout_request_headers,
    logout_settings,
):
    token_pair = issue_token_pair(verified_user)

    attach_refresh_cookie(
        api_client,
        token_pair.refresh_token,
    )

    first_response = api_client.post(
        logout_url,
        **logout_request_headers,
    )

    assert first_response.status_code == 200

    second_response = api_client.post(
        logout_url,
        **logout_request_headers,
    )

    assert second_response.status_code == 200
    assert second_response.data == {
        "detail": "Logged out successfully.",
    }
    assert second_response.cookies[COOKIE_NAME].value == ""


@pytest.mark.django_db
def test_logout_succeeds_without_refresh_cookie(
    api_client,
    logout_url,
    logout_request_headers,
    logout_settings,
):
    response = api_client.post(
        logout_url,
        **logout_request_headers,
    )

    assert response.status_code == 200
    assert response.data == {
        "detail": "Logged out successfully.",
    }
    assert response.cookies[COOKIE_NAME].value == ""
    assert response.cookies[COOKIE_NAME]["max-age"] == 0


@pytest.mark.django_db
def test_logout_succeeds_with_malformed_refresh_token(
    api_client,
    logout_url,
    logout_request_headers,
    logout_settings,
):
    attach_refresh_cookie(
        api_client,
        "invalid-token",
    )

    response = api_client.post(
        logout_url,
        **logout_request_headers,
    )

    assert response.status_code == 200
    assert response.cookies[COOKIE_NAME].value == ""
    assert response.cookies[COOKIE_NAME]["max-age"] == 0


@pytest.mark.django_db
def test_logout_succeeds_with_expired_refresh_token(
    api_client,
    logout_url,
    verified_user,
    logout_request_headers,
    logout_settings,
):
    token_pair = issue_token_pair(verified_user)

    expired_refresh = RefreshToken(token_pair.refresh_token)
    expired_refresh.set_exp(lifetime=timedelta(seconds=-1))

    attach_refresh_cookie(
        api_client,
        str(expired_refresh),
    )

    response = api_client.post(
        logout_url,
        **logout_request_headers,
    )

    assert response.status_code == 200
    assert response.cookies[COOKIE_NAME].value == ""
    assert response.cookies[COOKIE_NAME]["max-age"] == 0


@pytest.mark.django_db
def test_logout_rejects_untrusted_origin_without_revoking_session(
    api_client,
    logout_url,
    verified_user,
    logout_settings,
):
    token_pair = issue_token_pair(verified_user)

    attach_refresh_cookie(
        api_client,
        token_pair.refresh_token,
    )

    response = api_client.post(
        logout_url,
        HTTP_ORIGIN=UNTRUSTED_ORIGIN,
        HTTP_X_REFRESH_CSRF="1",
    )

    assert response.status_code == 403
    assert COOKIE_NAME not in response.cookies

    session = RefreshTokenSession.objects.get(
        jti=RefreshToken(token_pair.refresh_token)["jti"],
    )

    assert session.revoked_at is None
    assert session.replaced_by_jti is None


@pytest.mark.django_db
def test_logout_rejects_missing_csrf_header_without_revoking_session(
    api_client,
    logout_url,
    verified_user,
    logout_settings,
):
    token_pair = issue_token_pair(verified_user)

    attach_refresh_cookie(
        api_client,
        token_pair.refresh_token,
    )

    response = api_client.post(
        logout_url,
        HTTP_ORIGIN=TRUSTED_ORIGIN,
    )

    assert response.status_code == 403
    assert COOKIE_NAME not in response.cookies

    session = RefreshTokenSession.objects.get(
        jti=RefreshToken(token_pair.refresh_token)["jti"],
    )

    assert session.revoked_at is None


@pytest.mark.django_db
def test_logout_rejects_missing_origin_without_revoking_session(
    api_client,
    logout_url,
    verified_user,
    logout_settings,
):
    token_pair = issue_token_pair(verified_user)

    attach_refresh_cookie(
        api_client,
        token_pair.refresh_token,
    )

    response = api_client.post(
        logout_url,
        HTTP_X_REFRESH_CSRF="1",
    )

    assert response.status_code == 403
    assert COOKIE_NAME not in response.cookies

    session = RefreshTokenSession.objects.get(
        jti=RefreshToken(token_pair.refresh_token)["jti"],
    )

    assert session.revoked_at is None


@pytest.mark.django_db
def test_logout_does_not_revoke_independent_login_session(
    api_client,
    logout_url,
    verified_user,
    logout_request_headers,
    logout_settings,
):
    first_pair = issue_token_pair(verified_user)
    second_pair = issue_token_pair(verified_user)

    first_refresh = RefreshToken(first_pair.refresh_token)
    second_refresh = RefreshToken(second_pair.refresh_token)

    assert first_refresh["family_id"] != second_refresh["family_id"]

    attach_refresh_cookie(
        api_client,
        first_pair.refresh_token,
    )

    response = api_client.post(
        logout_url,
        **logout_request_headers,
    )

    assert response.status_code == 200

    first_session = RefreshTokenSession.objects.get(
        jti=first_refresh["jti"],
    )

    second_session = RefreshTokenSession.objects.get(
        jti=second_refresh["jti"],
    )

    assert first_session.revoked_at is not None
    assert second_session.revoked_at is None

    assert BlacklistedToken.objects.filter(
        token__jti=first_refresh["jti"],
    ).exists()

    assert not BlacklistedToken.objects.filter(
        token__jti=second_refresh["jti"],
    ).exists()


@pytest.mark.django_db
def test_logout_with_rotated_token_revokes_entire_family(
    api_client,
    logout_url,
    verified_user,
    logout_request_headers,
    logout_settings,
):
    original_pair = issue_token_pair(verified_user)

    replacement_pair = rotate_refresh_token(
        original_pair.refresh_token,
    )

    original_refresh = UntypedToken(original_pair.refresh_token)
    replacement_refresh = UntypedToken(replacement_pair.refresh_token)

    # The browser still has an older token. Logout should revoke
    # the entire family, including its current replacement token.
    attach_refresh_cookie(
        api_client,
        original_pair.refresh_token,
    )

    response = api_client.post(
        logout_url,
        **logout_request_headers,
    )

    assert response.status_code == 200

    family_sessions = RefreshTokenSession.objects.filter(
        family_id=original_refresh["family_id"],
    )

    assert family_sessions.count() == 2
    assert not family_sessions.filter(
        revoked_at__isnull=True,
    ).exists()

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
