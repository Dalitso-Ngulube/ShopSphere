from django.urls import path

from apps.accounts.views import EmailVerificationView, RegistrationView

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
]
