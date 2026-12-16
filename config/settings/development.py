from . import base
from .base import *  # noqa: F403

SECRET_KEY = base.env("DJANGO_SECRET_KEY")

DEBUG = True

ALLOWED_HOSTS = [
    "localhost",
    "127.0.0.1",
]


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": base.env("DB_NAME", default="shopsphere_db"),
        "USER": base.env("DB_USER", default="shopsphere_app"),
        "PASSWORD": base.env("DB_PASSWORD"),
        "HOST": base.env("DB_HOST", default="127.0.0.1"),
        "PORT": base.env("DB_PORT", default="5432"),
    }
}


EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
