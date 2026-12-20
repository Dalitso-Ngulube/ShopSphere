import pytest
from django.conf import settings
from django.test import Client

TRUSTED_ORIGIN = "http://localhost:5173"
UNTRUSTED_ORIGIN = "https://untrusted.example.com"


@pytest.mark.django_db
def test_cors_preflight_allows_trusted_origin():
    client = Client()

    response = client.options(
        "/api/v1/accounts/refresh-token/",
        HTTP_ORIGIN=TRUSTED_ORIGIN,
        HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
        HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type,x-refresh-csrf",
    )

    assert response.status_code == 200
    assert response["Access-Control-Allow-Origin"] == TRUSTED_ORIGIN
    assert response["Access-Control-Allow-Credentials"] == "true"

    allowed_headers = response["Access-Control-Allow-Headers"].lower()

    assert "x-refresh-csrf" in allowed_headers


@pytest.mark.django_db
def test_cors_rejects_untrusted_origin():
    client = Client()

    response = client.options(
        "/api/v1/accounts/refresh-token/",
        HTTP_ORIGIN=UNTRUSTED_ORIGIN,
        HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
        HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type,x-refresh-csrf",
    )

    assert response.status_code == 200
    assert "Access-Control-Allow-Origin" not in response


@pytest.mark.django_db
def test_cors_allows_credentials():
    assert settings.CORS_ALLOW_CREDENTIALS is True


@pytest.mark.django_db
def test_cors_does_not_allow_wildcard_origin():
    assert "*" not in settings.CORS_ALLOWED_ORIGINS


@pytest.mark.django_db
def test_cors_and_refresh_origin_allowlists_match():
    assert settings.CORS_ALLOWED_ORIGINS == settings.REFRESH_TOKEN_ALLOWED_ORIGINS
