import uuid
from datetime import UTC, datetime, timedelta

import pytest
from django.conf import settings
from django.utils import timezone
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.accounts.models import RefreshTokenSession, User
from apps.accounts.services.tokens import (
    RefreshTokenError,
    RefreshTokenReuseError,
    issue_token_pair,
    rotate_refresh_token,
)


@pytest.fixture
def verified_user(db):
    user = User.objects.create_user(
        email="tokens@example.com",
        password="SecureTestPassword2026!",
        is_active=True,
    )
    user.email_verified_at = timezone.now()
    user.save(update_fields=["email_verified_at"])

    return user


@pytest.mark.django_db
def test_issue_token_pair_returns_access_and_refresh_tokens(
    verified_user,
):
    token_pair = issue_token_pair(verified_user)

    assert token_pair.access_token
    assert token_pair.refresh_token
    assert token_pair.access_expires_in == 600

    assert isinstance(token_pair.access_token, str)
    assert isinstance(token_pair.refresh_token, str)


@pytest.mark.django_db
def test_access_token_has_valid_signature_and_expected_claims(
    verified_user,
):
    token_pair = issue_token_pair(verified_user)

    access = AccessToken(token_pair.access_token)

    assert access["token_type"] == "access"
    assert access["user_id"] == str(verified_user.pk)
    assert access["family_id"]

    assert access["exp"] - access["iat"] == 600


@pytest.mark.django_db
def test_refresh_token_has_valid_signature_and_expected_claims(
    verified_user,
):
    token_pair = issue_token_pair(verified_user)

    refresh = RefreshToken(token_pair.refresh_token)

    assert refresh["token_type"] == "refresh"
    assert refresh["user_id"] == str(verified_user.pk)
    assert refresh["family_id"]

    assert refresh["exp"] - refresh["iat"] == 604800


@pytest.mark.django_db
def test_access_and_refresh_tokens_share_the_same_family(
    verified_user,
):
    token_pair = issue_token_pair(verified_user)

    access = AccessToken(token_pair.access_token)
    refresh = RefreshToken(token_pair.refresh_token)

    assert access["family_id"] == refresh["family_id"]


@pytest.mark.django_db
def test_issue_token_pair_persists_refresh_session(
    verified_user,
):
    token_pair = issue_token_pair(verified_user)

    refresh = RefreshToken(token_pair.refresh_token)

    session = RefreshTokenSession.objects.get(
        jti=refresh["jti"],
    )

    assert session.user == verified_user
    assert str(session.family_id) == refresh["family_id"]
    assert session.jti == refresh["jti"]
    assert session.expires_at == datetime.fromtimestamp(
        refresh["exp"],
        tz=UTC,
    )
    assert session.revoked_at is None
    assert session.replaced_by_jti is None


@pytest.mark.django_db
def test_issue_token_pair_creates_exactly_one_session(
    verified_user,
):
    issue_token_pair(verified_user)

    assert (
        RefreshTokenSession.objects.filter(
            user=verified_user,
        ).count()
        == 1
    )


@pytest.mark.django_db
def test_repeated_token_issuance_creates_distinct_families(
    verified_user,
):
    first_pair = issue_token_pair(verified_user)
    second_pair = issue_token_pair(verified_user)

    first_refresh = RefreshToken(first_pair.refresh_token)
    second_refresh = RefreshToken(second_pair.refresh_token)

    assert first_refresh["jti"] != second_refresh["jti"]
    assert first_refresh["family_id"] != second_refresh["family_id"]

    assert (
        RefreshTokenSession.objects.filter(
            user=verified_user,
        ).count()
        == 2
    )


@pytest.mark.django_db
def test_access_token_lifetime_matches_settings(
    verified_user,
):
    token_pair = issue_token_pair(verified_user)

    access = AccessToken(token_pair.access_token)

    expected_lifetime = int(settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"].total_seconds())

    assert access["exp"] - access["iat"] == expected_lifetime
    assert token_pair.access_expires_in == expected_lifetime


@pytest.mark.django_db
def test_refresh_token_expiry_matches_settings(
    verified_user,
):
    token_pair = issue_token_pair(verified_user)

    refresh = RefreshToken(token_pair.refresh_token)

    expected_lifetime = int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds())

    assert refresh["exp"] - refresh["iat"] == expected_lifetime


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("is_active", "is_verified"),
    [
        (False, True),
        (True, False),
        (False, False),
    ],
)
def test_ineligible_users_cannot_receive_tokens(
    db,
    is_active,
    is_verified,
):
    user = User.objects.create_user(
        email=f"ineligible-{uuid.uuid4()}@example.com",
        password="SecureTestPassword2026!",
        is_active=is_active,
    )

    if is_verified:
        user.email_verified_at = timezone.now()
        user.save(update_fields=["email_verified_at"])

    with pytest.raises(
        ValueError,
        match="Only active, verified users can receive tokens.",
    ):
        issue_token_pair(user)

    assert (
        RefreshTokenSession.objects.filter(
            user=user,
        ).count()
        == 0
    )


@pytest.mark.django_db
def test_refresh_rotation_returns_new_token_pair(verified_user):
    original_pair = issue_token_pair(verified_user)
    original_refresh = RefreshToken(original_pair.refresh_token)

    original_session = RefreshTokenSession.objects.get(
        jti=original_refresh["jti"],
    )

    rotated_pair = rotate_refresh_token(original_pair.refresh_token)

    new_refresh = RefreshToken(rotated_pair.refresh_token)

    assert rotated_pair.access_token
    assert rotated_pair.refresh_token
    assert rotated_pair.access_expires_in == 600

    assert new_refresh["jti"] != original_refresh["jti"]
    assert new_refresh["family_id"] == original_refresh["family_id"]

    original_session.refresh_from_db()

    assert original_session.revoked_at is not None
    assert original_session.replaced_by_jti == new_refresh["jti"]


