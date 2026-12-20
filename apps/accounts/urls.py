from django.urls import path

from apps.accounts.views import (
    EmailVerificationView,
    LoginView,
    LogoutView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    RefreshTokenView,
    RegistrationView,
)

app_name = "accounts"

urlpatterns = [
    path(
        "register/",
        RegistrationView.as_view(),
        name="register",
    ),
    path(
        "verify-email/",
        EmailVerificationView.as_view(),
        name="verify_email",
    ),
    path(
        "password-reset/",
        PasswordResetRequestView.as_view(),
        name="password_reset",
    ),
    path(
        "password-reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "login/",
        LoginView.as_view(),
        name="login",
    ),
    path(
        "refresh-token/",
        RefreshTokenView.as_view(),
        name="refresh_token",
    ),
    path(
        "logout/",
        LogoutView.as_view(),
        name="logout",
    ),
]
