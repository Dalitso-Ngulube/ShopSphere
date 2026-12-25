from unittest.mock import patch

import pytest
from django.core import mail
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import CustomerProfile, EmailVerificationToken, User


@pytest.fixture
def api_client():
    return APIClient()


@pytest.mark.django_db
@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_registration_api_creates_account(api_client):
    response = api_client.post(
        reverse("accounts:register"),
        {
            "email": "customer@example.com",
            "password": "A-Strong-Password-2026!",
            "first_name": "John",
            "last_name": "Doe",
        },
        format="json",
    )

    assert response.status_code == 201
    assert response.data["email"] == "customer@example.com"
    assert "token" not in response.data

    user = User.objects.get(email="customer@example.com")
    profile = CustomerProfile.objects.get(user=user)

    assert user.is_active is False
    assert user.email_verified_at is None
    assert profile.first_name == "John"
    assert profile.last_name == "Doe"
    assert EmailVerificationToken.objects.filter(user=user).count() == 1

    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_registration_api_rejects_invalid_email(api_client):
    response = api_client.post(
        reverse("accounts:register"),
        {
            "email": "invalid-email",
            "password": "A-Strong-Password-2026!",
        },
        format="json",
    )

    assert response.status_code == 400
    assert User.objects.count() == 0
    assert CustomerProfile.objects.count() == 0


@pytest.mark.django_db
def test_registration_api_rejects_weak_password(api_client):
    response = api_client.post(
        reverse("accounts:register"),
        {
            "email": "customer@example.com",
            "password": "password",
        },
        format="json",
    )

    assert response.status_code == 400
    assert User.objects.count() == 0
    assert CustomerProfile.objects.count() == 0


@pytest.mark.django_db
@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_registration_api_rejects_duplicate_email(api_client):
    User.objects.create_user(
        email="customer@example.com",
        password="Existing-Password-2026!",
    )

    response = api_client.post(
        reverse("accounts:register"),
        {
            "email": "CUSTOMER@example.com",
            "password": "Another-Strong-Password-2026!",
        },
        format="json",
    )

    assert response.status_code == 400
    assert User.objects.count() == 1
    assert CustomerProfile.objects.count() == 0


@pytest.mark.django_db
def test_registration_api_reports_email_delivery_failure(api_client):
    with patch(
        "apps.accounts.services.registration.DjangoEmailTransport.send",
        side_effect=RuntimeError("Email service unavailable"),
    ):
        response = api_client.post(
            reverse("accounts:register"),
            {
                "email": "customer@example.com",
                "password": "A-Strong-Password-2026!",
                "first_name": "John",
                "last_name": "Doe",
            },
            format="json",
        )

    assert response.status_code == 503

    user = User.objects.get(email="customer@example.com")
    profile = CustomerProfile.objects.get(user=user)

    assert user.is_active is False
    assert user.email_verified_at is None
    assert profile.first_name == "John"
    assert profile.last_name == "Doe"
    assert EmailVerificationToken.objects.filter(user=user).count() == 1
