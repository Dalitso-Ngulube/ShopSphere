from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction

from apps.accounts.models import CustomerProfile, User
from apps.accounts.services.email_verification import (
    get_email_verification_token_ttl,
    issue_email_verification_token,
)
from apps.messaging.transports import DjangoEmailTransport, EmailMessage


class RegistrationError(Exception):
    """Raised when customer registration cannot be completed."""


class RegistrationEmailDeliveryError(RegistrationError):
    """Raised when registration succeeds but verification email delivery fails."""


def register_customer(
    *,
    email: str,
    password: str,
    first_name: str = "",
    last_name: str = "",
) -> User:
    """
    Register an inactive customer and send an email verification token.

    The account, customer profile, and token are committed before
    email delivery is attempted.
    """
    if not isinstance(email, str) or not email.strip():
        raise RegistrationError("A valid email address is required.")

    normalized_email = User.objects.normalize_email(email)

    try:
        validate_email(normalized_email)
    except ValidationError as exc:
        raise RegistrationError("Enter a valid email address.") from exc

    if not isinstance(password, str) or not password:
        raise RegistrationError("A password is required.")

    if not isinstance(first_name, str) or not isinstance(last_name, str):
        raise RegistrationError("First and last names must be text.")

    normalized_first_name = first_name.strip()
    normalized_last_name = last_name.strip()

    user_for_validation = User(
        email=normalized_email,
    )

    try:
        validate_password(password, user=user_for_validation)
    except ValidationError as exc:
        raise RegistrationError(list(exc.messages)) from exc

    try:
        with transaction.atomic():
            user = User.objects.create_user(
                email=normalized_email,
                password=password,
                is_active=False,
            )

            profile = CustomerProfile.objects.create(
                user=user,
                first_name=normalized_first_name,
                last_name=normalized_last_name,
            )

            raw_token = issue_email_verification_token(user)

    except IntegrityError as exc:
        raise RegistrationError("An account with this email address already exists.") from exc

    ttl_seconds = get_email_verification_token_ttl()
    ttl_hours = ttl_seconds // 3600

    email_message = EmailMessage(
        recipient=user.email,
        subject="Verify your ShopSphere email address",
        body_text=(
            f"Hello {profile.first_name or 'there'},\n\n"
            "Thank you for registering with ShopSphere.\n\n"
            "Use the verification code below to verify your email address:\n\n"
            f"{raw_token}\n\n"
            f"This code expires after {ttl_hours} hours.\n\n"
            "If you did not create this account, you can ignore this email.\n"
        ),
    )

    try:
        DjangoEmailTransport().send(email_message)
    except Exception as exc:
        raise RegistrationEmailDeliveryError(
            "Your account was created, but the verification email could not be sent."
        ) from exc

    return user
