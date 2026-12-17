from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import close_old_connections, connections

from apps.accounts.models import LoginThrottle
from apps.accounts.services.login_throttle import record_failed_login


@pytest.mark.django_db(
    transaction=True,
    available_apps=[
        "django.contrib.admin",
        "django.contrib.auth",
        "django.contrib.contenttypes",
        "django.contrib.sessions",
        "django.contrib.staticfiles",
        "rest_framework",
        "rest_framework_simplejwt.token_blacklist",
        "apps.accounts",
        "apps.common",
        "apps.geo",
        "apps.messaging",
    ],
)
def test_concurrent_failures_do_not_lose_attempts():
    email = "concurrent@example.com"
    ip_address = "192.0.2.50"
    workers = 8

    # Isolate this test from records left by previous interrupted runs.
    LoginThrottle.objects.all().delete()

    def record_attempt():
        close_old_connections()
        try:
            record_failed_login(email, ip_address)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(record_attempt) for _ in range(workers)]

        for future in futures:
            future.result(timeout=30)

    email_throttle = LoginThrottle.objects.get(
        scope=LoginThrottle.Scope.EMAIL,
    )

    ip_throttle = LoginThrottle.objects.get(
        scope=LoginThrottle.Scope.IP,
    )

    assert email_throttle.failed_attempts == workers
    assert ip_throttle.failed_attempts == workers
