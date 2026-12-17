import hashlib
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.models import EmailVerificationToken, User
from apps.accounts.services.email_verification import (
    issue_email_verification_token,
    verify_email_token,
)


@pytest.mark.django_db
def test_issue_token_stores_only_hash():
    user = User.objects.create_user(
        email="customer@example.com",
        password="StrongPassword123!",
    )

    raw_token = issue_email_verification_token(user)

    token = EmailVerificationToken.objects.get(user=user)

    expected_digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    assert token.token_digest == expected_digest
    assert token.token_digest != raw_token
    assert len(token.token_digest) == 64
    assert token.consumed_at is None


@pytest.mark.django_db
def test_issue_token_invalidates_previous_outstanding_token():
    user = User.objects.create_user(
        email="customer@example.com",
        password="StrongPassword123!",
    )

    first_token = issue_email_verification_token(user)
    second_token = issue_email_verification_token(user)

    first_record = EmailVerificationToken.objects.get(
        token_digest=hashlib.sha256(first_token.encode()).hexdigest()
    )

    second_record = EmailVerificationToken.objects.get(
        token_digest=hashlib.sha256(second_token.encode()).hexdigest()
    )

    assert first_record.consumed_at is not None
    assert second_record.consumed_at is None
    assert first_token != second_token


@pytest.mark.django_db
def test_issue_token_rejects_already_verified_user():
    user = User.objects.create_user(
        email="customer@example.com",
        password="StrongPassword123!",
    )

    user.email_verified_at = timezone.now()
    user.save(update_fields=["email_verified_at"])

    with pytest.raises(ValueError, match="already been verified"):
        issue_email_verification_token(user)


@pytest.mark.django_db
def test_verify_token_activates_user_and_verifies_email():
    user = User.objects.create_user(
        email="customer@example.com",
        password="StrongPassword123!",
        is_active=False,
    )

    raw_token = issue_email_verification_token(user)

    result = verify_email_token(raw_token)

    user.refresh_from_db()

    token = EmailVerificationToken.objects.get(user=user)

    assert result is True
    assert user.is_active is True
    assert user.email_verified_at is not None
    assert token.consumed_at is not None


@pytest.mark.django_db
def test_verify_token_rejects_reuse():
    user = User.objects.create_user(
        email="customer@example.com",
        password="StrongPassword123!",
        is_active=False,
    )

    raw_token = issue_email_verification_token(user)

    assert verify_email_token(raw_token) is True
    assert verify_email_token(raw_token) is False


@pytest.mark.django_db
def test_verify_token_rejects_expired_token():
    user = User.objects.create_user(
        email="customer@example.com",
        password="StrongPassword123!",
        is_active=False,
    )

    raw_token = issue_email_verification_token(user)

    token = EmailVerificationToken.objects.get(user=user)
    token.expires_at = timezone.now() - timedelta(seconds=1)
    token.save(update_fields=["expires_at"])

    assert verify_email_token(raw_token) is False

    user.refresh_from_db()

    assert user.is_active is False
    assert user.email_verified_at is None


@pytest.mark.django_db
@pytest.mark.parametrize("raw_token", ["", None, 123])
def test_verify_token_rejects_invalid_input(raw_token):
    assert verify_email_token(raw_token) is False


@pytest.mark.django_db
def test_verify_token_rejects_unknown_token():
    assert verify_email_token("unknown-token") is False
