from . import base
from .base import *  # noqa: F403

SECRET_KEY = "test-insecure-secret-key-for-local-pytest-only"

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
