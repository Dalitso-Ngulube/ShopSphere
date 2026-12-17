import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import EmailVerificationToken, User

DEFAULT_TOKEN_TTL_SECONDS = 60 * 60 * 24


def get_email_verification_token_ttl() -> int:
    """Return the configured email verification token lifetime."""
    ttl_seconds = getattr(
        settings,
        "EMAIL_VERIFICATION_TOKEN_TTL",
        DEFAULT_TOKEN_TTL_SECONDS,
    )

    if not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool):
        raise ValueError("EMAIL_VERIFICATION_TOKEN_TTL must be an integer.")

    if ttl_seconds <= 0:
        raise ValueError("EMAIL_VERIFICATION_TOKEN_TTL must be positive.")

    return ttl_seconds


def _hash_token(raw_token: str) -> str:
    """Return the SHA-256 digest of a raw verification token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


@transaction.atomic
def issue_email_verification_token(user: User) -> str:
    """
    Issue a new email verification token.

    Only the token digest is stored in the database.
    Previous outstanding tokens are invalidated.
    The raw token is returned for delivery to the user's email address.
    """
    locked_user = User.objects.select_for_update().get(pk=user.pk)

    if locked_user.email_verified_at is not None:
        raise ValueError("This email address has already been verified.")

    if not locked_user.is_active and locked_user.is_staff:
        raise ValueError("Inactive staff accounts cannot request customer verification.")

    now = timezone.now()

    EmailVerificationToken.objects.filter(
        user=locked_user,
        consumed_at__isnull=True,
    ).update(consumed_at=now)

    raw_token = secrets.token_urlsafe(32)

    ttl_seconds = get_email_verification_token_ttl()

    if not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool):
        raise ValueError("EMAIL_VERIFICATION_TOKEN_TTL must be an integer.")

    if ttl_seconds <= 0:
        raise ValueError("EMAIL_VERIFICATION_TOKEN_TTL must be positive.")

    EmailVerificationToken.objects.create(
        user=locked_user,
        token_digest=_hash_token(raw_token),
        expires_at=now + timedelta(seconds=ttl_seconds),
    )

    return raw_token


@transaction.atomic
def verify_email_token(raw_token: str) -> bool:
    """
    Verify an email address using a raw verification token.

    Returns True when verification succeeds, otherwise False.
    Tokens are single-use and expired tokens are rejected.
    """
    if not isinstance(raw_token, str) or not raw_token:
        return False

    token_digest = _hash_token(raw_token)

    token_reference = (
        EmailVerificationToken.objects.filter(
            token_digest=token_digest,
        )
        .values("user_id")
        .first()
    )

    if token_reference is None:
        return False

    user = User.objects.select_for_update().filter(pk=token_reference["user_id"]).first()

    if user is None:
        return False

    token = (
        EmailVerificationToken.objects.select_for_update()
        .filter(
            token_digest=token_digest,
            user=user,
        )
        .first()
    )

    if token is None:
        return False

    now = timezone.now()

    if token.consumed_at is not None or now >= token.expires_at:
        return False

    if user.email_verified_at is not None:
        token.consumed_at = now
        token.save(update_fields=["consumed_at"])
        return False

    token.consumed_at = now
    token.save(update_fields=["consumed_at"])

    user.email_verified_at = now
    user.is_active = True
    user.save(
        update_fields=[
            "email_verified_at",
            "is_active",
            "updated_at",
        ]
    )

    return True
