from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import EmailVerificationToken, User
from apps.accounts.services.email_verification import issue_email_verification_token


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def inactive_user(db):
    return User.objects.create_user(
        email="verification@example.com",
        password="StrongPassword!2026",
        is_active=False,
    )


@pytest.fixture
def verification_url():
    return reverse("accounts:verify_email")


@pytest.mark.django_db
def test_valid_token_verifies_email_and_activates_account(
    api_client,
    inactive_user,
    verification_url,
):
    raw_token = issue_email_verification_token(inactive_user)

    response = api_client.post(
        verification_url,
        {"token": raw_token},
        format="json",
    )

    inactive_user.refresh_from_db()

    assert response.status_code == 200
    assert response.data["detail"] == "Email address verified successfully."
    assert inactive_user.is_active is True
    assert inactive_user.email_verified_at is not None

    token = EmailVerificationToken.objects.get(user=inactive_user)

    assert token.consumed_at is not None
    assert raw_token not in str(response.data)


@pytest.mark.django_db
def test_invalid_token_is_rejected(
    api_client,
    verification_url,
):
    response = api_client.post(
        verification_url,
        {"token": "invalid-token"},
        format="json",
    )

    assert response.status_code == 400
    assert response.data["detail"] == "Invalid or expired verification token."


@pytest.mark.django_db
def test_expired_token_is_rejected(
    api_client,
    inactive_user,
    verification_url,
):
    raw_token = issue_email_verification_token(inactive_user)

    EmailVerificationToken.objects.filter(user=inactive_user).update(
        expires_at=timezone.now() - timedelta(seconds=1)
    )

    response = api_client.post(
        verification_url,
        {"token": raw_token},
        format="json",
    )

    inactive_user.refresh_from_db()

    assert response.status_code == 400
    assert inactive_user.is_active is False
    assert inactive_user.email_verified_at is None


@pytest.mark.django_db
def test_consumed_token_is_rejected(
    api_client,
    inactive_user,
    verification_url,
):
    raw_token = issue_email_verification_token(inactive_user)

    EmailVerificationToken.objects.filter(user=inactive_user).update(
        consumed_at=timezone.now()
    )

    response = api_client.post(
        verification_url,
        {"token": raw_token},
        format="json",
    )

    inactive_user.refresh_from_db()

    assert response.status_code == 400
    assert inactive_user.is_active is False
    assert inactive_user.email_verified_at is None
@pytest.mark.django_db
@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"token": ""},
    ],
)
def test_missing_or_empty_token_is_rejected(
    api_client,
    verification_url,
    payload,
):
    response = api_client.post(
        verification_url,
        payload,
        format="json",
    )

    assert response.status_code == 400
