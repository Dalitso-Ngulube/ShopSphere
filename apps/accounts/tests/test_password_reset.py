from datetime import timedelta

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import PasswordResetToken, User


@pytest.fixture
def customer(db):
    return User.objects.create_user(
        email="password-reset@example.com",
        password="StrongPassword!2026",
    )


@pytest.mark.django_db
def test_password_reset_token_can_be_created(customer):
    token = PasswordResetToken.objects.create(
        user=customer,
        token_digest="a" * 64,
        expires_at=timezone.now() + timedelta(minutes=30),
    )

    assert token.user == customer
    assert token.consumed_at is None
    assert token.is_consumed is False
    assert token.is_expired is False


@pytest.mark.django_db
def test_password_reset_token_detects_expiry(customer):
    token = PasswordResetToken.objects.create(
        user=customer,
        token_digest="b" * 64,
        expires_at=timezone.now() - timedelta(seconds=1),
    )

    assert token.is_expired is True


@pytest.mark.django_db
def test_password_reset_token_detects_consumption(customer):
    token = PasswordResetToken.objects.create(
        user=customer,
        token_digest="c" * 64,
        expires_at=timezone.now() + timedelta(minutes=30),
        consumed_at=timezone.now(),
    )

    assert token.is_consumed is True


@pytest.mark.django_db
def test_password_reset_token_is_deleted_when_user_is_deleted(customer):
    PasswordResetToken.objects.create(
        user=customer,
        token_digest="d" * 64,
        expires_at=timezone.now() + timedelta(minutes=30),
    )

    customer.delete()

    assert PasswordResetToken.objects.count() == 0


@pytest.mark.django_db
def test_password_reset_token_digest_is_unique(customer):
    expires_at = timezone.now() + timedelta(minutes=30)

    PasswordResetToken.objects.create(
        user=customer,
        token_digest="e" * 64,
        expires_at=expires_at,
    )

    with (
        pytest.raises(IntegrityError),
        transaction.atomic(),
    ):
        PasswordResetToken.objects.create(
            user=customer,
            token_digest="e" * 64,
            expires_at=expires_at,
        )
