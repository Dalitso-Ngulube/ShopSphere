from datetime import timedelta

import pytest
from django.contrib.auth.hashers import check_password
from django.core import mail
from django.test import override_settings
from django.utils import timezone
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import PasswordResetToken, RefreshTokenSession, User
from apps.accounts.services.password_reset import (
    PasswordResetError,
    confirm_password_reset,
    request_password_reset,
)
from apps.accounts.services.tokens import issue_token_pair

EMAIL = "password-reset@example.com"
PASSWORD = "SecureTestPassword2026!"
NEW_PASSWORD = "NewSecurePassword2026!"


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
def reset_token(verified_user):
    raw_token = "test-password-reset-token"

    PasswordResetToken.objects.create(
        user=verified_user,
        token_digest=__import__("hashlib").sha256(raw_token.encode()).hexdigest(),
        expires_at=timezone.now() + timedelta(minutes=30),
    )

    return raw_token


@pytest.mark.django_db
@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_password_reset_request_sends_email_and_stores_only_digest(verified_user):
    request_password_reset(EMAIL)

    token_record = PasswordResetToken.objects.get(user=verified_user)

    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [EMAIL]
    assert mail.outbox[0].subject == "Reset your ShopSphere password"

    raw_token = (
        mail.outbox[0]
        .body.split(
            "Use the following link token to reset your password:\n\n",
        )[1]
        .split("\n\n")[0]
    )

    assert raw_token
    assert token_record.token_digest != raw_token
    assert len(token_record.token_digest) == 64

    import hashlib

    assert token_record.token_digest == hashlib.sha256(raw_token.encode()).hexdigest()


@pytest.mark.django_db
@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_new_password_reset_request_invalidates_previous_token(verified_user):
    request_password_reset(EMAIL)
    first_token = PasswordResetToken.objects.get(user=verified_user)

    request_password_reset(EMAIL)

    first_token.refresh_from_db()

    assert first_token.consumed_at is not None
    assert (
        PasswordResetToken.objects.filter(
            user=verified_user,
            consumed_at__isnull=True,
        ).count()
        == 1
    )


@pytest.mark.django_db
@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_password_reset_request_does_not_reveal_unknown_email():
    request_password_reset("unknown@example.com")

    assert len(mail.outbox) == 0
    assert PasswordResetToken.objects.count() == 0


@pytest.mark.django_db
@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_password_reset_request_ignores_unverified_user(db):
    User.objects.create_user(
        email=EMAIL,
        password=PASSWORD,
        is_active=True,
    )

    request_password_reset(EMAIL)

    assert len(mail.outbox) == 0
    assert PasswordResetToken.objects.count() == 0


@pytest.mark.django_db
def test_confirm_password_reset_changes_password(verified_user, reset_token):
    confirm_password_reset(
        token=reset_token,
        new_password=NEW_PASSWORD,
    )

    verified_user.refresh_from_db()

    assert check_password(NEW_PASSWORD, verified_user.password)
    assert not check_password(PASSWORD, verified_user.password)


@pytest.mark.django_db
def test_confirm_password_reset_consumes_all_outstanding_tokens(
    verified_user,
    reset_token,
):
    second_token = PasswordResetToken.objects.create(
        user=verified_user,
        token_digest="a" * 64,
        expires_at=timezone.now() + timedelta(minutes=30),
    )

    confirm_password_reset(
        token=reset_token,
        new_password=NEW_PASSWORD,
    )

    second_token.refresh_from_db()

    assert second_token.consumed_at is not None


@pytest.mark.django_db
def test_confirm_password_reset_rejects_reused_token(
    verified_user,
    reset_token,
):
    confirm_password_reset(
        token=reset_token,
        new_password=NEW_PASSWORD,
    )

    with pytest.raises(PasswordResetError):
        confirm_password_reset(
            token=reset_token,
            new_password="AnotherSecurePassword2026!",
        )


@pytest.mark.django_db
def test_confirm_password_reset_rejects_expired_token(verified_user):
    raw_token = "expired-password-reset-token"

    PasswordResetToken.objects.create(
        user=verified_user,
        token_digest=__import__("hashlib").sha256(raw_token.encode()).hexdigest(),
        expires_at=timezone.now() - timedelta(seconds=1),
    )

    with pytest.raises(PasswordResetError):
        confirm_password_reset(
            token=raw_token,
            new_password=NEW_PASSWORD,
        )

    verified_user.refresh_from_db()

    assert check_password(PASSWORD, verified_user.password)


@pytest.mark.django_db
def test_confirm_password_reset_rejects_invalid_token(verified_user):
    with pytest.raises(PasswordResetError):
        confirm_password_reset(
            token="invalid-token",
            new_password=NEW_PASSWORD,
        )

    verified_user.refresh_from_db()

    assert check_password(PASSWORD, verified_user.password)


@pytest.mark.django_db
def test_confirm_password_reset_rejects_weak_password(
    verified_user,
    reset_token,
):
    with pytest.raises(PasswordResetError):
        confirm_password_reset(
            token=reset_token,
            new_password="123",
        )

    verified_user.refresh_from_db()

    assert check_password(PASSWORD, verified_user.password)

    token_record = PasswordResetToken.objects.get(user=verified_user)

    assert token_record.consumed_at is None


@pytest.mark.django_db
def test_password_reset_revokes_all_refresh_sessions(
    verified_user,
    reset_token,
):
    first_pair = issue_token_pair(verified_user)
    second_pair = issue_token_pair(verified_user)

    first_refresh = RefreshToken(first_pair.refresh_token)
    second_refresh = RefreshToken(second_pair.refresh_token)

    assert first_refresh["family_id"] != second_refresh["family_id"]

    confirm_password_reset(
        token=reset_token,
        new_password=NEW_PASSWORD,
    )

    sessions = RefreshTokenSession.objects.filter(user=verified_user)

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
def test_invalid_password_does_not_revoke_refresh_sessions(
    verified_user,
    reset_token,
):
    token_pair = issue_token_pair(verified_user)

    with pytest.raises(PasswordResetError):
        confirm_password_reset(
            token=reset_token,
            new_password="123",
        )

    session = RefreshTokenSession.objects.get(
        jti=RefreshToken(token_pair.refresh_token)["jti"],
    )

    assert session.revoked_at is None
