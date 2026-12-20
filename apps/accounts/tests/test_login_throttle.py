from datetime import timedelta

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone

from apps.accounts.models import LoginThrottle
from apps.accounts.services.login_throttle import (
    _get_identifier_digest,
    clear_login_throttle,
    is_login_throttled,
    record_failed_login,
)

EMAIL = "customer@example.com"
IP_ADDRESS = "192.0.2.10"


@pytest.fixture
def throttle_settings(settings):
    settings.LOGIN_THROTTLE_WINDOW_SECONDS = 900
    settings.LOGIN_THROTTLE_EMAIL_MAX_ATTEMPTS = 5
    settings.LOGIN_THROTTLE_IP_MAX_ATTEMPTS = 20
    settings.LOGIN_THROTTLE_EMAIL_LOCKOUT_SECONDS = 900
    settings.LOGIN_THROTTLE_IP_LOCKOUT_SECONDS = 900
    return settings


@pytest.mark.django_db
def test_email_is_locked_after_five_failed_attempts(throttle_settings):
    for _ in range(5):
        record_failed_login(EMAIL, IP_ADDRESS)

    assert is_login_throttled(EMAIL, IP_ADDRESS)

    email_throttle = LoginThrottle.objects.get(
        scope=LoginThrottle.Scope.EMAIL,
    )

    assert email_throttle.failed_attempts == 5
    assert email_throttle.locked_until is not None


@pytest.mark.django_db
def test_ip_is_locked_after_twenty_failed_attempts(throttle_settings):
    for attempt in range(20):
        record_failed_login(
            f"customer{attempt}@example.com",
            IP_ADDRESS,
        )

    assert is_login_throttled(
        "another-customer@example.com",
        IP_ADDRESS,
    )

    ip_throttle = LoginThrottle.objects.get(
        scope=LoginThrottle.Scope.IP,
    )

    assert ip_throttle.failed_attempts == 20
    assert ip_throttle.locked_until is not None


@pytest.mark.django_db
def test_email_normalization_uses_same_throttle_record(throttle_settings):
    record_failed_login("Customer@Example.com", IP_ADDRESS)

    record_failed_login(" customer@example.com ", IP_ADDRESS)

    email_throttle = LoginThrottle.objects.get(
        scope=LoginThrottle.Scope.EMAIL,
    )

    assert email_throttle.failed_attempts == 2
    assert (
        LoginThrottle.objects.filter(
            scope=LoginThrottle.Scope.EMAIL,
        ).count()
        == 1
    )


@pytest.mark.django_db
def test_throttle_does_not_store_raw_email_or_ip(throttle_settings):
    record_failed_login(EMAIL, IP_ADDRESS)

    throttle_records = LoginThrottle.objects.all()

    assert throttle_records.count() == 2

    for record in throttle_records:
        assert EMAIL not in record.key_digest
        assert IP_ADDRESS not in record.key_digest
        assert len(record.key_digest) == 64


@pytest.mark.django_db
def test_expired_email_lockout_resets_attempt_counter(throttle_settings):
    record_failed_login(EMAIL, IP_ADDRESS)

    email_throttle = LoginThrottle.objects.get(
        scope=LoginThrottle.Scope.EMAIL,
    )

    email_throttle.failed_attempts = 5
    email_throttle.locked_until = timezone.now() - timedelta(seconds=1)
    email_throttle.save(
        update_fields=["failed_attempts", "locked_until"],
    )

    assert not is_login_throttled(EMAIL, IP_ADDRESS)

    record_failed_login(EMAIL, IP_ADDRESS)

    email_throttle.refresh_from_db()

    assert email_throttle.failed_attempts == 1
    assert email_throttle.locked_until is None


