from . import base
from .base import *  # noqa: F403

SECRET_KEY = "test-insecure-secret-key-for-local-pytest-only"
LOGIN_THROTTLE_HASH_KEY = "test-only-login-throttle-hash-key-not-for-production"
DEBUG = False

ALLOWED_HOSTS = [
    "localhost",
    "127.0.0.1",
    "testserver",
]


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": base.env("TEST_DB_NAME", default="shopsphere_test"),
        "USER": base.env("TEST_DB_USER", default="shopsphere_app"),
        "PASSWORD": base.env("TEST_DB_PASSWORD", default=""),
        "HOST": base.env("TEST_DB_HOST", default="127.0.0.1"),
        "PORT": base.env("TEST_DB_PORT", default="5432"),
        "TEST": {
            "NAME": base.env("TEST_DB_NAME", default="shopsphere_test"),
        },
    }
}


EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# Isolated cache for automated tests.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "shopsphere-test-cache",
    }
}
