import uuid

from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from apps.accounts.managers import UserManager
from apps.common.models import TimeStampedModel
from apps.geo.models import District


class User(AbstractBaseUser, PermissionsMixin):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    email = models.EmailField(
        max_length=254,
        unique=True,
    )

    phone_e164 = models.CharField(
        max_length=16,
        blank=True,
        default="",
    )

    phone_verified_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    email_verified_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    date_joined = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        db_table = "accounts_user"
        ordering = ["-date_joined", "-id"]
        permissions = [
            ("manage_inventory", "Can manage inventory"),
            ("manage_orders", "Can manage orders"),
        ]
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                name="accounts_user_email_ci_uniq",
            ),
            models.UniqueConstraint(
                fields=["phone_e164"],
                condition=Q(phone_verified_at__isnull=False),
                name="accounts_user_verified_phone_uniq",
            ),
            models.CheckConstraint(
                condition=(Q(phone_e164="") | Q(phone_e164__regex=r"^\+[1-9][0-9]{1,14}$")),
                name="accounts_user_phone_e164_format",
            ),
            models.CheckConstraint(
                condition=(Q(phone_verified_at__isnull=True) | Q(phone_e164__gt="")),
                name="accounts_user_phone_verified_present",
            ),
        ]
        indexes = [
            models.Index(
                fields=["is_active"],
                name="accounts_user_active_idx",
            ),
        ]

    def __str__(self):
        return self.email

    @property
    def is_email_verified(self):
        return self.email_verified_at is not None


class CustomerProfile(TimeStampedModel):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="profile",
    )

    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)

    terms_accepted_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    marketing_consent_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        db_table = "accounts_customer_profile"

    def __str__(self):
        return f"Customer profile for {self.user.email}"


class Address(TimeStampedModel):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="addresses",
    )

    district = models.ForeignKey(
        District,
        on_delete=models.PROTECT,
        related_name="addresses",
    )

    label = models.CharField(max_length=50)
    recipient_name = models.CharField(max_length=150)

    contact_phone_e164 = models.CharField(
        max_length=16,
        blank=True,
        default="",
    )

    locality = models.CharField(max_length=150)
    delivery_instructions = models.TextField(blank=True)
    landmark = models.CharField(max_length=255, blank=True)

    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
    )

    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
    )

    is_default = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)

    class Meta:
        db_table = "accounts_address"
        ordering = ["-is_default", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(is_default=True, is_archived=False),
                name="accounts_address_one_default_per_user",
            ),
            models.CheckConstraint(
                condition=(
                    Q(contact_phone_e164="") | Q(contact_phone_e164__regex=r"^\+[1-9][0-9]{1,14}$")
                ),
                name="accounts_address_phone_e164_format",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "is_archived"],
                name="accounts_address_user_arch_idx",
            ),
        ]

    def __str__(self):
        return f"{self.label} - {self.recipient_name}"


class EmailVerificationToken(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="email_verification_tokens",
    )

    token_digest = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()

    consumed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "accounts_email_verification_token"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["user", "consumed_at"],
                name="acct_emailv_user_used_idx",
            ),
            models.Index(
                fields=["expires_at"],
                name="acct_emailv_expiry_idx",
            ),
        ]

    def __str__(self):
        return f"Email verification token for {self.user_id}"

    @property
    def is_expired(self):
        return timezone.now() >= self.expires_at

    @property
    def is_consumed(self):
        return self.consumed_at is not None


class PasswordResetToken(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="password_reset_tokens",
    )

    token_digest = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()

    consumed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "accounts_password_reset_token"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["user", "consumed_at"],
                name="acct_pwdreset_user_used_idx",
            ),
            models.Index(
                fields=["expires_at"],
                name="acct_pwdreset_expiry_idx",
            ),
        ]

    def __str__(self):
        return f"Password reset token for {self.user_id}"

    @property
    def is_expired(self):
        return timezone.now() >= self.expires_at

    @property
    def is_consumed(self):
        return self.consumed_at is not None


class LoginThrottle(models.Model):
    class Scope(models.TextChoices):
        EMAIL = "email", "Email"
        IP = "ip", "IP address"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scope = models.CharField(max_length=10, choices=Scope.choices)
    key_digest = models.CharField(max_length=64)
    failed_attempts = models.PositiveIntegerField(default=0)
    window_started_at = models.DateTimeField()
    locked_until = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "accounts_login_throttle"
        constraints = [
            models.UniqueConstraint(
                fields=["scope", "key_digest"],
                name="acct_login_throttle_scope_key_uniq",
            ),
            models.CheckConstraint(
                condition=Q(failed_attempts__gte=0),
                name="acct_login_throttle_attempts_nonneg",
            ),
        ]
        indexes = [
            models.Index(
                fields=["scope", "locked_until"],
                name="acct_login_throttle_lock_idx",
            ),
        ]

    def __str__(self):
        return f"Login throttle ({self.scope})"


class RefreshTokenSession(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="refresh_token_sessions",
        db_index=False,
    )

    family_id = models.UUIDField()
    jti = models.CharField(max_length=255, unique=True)
    expires_at = models.DateTimeField()

    revoked_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    replaced_by_jti = models.CharField(  # noqa: DJ001
        max_length=255,
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "accounts_refresh_token_session"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["family_id", "revoked_at"],
                name="acct_refresh_family_rev_idx",
            ),
            models.Index(
                fields=["user", "created_at"],
                name="acct_refresh_user_created_idx",
            ),
        ]

    def __str__(self):
        return f"Refresh token session for {self.user_id}"
