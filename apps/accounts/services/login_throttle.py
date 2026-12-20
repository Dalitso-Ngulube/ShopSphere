import hashlib
import hmac
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import LoginThrottle


def _get_identifier_digest(scope: str, identifier: str) -> str:
    """Return a keyed digest without storing the original identifier."""
    secret = settings.LOGIN_THROTTLE_HASH_KEY

    if not isinstance(secret, str) or len(secret.encode()) < 32:
        raise ImproperlyConfigured(
            "LOGIN_THROTTLE_HASH_KEY must be configured with at least 32 bytes."
        )

    value = f"{scope}:{identifier}".encode()
    return hmac.new(secret.encode(), value, hashlib.sha256).hexdigest()


def _get_throttle_config(scope: str) -> tuple[int, int, int]:
    """Return the attempt limit, window, and lockout duration."""
    window = settings.LOGIN_THROTTLE_WINDOW_SECONDS

    if scope == LoginThrottle.Scope.EMAIL:
        return (
            settings.LOGIN_THROTTLE_EMAIL_MAX_ATTEMPTS,
            window,
            settings.LOGIN_THROTTLE_EMAIL_LOCKOUT_SECONDS,
        )

    if scope == LoginThrottle.Scope.IP:
        return (
            settings.LOGIN_THROTTLE_IP_MAX_ATTEMPTS,
            window,
            settings.LOGIN_THROTTLE_IP_LOCKOUT_SECONDS,
        )

    raise ValueError(f"Unsupported throttle scope: {scope}")


def _get_or_create_locked_throttle(
    scope: str,
    key_digest: str,
    now,
) -> LoginThrottle:
    """Get a throttle row while safely handling concurrent creation."""
    try:
        return LoginThrottle.objects.select_for_update().get(
            scope=scope,
            key_digest=key_digest,
        )
    except LoginThrottle.DoesNotExist:
        pass

    try:
        with transaction.atomic():
            return LoginThrottle.objects.create(
                scope=scope,
                key_digest=key_digest,
                failed_attempts=0,
                window_started_at=now,
            )
    except IntegrityError:
        return LoginThrottle.objects.select_for_update().get(
            scope=scope,
            key_digest=key_digest,
        )


def is_login_throttled(email: str, ip_address: str) -> bool:
    """Check whether either the email or IP is currently locked out."""
    normalized_email = email.strip().lower()

    identifiers = {
        LoginThrottle.Scope.EMAIL: normalized_email,
        LoginThrottle.Scope.IP: ip_address,
    }

    digests = {
        scope: _get_identifier_digest(scope, identifier)
        for scope, identifier in identifiers.items()
    }

    now = timezone.now()

    return (
        LoginThrottle.objects.filter(
            scope=LoginThrottle.Scope.EMAIL,
            key_digest=digests[LoginThrottle.Scope.EMAIL],
            locked_until__gt=now,
        ).exists()
        or LoginThrottle.objects.filter(
            scope=LoginThrottle.Scope.IP,
            key_digest=digests[LoginThrottle.Scope.IP],
            locked_until__gt=now,
        ).exists()
    )


@transaction.atomic
def record_failed_login(email: str, ip_address: str) -> None:
    """Atomically increment email and IP failure counters."""
    normalized_email = email.strip().lower()

    identifiers = {
        LoginThrottle.Scope.EMAIL: normalized_email,
        LoginThrottle.Scope.IP: ip_address,
    }

    now = timezone.now()

    # Always acquire locks in the same order to reduce deadlock risk.
    for scope in (
        LoginThrottle.Scope.EMAIL,
        LoginThrottle.Scope.IP,
    ):
        identifier = identifiers[scope]
        digest = _get_identifier_digest(scope, identifier)

        max_attempts, window_seconds, lockout_seconds = _get_throttle_config(scope)

        throttle = _get_or_create_locked_throttle(scope, digest, now)

        window_expired = now >= throttle.window_started_at + timedelta(seconds=window_seconds)

        lockout_expired = throttle.locked_until is not None and now >= throttle.locked_until

        if window_expired or lockout_expired:
            throttle.failed_attempts = 0
            throttle.window_started_at = now
            throttle.locked_until = None

        throttle.failed_attempts += 1

        if throttle.failed_attempts >= max_attempts:
            throttle.locked_until = now + timedelta(seconds=lockout_seconds)

        throttle.save(
            update_fields=[
                "failed_attempts",
                "window_started_at",
                "locked_until",
                "updated_at",
            ]
        )


@transaction.atomic
def clear_login_throttle(email: str, ip_address: str) -> None:
    """Remove email and IP failure records after successful authentication."""
    normalized_email = email.strip().lower()

    identifiers = {
        LoginThrottle.Scope.EMAIL: normalized_email,
        LoginThrottle.Scope.IP: ip_address,
    }

    # Keep the same deterministic order used by record_failed_login.
    for scope in (
        LoginThrottle.Scope.EMAIL,
        LoginThrottle.Scope.IP,
    ):
        digest = _get_identifier_digest(scope, identifiers[scope])

        LoginThrottle.objects.filter(
            scope=scope,
            key_digest=digest,
        ).delete()
