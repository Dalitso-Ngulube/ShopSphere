import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import (
    RefreshToken,
    UntypedToken,
)

from apps.accounts.models import RefreshTokenSession, User


@dataclass(frozen=True)
class IssuedTokenPair:
    access_token: str
    refresh_token: str
    access_expires_in: int


class RefreshTokenError(Exception):
    """Raised when a refresh token cannot be used."""


class RefreshTokenReuseError(RefreshTokenError):
    """Raised when a previously rotated refresh token is reused."""


def _create_refresh_token(
    user: User,
    family_id: uuid.UUID,
) -> RefreshToken:
    """
    Create a refresh token and persist its outstanding-token record.

    The family ID is included in both the JWT and the outstanding record.
    """
    refresh = RefreshToken.for_user(user)
    refresh["family_id"] = str(family_id)

    OutstandingToken.objects.filter(
        jti=refresh["jti"],
    ).update(
        token=str(refresh),
    )

    return refresh


def _create_token_pair(
    user: User,
    family_id: uuid.UUID,
) -> IssuedTokenPair:
    """Create and persist a refresh-token session."""
    refresh = _create_refresh_token(user, family_id)
    access = refresh.access_token

    expires_at = datetime.fromtimestamp(
        refresh["exp"],
        tz=UTC,
    )

    RefreshTokenSession.objects.create(
        user=user,
        family_id=family_id,
        jti=refresh["jti"],
        expires_at=expires_at,
    )

    access_expires_in = int(settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"].total_seconds())

    return IssuedTokenPair(
        access_token=str(access),
        refresh_token=str(refresh),
        access_expires_in=access_expires_in,
    )


@transaction.atomic
def issue_token_pair(user: User) -> IssuedTokenPair:
    """
    Issue an access/refresh token pair.

    A new token family is created for each login.

    Locking the user row prevents token issuance from racing with
    account security operations such as password reset.
    """
    locked_user = User.objects.select_for_update().get(pk=user.pk)

    if not locked_user.is_active or not locked_user.is_email_verified:
        raise ValueError("Only active, verified users can receive tokens.")

    return _create_token_pair(
        user=locked_user,
        family_id=uuid.uuid4(),
    )


def _validate_refresh_claims(raw_token: str) -> dict:
    """
    Validate a refresh JWT without performing blacklist validation.

    Blacklist validation is handled through our session records so that
    previously rotated tokens can be identified for reuse detection.
    """
    try:
        token = UntypedToken(raw_token)

        if token.get("token_type") != "refresh":
            raise RefreshTokenError("Invalid refresh token.")

        user_id = token.get("user_id")
        jti = token.get("jti")
        family_id = token.get("family_id")

        if not user_id or not jti or not family_id:
            raise RefreshTokenError("Invalid refresh token.")

        family_id = uuid.UUID(str(family_id))

        return {
            "user_id": user_id,
            "jti": jti,
            "family_id": family_id,
        }

    except (TokenError, ValueError, TypeError, KeyError) as exc:
        raise RefreshTokenError("Invalid or expired refresh token.") from exc


def _blacklist_family_tokens(family_id: uuid.UUID) -> None:
    """Blacklist all outstanding tokens belonging to a token family."""
    session_jtis = RefreshTokenSession.objects.filter(
        family_id=family_id,
    ).values_list("jti", flat=True)

    outstanding_tokens = OutstandingToken.objects.filter(
        jti__in=session_jtis,
    )

    for outstanding_token in outstanding_tokens.iterator():
        BlacklistedToken.objects.get_or_create(
            token=outstanding_token,
        )


@transaction.atomic
def _rotate_refresh_token_transaction(
    claims: dict,
) -> tuple[IssuedTokenPair | None, bool]:
    """
    Rotate a refresh token within a database transaction.

    Returns:
        (token_pair, reused)

    Reuse revocation is committed before the caller raises its exception.
    """
    family_sessions = list(
        RefreshTokenSession.objects.select_for_update()
        .filter(family_id=claims["family_id"])
        .order_by("jti")
    )

    session = next(
        (item for item in family_sessions if item.jti == claims["jti"]),
        None,
    )

    if session is None or str(session.user_id) != str(claims["user_id"]):
        raise RefreshTokenError("Invalid or expired refresh token.")

    if session.replaced_by_jti is not None:
        now = timezone.now()

        RefreshTokenSession.objects.filter(
            family_id=claims["family_id"],
            revoked_at__isnull=True,
        ).update(
            revoked_at=now,
        )

        _blacklist_family_tokens(claims["family_id"])

        return None, True

    if session.revoked_at is not None:
        raise RefreshTokenError("Invalid or expired refresh token.")

    if session.expires_at <= timezone.now():
        raise RefreshTokenError("Invalid or expired refresh token.")

    user = session.user

    if not user.is_active or not user.is_email_verified:
        raise RefreshTokenError("Invalid or expired refresh token.")

    new_refresh = _create_refresh_token(
        user=user,
        family_id=session.family_id,
    )

    access = new_refresh.access_token

    new_expires_at = datetime.fromtimestamp(
        new_refresh["exp"],
        tz=UTC,
    )

    RefreshTokenSession.objects.create(
        user=user,
        family_id=session.family_id,
        jti=new_refresh["jti"],
        expires_at=new_expires_at,
    )

    now = timezone.now()

    session.revoked_at = now
    session.replaced_by_jti = new_refresh["jti"]

    session.save(
        update_fields=[
            "revoked_at",
            "replaced_by_jti",
        ]
    )

    old_outstanding_token = OutstandingToken.objects.get(
        jti=session.jti,
    )

    BlacklistedToken.objects.get_or_create(
        token=old_outstanding_token,
    )

    access_expires_in = int(settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"].total_seconds())

    return (
        IssuedTokenPair(
            access_token=str(access),
            refresh_token=str(new_refresh),
            access_expires_in=access_expires_in,
        ),
        False,
    )


def rotate_refresh_token(raw_token: str) -> IssuedTokenPair:
    """
    Validate and rotate a refresh token.

    A previously rotated token triggers revocation of its entire family.
    """
    if not isinstance(raw_token, str) or not raw_token:
        raise RefreshTokenError("Invalid or expired refresh token.")

    claims = _validate_refresh_claims(raw_token)

    token_pair, reused = _rotate_refresh_token_transaction(claims)

    if reused:
        raise RefreshTokenReuseError("Refresh token reuse detected.")

    if token_pair is None:
        raise RefreshTokenError("Invalid or expired refresh token.")

    return token_pair


@transaction.atomic
def revoke_refresh_token(raw_token: str) -> None:
    """
    Revoke the login session associated with a refresh token.

    All sessions belonging to the token's family are revoked.
    Other login families belonging to the same user remain unaffected.

    This operation is idempotent for valid tokens.
    """
    if not isinstance(raw_token, str) or not raw_token:
        raise RefreshTokenError("Invalid or expired refresh token.")

    claims = _validate_refresh_claims(raw_token)

    family_sessions = list(
        RefreshTokenSession.objects.select_for_update()
        .filter(family_id=claims["family_id"])
        .order_by("jti")
    )

    session = next(
        (item for item in family_sessions if item.jti == claims["jti"]),
        None,
    )

    if session is None or str(session.user_id) != str(claims["user_id"]):
        raise RefreshTokenError("Invalid or expired refresh token.")

    now = timezone.now()

    RefreshTokenSession.objects.filter(
        family_id=claims["family_id"],
        revoked_at__isnull=True,
    ).update(
        revoked_at=now,
    )

    _blacklist_family_tokens(claims["family_id"])


@transaction.atomic
def revoke_all_user_refresh_sessions(user: User) -> None:
    """
    Revoke every refresh-token session belonging to a user.

    Unlike revoke_refresh_token(), this operation affects every login
    session belonging to the account.
    """
    sessions = list(
        RefreshTokenSession.objects.select_for_update()
        .filter(user=user, revoked_at__isnull=True)
        .order_by("jti")
    )

    if not sessions:
        return

    now = timezone.now()

    RefreshTokenSession.objects.filter(
        pk__in=[session.pk for session in sessions],
        revoked_at__isnull=True,
    ).update(revoked_at=now)

    session_jtis = [session.jti for session in sessions]

    outstanding_tokens = OutstandingToken.objects.filter(
        jti__in=session_jtis,
    )

    for outstanding_token in outstanding_tokens.iterator():
        BlacklistedToken.objects.get_or_create(
            token=outstanding_token,
        )