@pytest.mark.django_db
def test_expired_attempt_window_resets_counter(throttle_settings):
    record_failed_login(EMAIL, IP_ADDRESS)

    email_throttle = LoginThrottle.objects.get(
        scope=LoginThrottle.Scope.EMAIL,
    )

    email_throttle.failed_attempts = 4
    email_throttle.window_started_at = timezone.now() - timedelta(
        seconds=901,
    )
    email_throttle.save(
        update_fields=["failed_attempts", "window_started_at"],
    )

    record_failed_login(EMAIL, IP_ADDRESS)

    email_throttle.refresh_from_db()

    assert email_throttle.failed_attempts == 1
    assert email_throttle.locked_until is None


@pytest.mark.django_db
def test_email_and_ip_have_independent_counters(throttle_settings):
    record_failed_login(EMAIL, IP_ADDRESS)
    record_failed_login(EMAIL, "192.0.2.11")

    email_throttle = LoginThrottle.objects.get(
        scope=LoginThrottle.Scope.EMAIL,
    )

    ip_throttles = LoginThrottle.objects.filter(
        scope=LoginThrottle.Scope.IP,
    )

    assert email_throttle.failed_attempts == 2
    assert ip_throttles.count() == 2
    assert set(ip_throttles.values_list("failed_attempts", flat=True)) == {1}


def test_missing_hash_key_raises_configuration_error(settings):
    settings.LOGIN_THROTTLE_HASH_KEY = ""

    with pytest.raises(ImproperlyConfigured, match="LOGIN_THROTTLE_HASH_KEY"):
        _get_identifier_digest(LoginThrottle.Scope.EMAIL, EMAIL)


def test_weak_hash_key_raises_configuration_error(settings):
    settings.LOGIN_THROTTLE_HASH_KEY = "too-short"

    with pytest.raises(ImproperlyConfigured, match="LOGIN_THROTTLE_HASH_KEY"):
        _get_identifier_digest(LoginThrottle.Scope.EMAIL, EMAIL)


@pytest.mark.django_db
def test_successful_login_clears_email_and_ip_records(throttle_settings):
    record_failed_login(EMAIL, IP_ADDRESS)
    record_failed_login(EMAIL, IP_ADDRESS)

    assert LoginThrottle.objects.count() == 2

    clear_login_throttle(EMAIL, IP_ADDRESS)

    assert LoginThrottle.objects.count() == 0
    assert not is_login_throttled(EMAIL, IP_ADDRESS)


@pytest.mark.django_db
def test_clear_login_throttle_only_removes_matching_identifiers(throttle_settings):
    record_failed_login(EMAIL, IP_ADDRESS)
    record_failed_login("another@example.com", "192.0.2.11")

    clear_login_throttle(EMAIL, IP_ADDRESS)

    remaining_records = LoginThrottle.objects.all()

    assert remaining_records.count() == 2
    assert set(remaining_records.values_list("scope", flat=True)) == {
        LoginThrottle.Scope.EMAIL,
        LoginThrottle.Scope.IP,
    }

    assert (
        is_login_throttled(
            "another@example.com",
            "192.0.2.11",
        )
        is False
    )


@pytest.mark.django_db
def test_clear_login_throttle_handles_missing_records(throttle_settings):
    clear_login_throttle(EMAIL, IP_ADDRESS)

    assert LoginThrottle.objects.count() == 0


@pytest.mark.django_db
def test_clear_login_throttle_normalizes_email(throttle_settings):
    record_failed_login(EMAIL, IP_ADDRESS)

    clear_login_throttle("  CUSTOMER@EXAMPLE.COM  ", IP_ADDRESS)

    assert LoginThrottle.objects.count() == 0


@pytest.mark.django_db
def test_failed_attempts_start_fresh_after_successful_login(throttle_settings):
    for _ in range(4):
        record_failed_login(EMAIL, IP_ADDRESS)

    clear_login_throttle(EMAIL, IP_ADDRESS)

    record_failed_login(EMAIL, IP_ADDRESS)

    email_throttle = LoginThrottle.objects.get(
        scope=LoginThrottle.Scope.EMAIL,
    )

    assert email_throttle.failed_attempts == 1
    assert email_throttle.locked_until is None
