from . import base
from .base import *  # noqa: F403

SECRET_KEY = base.env("DJANGO_SECRET_KEY")

LOGIN_THROTTLE_HASH_KEY = base.env(
    "LOGIN_THROTTLE_HASH_KEY",
    default="shopsphere-development-only-throttle-key-do-not-use-in-production",
)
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

# Development Redis cache.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": base.env(
            "REDIS_URL",
            default="redis://127.0.0.1:6379/1",
        ),
        "KEY_PREFIX": "shopsphere",
    }
}

REFRESH_TOKEN_ALLOWED_ORIGINS = base.env.list(
    "REFRESH_TOKEN_ALLOWED_ORIGINS",
    default=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
)

CORS_ALLOWED_ORIGINS = REFRESH_TOKEN_ALLOWED_ORIGINS
