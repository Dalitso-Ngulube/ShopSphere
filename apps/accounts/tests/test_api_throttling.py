import pytest
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient


@pytest.fixture(autouse=True)
def clear_throttle_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def api_client():
    client = APIClient()
    client.defaults["REMOTE_ADDR"] = "192.0.2.10"
    return client


@pytest.mark.django_db
@override_settings(
    REST_FRAMEWORK={
        "DEFAULT_THROTTLE_CLASSES": [
            "rest_framework.throttling.ScopedRateThrottle",
        ],
        "DEFAULT_THROTTLE_RATES": {
            "registration": "5/hour",
            "email_verification": "10/hour",
        },
    }
)
def test_registration_endpoint_enforces_throttle(api_client):
    url = reverse("accounts:register")

    payload = {
        "email": "customer@example.com",
        "password": "A-Strong-Password-2026!",
    }

    for _ in range(5):
        api_client.post(url, payload, format="json")

    response = api_client.post(
        url,
        {
            "email": "another@example.com",
            "password": "Another-Strong-Password-2026!",
        },
        format="json",
    )

    assert response.status_code == 429


@pytest.mark.django_db
@override_settings(
    REST_FRAMEWORK={
        "DEFAULT_THROTTLE_CLASSES": [
            "rest_framework.throttling.ScopedRateThrottle",
        ],
        "DEFAULT_THROTTLE_RATES": {
            "registration": "5/hour",
            "email_verification": "10/hour",
        },
    }
)
def test_email_verification_endpoint_enforces_throttle(api_client):
    url = reverse("accounts:verify_email")

    for _ in range(10):
        api_client.post(
            url,
            {"token": "invalid-token"},
            format="json",
        )

    response = api_client.post(
        url,
        {"token": "another-invalid-token"},
        format="json",
    )

    assert response.status_code == 429


@pytest.mark.django_db
@override_settings(
    REST_FRAMEWORK={
        "DEFAULT_THROTTLE_CLASSES": [
            "rest_framework.throttling.ScopedRateThrottle",
        ],
        "DEFAULT_THROTTLE_RATES": {
            "registration": "5/hour",
            "email_verification": "10/hour",
        },
    }
)
def test_registration_and_verification_have_independent_limits(api_client):
    registration_url = reverse("accounts:register")
    verification_url = reverse("accounts:verify_email")

    for _ in range(5):
        api_client.post(
            registration_url,
            {
                "email": f"customer{_}@example.com",
                "password": "A-Strong-Password-2026!",
            },
            format="json",
        )

    registration_response = api_client.post(
        registration_url,
        {
            "email": "another@example.com",
            "password": "Another-Strong-Password-2026!",
        },
        format="json",
    )

    verification_response = api_client.post(
        verification_url,
        {"token": "invalid-token"},
        format="json",
    )

    assert registration_response.status_code == 429
    assert verification_response.status_code == 400
