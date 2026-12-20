from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import RefreshTokenSession
from apps.accounts.services.tokens import (
    RefreshTokenReuseError,
    issue_token_pair,
    rotate_refresh_token,
)


def _rotate_concurrently(raw_token, barrier):
    close_old_connections()

    try:
        barrier.wait(timeout=10)

        try:
            token_pair = rotate_refresh_token(raw_token)
            return "success", token_pair
        except RefreshTokenReuseError:
            return "reuse", None
    finally:
        close_old_connections()


class TestConcurrentRefreshTokenRotation(TransactionTestCase):
    def _fixture_teardown(self):
        # Django flushes tables after transactional tests.
        # Temporarily disable only the TRUNCATE trigger during cleanup.
        with connection.cursor() as cursor:
            cursor.execute(
                "ALTER TABLE audit_auditlog " "DISABLE TRIGGER audit_log_prevent_truncate"
            )

        try:
            super()._fixture_teardown()
        finally:
            with connection.cursor() as cursor:
                cursor.execute(
                    "ALTER TABLE audit_auditlog " "ENABLE TRIGGER audit_log_prevent_truncate"
                )

    def setUp(self):
        User = get_user_model()

        self.user = User.objects.create_user(
            email="rotation-concurrency@example.com",
            password="Test-password-for-concurrency-123!",
        )

        self.user.email_verified_at = timezone.now()
        self.user.save(update_fields=["email_verified_at"])

    def test_concurrent_refresh_requests_revoke_token_family(self):
        original_pair = issue_token_pair(self.user)
        original_token = RefreshToken(original_pair.refresh_token)
        family_id = original_token["family_id"]

        barrier = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(
                    _rotate_concurrently,
                    original_pair.refresh_token,
                    barrier,
                )
                for _ in range(2)
            ]

            results = [future.result(timeout=30) for future in futures]

        statuses = [status for status, _ in results]

        self.assertEqual(statuses.count("success"), 1)
        self.assertEqual(statuses.count("reuse"), 1)

        family_sessions = RefreshTokenSession.objects.filter(
            family_id=family_id,
            user=self.user,
        )

        self.assertEqual(family_sessions.count(), 2)

        self.assertFalse(family_sessions.filter(revoked_at__isnull=True).exists())

        family_jtis = family_sessions.values_list("jti", flat=True)

        self.assertEqual(
            BlacklistedToken.objects.filter(
                token__jti__in=family_jtis,
            ).count(),
            2,
        )

        successful_pair = next(pair for status, pair in results if status == "success")

        self.assertTrue(successful_pair.refresh_token)