@pytest.mark.django_db
def test_refresh_rotation_blacklists_original_token(verified_user):
    original_pair = issue_token_pair(verified_user)
    original_refresh = RefreshToken(original_pair.refresh_token)

    rotate_refresh_token(original_pair.refresh_token)

    assert BlacklistedToken.objects.filter(
        token__jti=original_refresh["jti"],
    ).exists()


@pytest.mark.django_db
def test_rotated_outstanding_token_contains_family_claim(verified_user):
    original_pair = issue_token_pair(verified_user)

    rotated_pair = rotate_refresh_token(original_pair.refresh_token)
    new_refresh = RefreshToken(rotated_pair.refresh_token)

    outstanding = OutstandingToken.objects.get(
        jti=new_refresh["jti"],
    )

    assert outstanding.token == rotated_pair.refresh_token

    stored_refresh = RefreshToken(outstanding.token)

    assert stored_refresh["family_id"] == new_refresh["family_id"]


@pytest.mark.django_db
def test_refresh_rotation_persists_new_session(verified_user):
    original_pair = issue_token_pair(verified_user)

    rotated_pair = rotate_refresh_token(original_pair.refresh_token)
    new_refresh = RefreshToken(rotated_pair.refresh_token)

    session = RefreshTokenSession.objects.get(
        jti=new_refresh["jti"],
    )

    assert session.user == verified_user
    assert session.jti == new_refresh["jti"]
    assert str(session.family_id) == new_refresh["family_id"]
    assert session.revoked_at is None
    assert session.replaced_by_jti is None


@pytest.mark.django_db
def test_reusing_rotated_token_raises_reuse_error(verified_user):
    original_pair = issue_token_pair(verified_user)

    rotate_refresh_token(original_pair.refresh_token)

    with pytest.raises(RefreshTokenReuseError):
        rotate_refresh_token(original_pair.refresh_token)


@pytest.mark.django_db
def test_refresh_token_reuse_revokes_entire_family(verified_user):
    original_pair = issue_token_pair(verified_user)
    unrelated_pair = issue_token_pair(verified_user)

    original_refresh = RefreshToken(original_pair.refresh_token)
    unrelated_refresh = RefreshToken(unrelated_pair.refresh_token)

    rotated_pair = rotate_refresh_token(original_pair.refresh_token)
    rotated_refresh = RefreshToken(rotated_pair.refresh_token)

    with pytest.raises(RefreshTokenReuseError):
        rotate_refresh_token(original_pair.refresh_token)

    family_sessions = RefreshTokenSession.objects.filter(
        family_id=original_refresh["family_id"],
    )

    assert family_sessions.count() == 2
    assert not family_sessions.filter(revoked_at__isnull=True).exists()

    family_jtis = family_sessions.values_list("jti", flat=True)

    assert (
        BlacklistedToken.objects.filter(
            token__jti__in=family_jtis,
        ).count()
        == 2
    )

    unrelated_session = RefreshTokenSession.objects.get(
        jti=unrelated_refresh["jti"],
    )

    assert unrelated_session.revoked_at is None

    assert not BlacklistedToken.objects.filter(
        token__jti=unrelated_refresh["jti"],
    ).exists()

    assert BlacklistedToken.objects.filter(
        token__jti=rotated_refresh["jti"],
    ).exists()


@pytest.mark.django_db
def test_replacement_token_is_invalid_after_family_reuse(verified_user):
    original_pair = issue_token_pair(verified_user)

    rotated_pair = rotate_refresh_token(original_pair.refresh_token)

    with pytest.raises(RefreshTokenReuseError):
        rotate_refresh_token(original_pair.refresh_token)

    with pytest.raises(RefreshTokenError):
        rotate_refresh_token(rotated_pair.refresh_token)


@pytest.mark.django_db
def test_manually_revoked_token_without_replacement_is_rejected(
    verified_user,
):
    token_pair = issue_token_pair(verified_user)
    refresh = RefreshToken(token_pair.refresh_token)

    session = RefreshTokenSession.objects.get(
        jti=refresh["jti"],
    )

    session.revoked_at = timezone.now()
    session.save(update_fields=["revoked_at"])

    with pytest.raises(RefreshTokenError):
        rotate_refresh_token(token_pair.refresh_token)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "raw_token",
    [
        "",
        "not-a-valid-jwt",
    ],
)
def test_malformed_refresh_tokens_are_rejected(raw_token):
    with pytest.raises(RefreshTokenError):
        rotate_refresh_token(raw_token)


@pytest.mark.django_db
def test_access_token_cannot_be_used_as_refresh_token(verified_user):
    token_pair = issue_token_pair(verified_user)

    with pytest.raises(RefreshTokenError):
        rotate_refresh_token(token_pair.access_token)


@pytest.mark.django_db
def test_expired_refresh_token_is_rejected(verified_user):
    token_pair = issue_token_pair(verified_user)

    refresh = RefreshToken(token_pair.refresh_token)
    refresh.set_exp(lifetime=timedelta(seconds=-1))

    expired_token = str(refresh)

    with pytest.raises(RefreshTokenError):
        rotate_refresh_token(expired_token)
