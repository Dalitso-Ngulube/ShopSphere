from unittest.mock import patch

import pytest
from django.core import mail
from django.test import override_settings

from apps.accounts.models import CustomerProfile, EmailVerificationToken, User
from apps.accounts.services.registration import (
    RegistrationEmailDeliveryError,
    RegistrationError,
    register_customer,
)


@pytest.mark.django_db
@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_register_customer_creates_inactive_account_and_sends_email():
    user = register_customer(
        email="Customer@Example.com",
        password="A-Strong-Password-2026!",
        first_name="John",
        last_name="Doe",
    )

    profile = CustomerProfile.objects.get(user=user)

    assert user.email == "customer@example.com"
    assert profile.first_name == "John"
    assert profile.last_name == "Doe"
    assert user.is_active is False
    assert user.email_verified_at is None
    assert user.check_password("A-Strong-Password-2026!")

    assert EmailVerificationToken.objects.filter(user=user).count() == 1

    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["customer@example.com"]
    assert mail.outbox[0].subject == "Verify your ShopSphere email address"
    assert "Hello John" in mail.outbox[0].body


@pytest.mark.django_db
def test_register_customer_rejects_invalid_email():
    with pytest.raises(RegistrationError, match="valid email"):
        register_customer(
            email="not-an-email",
            password="A-Strong-Password-2026!",
        )

    assert User.objects.count() == 0
    assert CustomerProfile.objects.count() == 0


@pytest.mark.django_db
def test_register_customer_rejects_blank_email():
    with pytest.raises(RegistrationError):
        register_customer(
            email="   ",
            password="A-Strong-Password-2026!",
        )

    assert User.objects.count() == 0
    assert CustomerProfile.objects.count() == 0


@pytest.mark.django_db
def test_register_customer_rejects_missing_password():
    with pytest.raises(RegistrationError, match="password"):
        register_customer(
            email="customer@example.com",
            password="",
        )

    assert User.objects.count() == 0
    assert CustomerProfile.objects.count() == 0


@pytest.mark.django_db
def test_register_customer_rejects_weak_password():
    with pytest.raises(RegistrationError):
        register_customer(
            email="customer@example.com",
            password="password",
        )

    assert User.objects.count() == 0
    assert CustomerProfile.objects.count() == 0


@pytest.mark.django_db
def test_register_customer_rejects_duplicate_email():
    User.objects.create_user(
        email="customer@example.com",
        password="Existing-Password-2026!",
    )

    with pytest.raises(RegistrationError, match="already exists"):
        register_customer(
            email="CUSTOMER@example.com",
            password="Another-Strong-Password-2026!",
        )

    assert User.objects.count() == 1
    assert CustomerProfile.objects.count() == 0


@pytest.mark.django_db
def test_registration_email_delivery_failure_keeps_account_inactive():
    with (
        patch(
            "apps.accounts.services.registration.DjangoEmailTransport.send",
            side_effect=RuntimeError("Email service unavailable"),
        ),
        pytest.raises(RegistrationEmailDeliveryError),
    ):
        register_customer(
            email="customer@example.com",
            password="A-Strong-Password-2026!",
            first_name="John",
            last_name="Doe",
        )

    user = User.objects.get(email="customer@example.com")
    profile = CustomerProfile.objects.get(user=user)

    assert user.is_active is False
    assert user.email_verified_at is None
    assert profile.first_name == "John"
    assert profile.last_name == "Doe"
    assert EmailVerificationToken.objects.filter(user=user).count() == 1
