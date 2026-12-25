import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import PasswordResetToken, User
from apps.accounts.services.tokens import revoke_all_user_refresh_sessions
from apps.messaging.transports import DjangoEmailTransport, EmailMessage

logger = logging.getLogger(__name__)
DEFAULT_TOKEN_TTL_SECONDS = 30 * 60


class PasswordResetError(Exception):
    """Raised when a password reset cannot be completed."""


def get_password_reset_token_ttl() -> int:
    """Return the configured password-reset token lifetime."""
    ttl = getattr(
        settings,
        "PASSWORD_RESET_TOKEN_TTL",
        DEFAULT_TOKEN_TTL_SECONDS,
    )

    if isinstance(ttl, bool) or not isinstance(ttl, int) or ttl <= 0:
        raise ValueError("PASSWORD_RESET_TOKEN_TTL must be a positive integer.")

    return ttl


def _hash_token(raw_token: str) -> str:
    """Return a SHA-256 digest of a raw password-reset token."""
    return hashlib.sha256(raw_token.encode()).hexdigest()


@transaction.atomic
def _issue_password_reset_token(user: User) -> str:
    """
    Create a new password-reset token.

    Existing outstanding tokens are invalidated before the new token
    is stored. Only the token digest is persisted.
    """
    locked_user = User.objects.select_for_update().get(pk=user.pk)

    if not locked_user.is_active or not locked_user.is_email_verified:
        raise PasswordResetError("Password reset is unavailable.")

    now = timezone.now()

    PasswordResetToken.objects.filter(
        user=locked_user,
        consumed_at__isnull=True,
    ).update(consumed_at=now)

    raw_token = secrets.token_urlsafe(32)

    PasswordResetToken.objects.create(
        user=locked_user,
        token_digest=_hash_token(raw_token),
        expires_at=now + timedelta(seconds=get_password_reset_token_ttl()),
    )

    return raw_token


def request_password_reset(email: str) -> None:
    """
    Request a password-reset email without revealing account existence.

    The same public API response must be returned whether the account
    exists, is inactive, is unverified, or does not exist.
    """
    if not isinstance(email, str) or not email.strip():
        return

    normalized_email = email.strip().lower()

    try:
        validate_email(normalized_email)
    except ValidationError:
        return

    user = User.objects.filter(
        email__iexact=normalized_email,
        is_active=True,
        email_verified_at__isnull=False,
    ).first()

    if user is None:
        return

    raw_token = _issue_password_reset_token(user)

    profile = getattr(user, "profile", None)
    first_name = profile.first_name if profile else "there"

    message = EmailMessage(
        recipient=user.email,
        subject="Reset your ShopSphere password",
        body_text=(
            f"Hello {first_name},\n\n"
            "We received a request to reset your ShopSphere password.\n\n"
            "Use the following link token to reset your password:\n\n"
            f"{raw_token}\n\n"
            f"This token expires in "
            f"{get_password_reset_token_ttl() // 60} minutes.\n\n"
            "If you did not request a password reset, you can ignore "
            "this email. Your password will remain unchanged.\n"
        ),
    )

    try:
        DjangoEmailTransport().send(message)
    except Exception:
        # Keep email delivery failures private while allowing
        # database and token-issuance errors to propagate.
        logger.exception(
            "Password-reset email delivery failed for user_id=%s",
            user.pk,
        )


@transaction.atomic
def confirm_password_reset(
    *,
    token: str,
    new_password: str,
) -> None:
    """
    Validate a password-reset token and change the user's password.

    Password change, token consumption, invalidation of other reset
    tokens, and refresh-session revocation happen atomically.
    """
    if not isinstance(token, str) or not token:
        raise PasswordResetError("Invalid or expired password-reset token.")

    if not isinstance(new_password, str) or not new_password:
        raise PasswordResetError("A new password is required.")

    token_digest = _hash_token(token)

    user_id = (
        PasswordResetToken.objects.filter(
            token_digest=token_digest,
        )
        .values_list("user_id", flat=True)
        .first()
    )

    if user_id is None:
        raise PasswordResetError("Invalid or expired password-reset token.")

    try:
        user = User.objects.select_for_update().get(pk=user_id)
    except User.DoesNotExist as exc:
        raise PasswordResetError("Invalid or expired password-reset token.") from exc

    try:
        reset_token = PasswordResetToken.objects.select_for_update().get(
            token_digest=token_digest,
            user=user,
        )
    except PasswordResetToken.DoesNotExist as exc:
        raise PasswordResetError("Invalid or expired password-reset token.") from exc

    now = timezone.now()

    if (
        reset_token.consumed_at is not None
        or reset_token.expires_at <= now
        or not user.is_active
        or not user.is_email_verified
    ):
        raise PasswordResetError("Invalid or expired password-reset token.")

    try:
        validate_password(new_password, user=user)
    except ValidationError as exc:
        raise PasswordResetError("; ".join(exc.messages)) from exc

    user.set_password(new_password)
    user.save(update_fields=["password"])

    # Consume all outstanding reset tokens for this account.
    PasswordResetToken.objects.filter(
        user=user,
        consumed_at__isnull=True,
    ).update(consumed_at=now)

    # Revoke every refresh-token family belonging to the account.
    revoke_all_user_refresh_sessions(user)
