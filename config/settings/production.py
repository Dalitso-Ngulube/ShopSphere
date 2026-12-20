from django.core.exceptions import ImproperlyConfigured

from . import base
from .base import *  # noqa: F403

SECRET_KEY = base.env("DJANGO_SECRET_KEY")
LOGIN_THROTTLE_HASH_KEY = base.env("LOGIN_THROTTLE_HASH_KEY")

DEBUG = False

ALLOWED_HOSTS = base.env.list("DJANGO_ALLOWED_HOSTS")
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must contain at least one hostname.")

CSRF_TRUSTED_ORIGINS = base.env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": base.env("DB_NAME"),
        "USER": base.env("DB_USER"),
        "PASSWORD": base.env("DB_PASSWORD"),
        "HOST": base.env("DB_HOST"),
        "PORT": base.env("DB_PORT", default="5432"),
        "CONN_MAX_AGE": 60,
    }
}

# HTTPS and secure cookie settings.
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# Enable only behind a trusted reverse proxy that overwrites this header.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Production email configuration.
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = base.env("EMAIL_HOST")
EMAIL_PORT = base.env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = base.env("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = base.env("EMAIL_HOST_PASSWORD")
EMAIL_USE_TLS = True
DEFAULT_FROM_EMAIL = base.env("DEFAULT_FROM_EMAIL")

# Production Redis cache.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": base.env("REDIS_URL"),
        "KEY_PREFIX": "shopsphere",
    }
}

REFRESH_TOKEN_COOKIE_SECURE = True

REFRESH_TOKEN_ALLOWED_ORIGINS = base.env.list(
    "REFRESH_TOKEN_ALLOWED_ORIGINS",
    default=[],
)

if not REFRESH_TOKEN_ALLOWED_ORIGINS:
    raise ImproperlyConfigured("REFRESH_TOKEN_ALLOWED_ORIGINS must contain at least one origin.")

if any(not origin.startswith("https://") for origin in REFRESH_TOKEN_ALLOWED_ORIGINS):
    raise ImproperlyConfigured("All production refresh-token origins must use HTTPS.")

CORS_ALLOWED_ORIGINS = REFRESH_TOKEN_ALLOWED_ORIGINS
